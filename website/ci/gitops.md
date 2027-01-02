# Promote one build: Argo CD Image Updater, Kargo, Flux

The application gets one version, in git. Every environment runs an image of that version, and
the image's tag says which environment it is for:

| Environment | Image tag | Made by |
|---|---|---|
| development | `4.2.0-dev.17` | the release job, after `bump2v` bumped to 4.2.0 (17 is the CI run) |
| staging | `4.2.0-rc.3` | a copy of the image development ran, under a new tag |
| production | `4.2.0-prod.1` | a copy of the image staging ran |

Only development bumps the version. Staging and production get it when development is merged
into them, read it with the [`version` step](github-actions.md#read-the-version-check-it-two-read-only-steps),
and copy the image they were sent, so production runs the exact bytes staging tested. A GitOps
tool then deploys the highest tag for each environment.

## Why a new tag for each environment

- **Tools that pick by version assume tags never change.** Argo CD Image Updater: all update
  strategies except `digest` "assume tags to be *immutable*". Pushing a new image under `4.2.0`
  again goes unnoticed. `4.2.0-prod.2` is a new tag, so it's seen.
- **A plain `4.2.0` outranks all of its prereleases.** In SemVer, `4.2.0-rc.9` is lower than
  `4.2.0`, so one stray plain tag in the repository beats every `-prod.N`.
- **No `+` in image tags.** An OCI tag must match `[a-zA-Z0-9_][a-zA-Z0-9._-]{0,127}`, and
  SemVer ignores `+build` when it compares versions anyway. Put the counter after a `-`.
- **Counters compare as numbers.** `4.2.0-prod.10` is higher than `4.2.0-prod.9`.

## Filter tags for each environment: the version range alone can't

SemVer compares the parts after the `-` as text, letter by letter. Within one version,
`rc` > `prod` > `dev`, and any newer version outranks all of them:

```
4.2.1-dev.1  >  4.2.0-rc.1  >  4.2.0-prod.9  >  4.2.0-dev.9
```

So a production rule that only says "the highest version" would deploy a staging or development
build. All three tools also skip prereleases unless the version range itself has one, and every
tag here is a prerelease. Each environment needs both:

- the range `>=0.0.0-0`, which lets prereleases in, and
- a tag pattern anchored at both ends: `^\d+\.\d+\.\d+-prod\.\d+$` for production,
  `-rc\.` for staging, `-dev\.` for development. None of the tools anchors it for you, so a
  pattern without `^` and `$` also matches tags such as `4.2.0-prod.1-test`.

Separate image repositories per environment work too, but keep the pattern: it also keeps out
tags such as a commit SHA.

## The CI side

The development pipeline releases and builds the version commit. With the Action (see
[GitHub Actions](github-actions.md) for the whole job):

```yaml
  build:
    needs: release
    if: needs.release.outputs.bumped == 'true'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          ref: ${{ needs.release.outputs.sha }}        # the version commit itself
      - env:
          TAG: ${{ needs.release.outputs.version }}-dev.${{ github.run_number }}
        run: |
          docker build -t "registry.example.com/shop/api:$TAG" .
          docker push "registry.example.com/shop/api:$TAG"
```

Staging and production don't build. They read the version and copy the image they were sent,
by digest, under their own tag. The digest is the one the earlier environment ran; where you keep
it (a job output, a file in the GitOps repository, Kargo's Freight) is up to your pipeline.

```yaml
      - uses: actions/checkout@v7
      - id: version
        uses: maimul/bump2v/version@v1
      - env:
          TAG: ${{ steps.version.outputs.version }}-rc.${{ github.run_number }}
          # TESTED_DIGEST: the sha256:... development ran, from wherever your pipeline keeps it
          SOURCE: registry.example.com/shop/api@${{ env.TESTED_DIGEST }}
        run: docker buildx imagetools create --tag "registry.example.com/shop/api:$TAG" "$SOURCE"
```

If the pipeline keeps that digest in the application repository (a commit like
`ci: store the image digest [skip ci]`), tell `auto` to leave those commits out.
Otherwise the next run, or a re-run, releases a patch for a change that isn't one (bump2v 1.15
or later):

```ini
[bumpversion]
ignore_commits =
    ^ci: store the image digest
```

## Argo CD Image Updater

Since v1.0, Image Updater is configured with an `ImageUpdater` resource rather than annotations
on the Application (annotations still work through `useAnnotations: true` on the resource). The
version range goes where the tag would be in `imageName`:

```yaml
apiVersion: argocd-image-updater.argoproj.io/v1alpha1
kind: ImageUpdater
metadata:
  name: api-production
  namespace: argocd
spec:
  applicationRefs:
    - namePattern: api-production
      images:
        - alias: api
          imageName: "registry.example.com/shop/api:>=0.0.0-0"
          commonUpdateSettings:
            updateStrategy: semver
            allowTags: 'regexp:^\d+\.\d+\.\d+-prod\.\d+$'
  # plus your write-back settings
```

`allowTags` takes a regular expression after `regexp:`. `ignoreTags` takes glob patterns, not
regular expressions.

## Kargo

A Warehouse subscribes to the image and creates Freight from the newest tag that passes its
filters:

```yaml
apiVersion: kargo.akuity.io/v1alpha1
kind: Warehouse
metadata:
  name: api-production
  namespace: shop
spec:
  subscriptions:
    - image:
        repoURL: registry.example.com/shop/api     # no tag
        imageSelectionStrategy: SemVer
        constraint: ">=0.0.0-0"
        allowTagsRegexes:
          - '^\d+\.\d+\.\d+-prod\.\d+$'
```

- Use `constraint`, not `semverConstraint` (gone from image subscriptions since v1.9), and
  `allowTagsRegexes`, not `allowTags` (deprecated in v1.9, fails discovery from v1.11, removed
  in v1.13).
- `strictSemvers` is on by default: tags need all three of major, minor and patch.
- Kargo can do the copy itself: the `oci-push` promotion step copies an image to a new tag, with
  `srcRef` (the image in the Freight, by digest) and `destRef` (the new tag).

```yaml
    - uses: oci-push
      config:
        srcRef: registry.example.com/shop/api@${{ imageFrom("registry.example.com/shop/api").digest }}
        destRef: registry.example.com/shop/api:4.2.0-prod.1
```

**Two images that must move together** (an API and its worker, built from one version): one
Warehouse with both subscriptions picks the newest tag of each on its own, so the two tags can
differ. `spec.freightCreationCriteria.expression` holds Freight back until they match, for
example `imageFrom('registry.example.com/shop/api').Tag == imageFrom('registry.example.com/shop/worker').Tag`.
It compares the newest tag of each; it doesn't look for an older pair that matches. Push both
images with the same tag before either is picked up.

## Flux

```yaml
apiVersion: image.toolkit.fluxcd.io/v1
kind: ImageRepository
metadata:
  name: api
  namespace: flux-system
spec:
  image: registry.example.com/shop/api
  interval: 5m
---
apiVersion: image.toolkit.fluxcd.io/v1
kind: ImagePolicy
metadata:
  name: api-production
  namespace: flux-system
spec:
  imageRepositoryRef:
    name: api
  filterTags:
    pattern: '^\d+\.\d+\.\d+-prod\.\d+$'
  policy:
    semver:
      range: ">=0.0.0-0"
```

The image automation API is `image.toolkit.fluxcd.io/v1`; `v1beta2` is no longer served.

## When two branches publish the same versions

A maintenance branch next to development, both pushing `-dev.N` images to the same repository,
is fine until development moves on: once development is at 4.3.0, a fix released from the branch
as 4.2.1 makes `4.2.1-dev.N`, which sorts below every development build, so it never deploys.
Make the branch's pull requests fail before that happens:

```yaml
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: maimul/bump2v/check@v1
        with:
          compare-to: origin/development
```

`check` reads `current_version` from the config on that branch and fails (exit code 4,
`version_behind`) when it's higher. Don't use it between environments: staging behind
development is the normal state.

Field names checked against Argo CD Image Updater v1.5.1, Kargo v1.12.10 and Flux
image-reflector-controller v1.3.1 (December 2026).
