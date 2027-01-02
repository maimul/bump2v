# GitHub Actions

The bump2v Action runs from its own commit: nothing to install, nothing downloaded at run time.

```yaml
on:
  push:
    branches: [main]

concurrency:                         # one release at a time per branch
  group: release-${{ github.ref }}
  cancel-in-progress: false

jobs:
  release:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    outputs:
      version: ${{ steps.bump.outputs.version }}
      sha: ${{ steps.bump.outputs.sha }}
      bumped: ${{ steps.bump.outputs.bumped }}
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0             # auto reads the commits since the last release
      - id: bump
        uses: maimul/bump2v@v1       # or a commit SHA, see Pinning
        with:
          part: auto

  build:
    needs: release
    if: needs.release.outputs.bumped == 'true'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          ref: ${{ needs.release.outputs.sha }}   # the version commit itself
      - run: docker build -t "app:${{ needs.release.outputs.version }}" .
```

## What the Action takes care of

- **A stale checkout.** CI checks out the commit that started the run. If another run pushed
  since, the Action fast-forwards to the branch tip before bumping.
- **A lost race.** If another run still pushes first, it drops its own version commit and tag,
  catches up and bumps again (`retry`, default 3).
- **A tip that's already released.** When the branch tip is a version commit, the step succeeds
  with `bumped=false` and the current version, so later steps still have a version.
- **Orphan tags.** The branch and the tag are pushed together or not at all.
- **A release card** on the run's summary page: the version and why, the tag, the commit, the
  files and the push; or, when the run stops, why and what to do. `summary: "false"` leaves it
  out.

| Input | Default | |
|---|---|---|
| `part` | `auto` | `major`, `minor`, `patch`, a part from your config, or `auto` |
| `push` | `true` | `false` commits and tags in the job only |
| `retry` | `3` | More tries when another run pushed first |
| `working-directory` | `.` | Where the bump2v config is |
| `args` | | Extra bump2v options, for example `--config-file release.cfg` |
| `github-release` | `false` | `true` creates a GitHub Release for the new tag after the push, with GitHub's generated notes |
| `pull-request` | `false` | `true` releases through a pull request, for a branch nobody may push to ([below](#release-through-a-pull-request)) |
| `token` | `github.token` | The token that opens the release pull request (pull-request mode only) |
| `summary` | `true` | `false` leaves the release card out of the job summary |

| Output | |
|---|---|
| `version` | The version after this step (the current one when nothing was released) |
| `previous-version` | The version before |
| `tag` | The tag created, or empty |
| `sha` | The commit to build: the version commit, or HEAD when nothing was released |
| `bumped` | `true` when a new version was committed |
| `pushed` | `true` when the commit and tag were pushed |
| `pull-request` | Pull-request mode: the release pull request opened or updated, or empty |
| `proposed-version` | Pull-request mode: the version it proposes, or empty |

The Action needs Python 3.11 or newer on the runner; GitHub-hosted runners have it. On a
self-hosted runner without it, add `actions/setup-python` first. `github-release` also needs the
`gh` CLI (on GitHub-hosted runners already) and `contents: write`, which the push needs anyway.

## Read the version, check it: two read-only steps

Two more steps live in the same repository and change nothing: no commit, tag or push.

**`maimul/bump2v/version`** reads the config, for a job that builds or deploys what an earlier
run released. No `grep` or `jq` on version files:

```yaml
      - uses: actions/checkout@v7
      - id: version
        uses: maimul/bump2v/version@v1
      - run: docker build -t "app:${{ steps.version.outputs.version }}-rc.${{ github.run_number }}" .
```

| Output | |
|---|---|
| `version` | `current_version` from the config |
| `tag-name` | The tag `tag_name` makes for it, for example `v1.4.2` |
| `next-major`, `next-minor`, `next-patch` | What each bump would give |

**`maimul/bump2v/check`** fails a pull request when a file listed in the config no longer holds
`current_version`, or when a tag on the branch is newer than it (a release that didn't come back):

```yaml
on: pull_request

jobs:
  version:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0     # the tag checks need the history and tags
          persist-credentials: false
      - uses: maimul/bump2v/check@v1
```

In a shallow clone (the `actions/checkout` default) the check still compares the files, and warns
that it saw only part of the tags.

`compare-to` is for two branches that publish builds to the **same versions**, for example a
maintenance branch and `main` both pushing `X.Y.Z-dev.N` images to one repository. When the other
branch has a higher `current_version`, this branch's builds sort below its builds, and a deploy
that takes the highest version never picks them. The check fails before that happens:

```yaml
      - uses: maimul/bump2v/check@v1
        with:
          compare-to: origin/main    # more than one: separate them with spaces or new lines
```

Leave it off for branches that are behind on purpose, such as staging behind development: there
being behind is the normal state. See [Promote one build](gitops.md) for the whole flow.

Both steps take `working-directory` and `args` like the release step, and pin the same way:
`maimul/bump2v/check@<commit>` runs the code of that commit.

## Pinning

`@v1` follows the newest 1.x release. It moves only after that version has passed the tests on
Linux, macOS and Windows and reached PyPI, and it never moves to 2.0. A tag can still be moved,
so for a pipeline that must run exactly the code you reviewed, pin the commit, as GitHub
recommends for third-party actions:

```yaml
        uses: maimul/bump2v@a2a83457b4fa7fd23e3fa0822c9930ef320c290e  # v1.12.1
```

`git ls-remote https://github.com/maimul/bump2v 'refs/tags/v1.12.1^{}'` prints the commit for a
version, and Dependabot (`package-ecosystem: github-actions`) keeps SHA pins up to date.

## Protected branches

Pushes made with the default `GITHUB_TOKEN` are refused by a branch rule that requires pull
requests or status checks. Let a GitHub App bypass the rule, and push with its token:

```yaml
    steps:
      - id: app-token
        uses: actions/create-github-app-token@v3
        with:
          client-id: ${{ vars.RELEASE_APP_CLIENT_ID }}
          private-key: ${{ secrets.RELEASE_APP_KEY }}
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
          token: ${{ steps.app-token.outputs.token }}   # the Action pushes with this
      - id: bump
        uses: maimul/bump2v@v1
```

Unlike `GITHUB_TOKEN` pushes, an App token's push starts new workflow runs. The run for the
version commit finds the tip already released and reports `bumped=false`, so gate the jobs
after it on `bumped`, as in the example at the top.

## Release through a pull request

When a rule requires pull requests and you'd rather not let a bot bypass it, let bump2v propose
each release in a pull request instead. Nothing is pushed to `main`:

```yaml
on:
  push:
    branches: [main]

jobs:
  release:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pull-requests: write
    outputs:
      version: ${{ steps.bump.outputs.version }}
      sha: ${{ steps.bump.outputs.sha }}
      bumped: ${{ steps.bump.outputs.bumped }}
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - id: bump
        uses: maimul/bump2v@v1
        with:
          pull-request: "true"
```

- **A push with changes to release** commits the bump on `bump2v/release-main` and opens a pull
  request into `main` that lists the changes. The step reports `bumped=false`, so build jobs
  gated on `bumped` don't run yet, and `proposed-version` says what the pull request proposes.
- **More changes** update the same pull request to the new version. A run with nothing new
  leaves the branch alone, so approvals stay.
- **Merging it** (squash, merge or rebase) is the release: that push's run tags the merged
  commit and reports `bumped=true`, `tag` and `sha`, and the jobs after it build that commit.

Two settings first:

1. Settings > Actions > General > Workflow permissions: tick **Allow GitHub Actions to create
   and approve pull requests**. Without it, the step fails with that hint.
2. Pull requests opened with the default `GITHUB_TOKEN` start no workflow runs, so their checks
   don't run. To have them run, pass a GitHub App token as `token` and to `actions/checkout`
   (see [Protected branches](#protected-branches) for making one).

It needs `tag = True` in the config (the default `tag_name = v{new_version}` is fine): the
missing tag is how bump2v knows a merged pull request still has to be released. If the release
is tagged but the next pull request can't be opened, the step still succeeds with the release's
outputs and a warning, and the next run tries the pull request again.

bump2v owns `bump2v/release-*`: when more changes land it replaces the one commit there with a
force push with a lease, and it never force-pushes any other branch. If a ruleset blocks force
pushes on every branch, leave `bump2v/release-*` out of it. Turn on "Automatically delete head
branches" if you like; bump2v makes the branch again for the next release.

## Without the Action

```yaml
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - id: bump
        run: |
          pip install "bump2v>=1.13,<2"
          bump2v release auto --sync --retry 3 --github-output
```

`--github-output` writes the same outputs as the Action (`version`, `previous_version`, `tag`,
`sha`, `bumped`, `pushed`) to `$GITHUB_OUTPUT`. Exit code 7 means the tip is already released.
`bump2v show --github-output` writes the `version` step's outputs (`version`, `tag_name`,
`next_major`, ...), and `bump2v check --compare-to origin/main` is the `check` step.
