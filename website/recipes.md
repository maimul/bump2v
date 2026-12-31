# Recipes

Configs for the versioning schemes and release steps people ask about most. Each one was run
with bump2v before it went on this page. Preview any of them with `bump2v plan <part>`, which
changes nothing.

## Keep a Changelog

If your `CHANGELOG.md` follows [Keep a Changelog](https://keepachangelog.com), let bump2v cut
the release section:

```ini
[bumpversion:file:CHANGELOG.md]
changelog = keepachangelog
```

A bump from 1.2.3 to 1.3.0 adds a `## [1.3.0] - 2026-12-29` heading under `## [Unreleased]`,
so what you wrote under Unreleased becomes the release. It also updates the compare links at
the bottom, when there are any:

```markdown
[Unreleased]: https://github.com/you/app/compare/v1.3.0...HEAD
[1.3.0]: https://github.com/you/app/compare/v1.2.3...v1.3.0
```

`bump2v init` adds this section by itself when it finds a `CHANGELOG.md` with an
`## [Unreleased]` heading. Without that heading, the bump stops with exit code 4 before any
file is written. In `.bumpversion.toml` or `pyproject.toml`, write `changelog = "keepachangelog"`
in the file's `[[tool.bumpversion.files]]` entry.

## Prereleases: 1.1.0-alpha.0 → beta → rc → 1.1.0

```ini
[bumpversion]
current_version = 1.0.0
parse = (?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(-(?P<pre>alpha|beta|rc)\.(?P<pre_n>\d+))?
serialize =
    {major}.{minor}.{patch}-{pre}.{pre_n}
    {major}.{minor}.{patch}

[bumpversion:part:pre]
optional_value = final
values =
    alpha
    beta
    rc
    final
```

| Command | Version |
|---|---|
| `bump2v minor` | 1.0.0 → 1.1.0-alpha.0 |
| `bump2v pre_n` | 1.1.0-alpha.0 → 1.1.0-alpha.1 |
| `bump2v pre` | 1.1.0-alpha.1 → 1.1.0-beta.0 |
| `bump2v pre` (twice) | → 1.1.0-rc.0 → 1.1.0 |

`final` is the optional value, so it isn't written: `1.1.0`. With this config every `major`,
`minor` and `patch` starts at `alpha.0`. To release straight to a final version, give it:
`bump2v --new-version 1.1.0`.

## Python prereleases (PEP 440): 1.1.0a1 → b1 → rc1 → 1.1.0

PEP 440 writes prereleases without a dash (`1.1.0rc1`), and numbers them from 1:

```ini
[bumpversion]
current_version = 1.0.0
parse = (?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)((?P<pre>a|b|rc)(?P<pre_n>\d+))?
serialize =
    {major}.{minor}.{patch}{pre}{pre_n}
    {major}.{minor}.{patch}

[bumpversion:part:pre]
optional_value = final
values =
    a
    b
    rc
    final

[bumpversion:part:pre_n]
first_value = 1

[bumpversion:file:pyproject.toml]
search = version = "{current_version}"
replace = version = "{new_version}"
```

`bump2v minor` gives `1.1.0a1`, `bump2v pre_n` gives `1.1.0a2`, and each `bump2v pre` moves on to
`1.1.0b1`, `1.1.0rc1` and then `1.1.0`. These are the canonical forms, so PyPI shows them as
you wrote them.

## Calendar versions (CalVer)

For a version that is the release date, give the date as the new version:

```sh
bump2v --new-version "$(date -u +%Y.%m.%d)"     # 2026.12.29
```

The default `parse` reads `2026.12.29` as three numbers, so no other config is needed. For a
Python package, note that PEP 440 drops leading zeros (`2026.01.05` is `2026.1.5`). To keep
the published version and the file the same, use `date -u +%Y.%-m.%-d` (GNU and BSD `date`
both accept `%-m`).

## Dates in files

`{now}` and `{utcnow}` take any `strftime` format, in `replace` and in the commit message:

```ini
[bumpversion:file:README.md]
search = Version {current_version}
replace = Version {new_version} ({now:%Y-%m-%d})
```

## Print the next version without bumping

```sh
bump2v show next.patch                                  # 1.2.4
bump2v plan auto --json | jq -r .new_version            # what `auto` would release
bump2v show current_version                             # 1.2.3
```

`plan` changes nothing, so it's safe in a pull request job, for example to name a preview build.
In GitHub Actions, `bump2v show --github-output` (or the
[`maimul/bump2v/version` step](ci/github-actions.md#read-the-version-check-it-two-read-only-steps))
gives later steps `version`, `tag_name` and `next_major`, `next_minor`, `next_patch`, with no
`grep` on version files.

## Set an exact version

```sh
bump2v --new-version 2.0.0            # no part needed
bump2v plan --new-version 2.0.0       # preview
```

## Tag after the version commit

To commit a build artifact between the version commit and the tag, bump without the tag, then
tag HEAD with `current_version`:

```sh
bump2v patch --no-tag --no-push
# build, git add, git commit
bump2v --tag-only
```

## A protected branch

A branch rule that requires pull requests refuses the version commit, and git only learns this
at push time. Each host has its own way to let a release job through; see
[GitHub Actions](ci/github-actions.md#protected-branches), [GitLab](ci/gitlab.md#let-the-job-push)
and [Bitbucket](ci/other.md#bitbucket-pipelines).

Or don't push to the branch at all: `bump2v release auto --pr` proposes the release in a pull
request (a merge request on GitLab), and the run after it is merged tags it. See
[Release through a pull request](ci/github-actions.md#release-through-a-pull-request).

`bump2v plan` makes a test push (`git push --dry-run` of the same push the release makes, which
changes nothing on the remote) and warns when this identity may not push, the branch has no
upstream, or the remote branch has commits this checkout doesn't. The host's branch rules are checked only at a real push, so the test push can't see them.

## When a release went wrong

Set `repair = True` in the config (`bump2v init` does for new projects), and bump2v fixes three
cases instead of stopping or releasing the wrong number:

- **The version commit landed, its tag didn't.** bump2v tags that commit, pushes the tag and
  reports the release, so the build after it runs.
- **A merge took an older config back** while a newer release is tagged on the branch. bump2v
  bumps from that release, so the version doesn't go backwards.
- **The next tag is taken** by a commit on no branch, as a release whose push failed leaves one.
  bump2v releases the next free version and leaves the tag alone.

Without it, the first case exits 7 and the third exits 5, each with the command that fixes it,
and the second warns. `bump2v plan` shows what repair would do. It never deletes or moves a tag.

## Check before you release

```sh
bump2v check
```

`check` fails with exit code 4 when a file has drifted from `current_version`, or when a tag on
this branch is newer than `current_version` (the config fell behind a release, so the next bump
could collide with a tag that exists). Tags on other branches don't count, so a maintenance
branch at 1.5.3 is fine while `main` is tagged `v2.0.0`. A newer tag on no branch at all, which is
what a release whose push failed leaves behind, gets a warning when the next bump would stop on it. bump2v's
[pre-commit hook](https://github.com/maimul/bump2v#pre-commit-hook) runs it on every commit.

Two branches that publish builds to the same versions (a maintenance branch and `main`, both
pushing `X.Y.Z-dev.N` images to one repository) can drift apart: once `main` is at 4.3.0, a fix
released from the branch as 4.2.1 sorts below every `main` build. Name the other branch and
`check` fails first (exit 4, `version_behind`):

```sh
bump2v check --compare-to origin/main
```

It reads `current_version` from the config on that branch, so it works without tags and in a
shallow clone, as long as the branch was fetched.
