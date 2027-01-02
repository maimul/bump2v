# bump2v

**One command to version any repo:** every file that holds the version, the commit, the tag and the push. It works the same on your laptop, in any CI and for AI coding agents, and it has no dependencies beyond Python and git.

Coming from [bump2version](https://github.com/c4urself/bump2version)? bump2v started as its fork and reads your existing `.bumpversion.cfg` unchanged; the main difference is that it also pushes. See the [migration guide](https://maimul.github.io/bump2v/migrate/).

```zsh
pipx install bump2v       # or: pip install bump2v
bump2v init               # finds where your project keeps its version (every folder), writes .bumpversion.cfg
bump2v plan patch         # shows the new version, the files, the commit and the tag; changes nothing
bump2v patch              # 1.0.0 → 1.0.1 in every file, then commits, tags and pushes
```

![In a small Node project, bump2v init writes the config, bump2v plan auto shows the release a feat commit calls for, and bump2v auto takes package.json from 1.4.2 to 1.5.0, commits, tags and pushes](https://raw.githubusercontent.com/maimul/bump2v/main/docs/demo/demo.gif)

Requires Python 3.11 or newer (older Pythons get 1.6.x). No other dependencies.

Guides for each stack and CI, and for AI coding agents: **https://maimul.github.io/bump2v/**

---

## How it works

bump2v reads your current version from a config file, increments it, rewrites it in every file you specify, commits the change, creates a git tag, and pushes — all in one command. The **source of truth for the version** lives in your project's main file:

| Stack | Source of truth |
|---|---|
| Node.js / React / JS | `package.json` → `"version": "1.0.0"` |
| Python | `appInfo.py` (or any `.py` file) → `__version__ = "1.0.0"` |
| Any other file | Configurable via `.bumpversion.cfg` |

The `.bumpversion.cfg` file tells bump2v where to find and update that version string. **You only need to run bump2v — never edit the version manually.**

---

## Quick Start

**Once per project:** let bump2v find your version and write `.bumpversion.cfg`, then review and commit it.

```zsh
bump2v init
```

**Step 1:** Make your code change.

**Step 2:** Stage and commit.

```zsh
git add .
git commit -m "fix: describe your change here"
```

**Step 3:** Bump the version and push.

```zsh
bump2v patch   # 1.0.0 → 1.0.1  (bug fix)
bump2v minor   # 1.0.0 → 1.1.0  (new feature)
bump2v major   # 1.0.0 → 2.0.0  (breaking change)
```

That's it. bump2v bumps the version, commits, tags, and pushes in one step.

Alternative command aliases: `bumptydumpty`, `versionkaboom`

### Preview first

```zsh
bump2v plan patch          # new version, files, commit message, tag, push; changes nothing
bump2v plan auto --json    # the same as JSON, for scripts and AI agents
bump2v patch --dry-run     # the older form; also changes nothing (--verbose shows each file)
```

`plan` also makes a test push (`git push --dry-run`, which changes nothing on the remote) and warns when this identity may not push or the remote branch has commits this checkout doesn't (`push.preflight` in the JSON). Branch protection rules are checked only by a real push, so they don't show here. With `--no-push` (or `push = False`) there is no test push.

bump2v pushes only what the run itself created. With `--dry-run`, `--no-commit` or `commit = False` there is nothing new, so nothing is pushed.

### Compared with similar tools

| | bump2v | [bump-my-version](https://github.com/callowayproject/bump-my-version) | [Commitizen](https://github.com/commitizen-tools/commitizen) |
|---|---|---|---|
| Needs | Python 3.11+, nothing else | Python, plus Pydantic, rich, click and more | Python, plus Jinja2, PyYAML, questionary and more |
| Config | `.bumpversion.cfg` (bump2version's, unchanged) or `[tool.bumpversion]` | `[tool.bumpversion]`; reads `.bumpversion.cfg` as legacy | `pyproject.toml` or `.cz.toml` |
| Picks the bump from your commits | Yes, `auto` (Conventional Commits) | No | Yes |
| Pushes | The commit and the tag, together or not at all | The tag only (`push_tag`) | No; its CI guide runs `git push` after it |
| Changelog | Moves Keep a Changelog's Unreleased section under the new version | A search and replace you write for `CHANGELOG.md` | Writes it from your commits |

Checked against each tool's own docs in December 2026 (bump-my-version 1.9.1, Commitizen 4.21.3); [background notes](https://github.com/maimul/bump2v/blob/main/docs/research/01-landscape.md). bump2v also covers CI: a GitHub Action that is safe when runs overlap, GitLab templates, a container image, and `--json` with stable exit codes on every command.

---

## Commands

| Command | What it does |
|---|---|
| `bump2v <part>` | Bump, commit, tag and push. `<part>` is `major`, `minor`, `patch` or a part from your config |
| `bump2v auto` | The same, with the part picked from your commit messages (see below) |
| `bump2v release <part\|auto>` | The same as `bump2v <part>`, named explicitly |
| `bump2v plan <part\|auto>` | Show what a bump would do, and test that the push would go through. Changes nothing |
| `bump2v show [field ...]` | Print `current_version`, `files`, `tag_name`, `next.major`, `next.minor`, `next.patch`, ... `--github-output` also writes `version`, `tag_name` and `next_<part>` to `$GITHUB_OUTPUT` |
| `bump2v check` | Fail with exit code 4 if a configured file doesn't contain `current_version`, or a tag on this branch is newer than it. `--compare-to <branch>` (repeatable) also fails when that branch, publishing the same versions, has a higher `current_version`. Warns in a shallow clone, where it sees only some tags |
| `bump2v init [--align] [--main PATH] [--agents]` | Write `.bumpversion.cfg` for this project: every folder with a version (a React frontend, a Python backend, a Rust tool) shares the product's version ([several parts](https://github.com/maimul/bump2v#a-repository-with-several-parts)). With a config already there, it lists the version files the config leaves out. `--align` brings the parts that disagree to the highest version and adds them; `--main` names the file that holds the product's version; `--agents` also adds release instructions for AI coding agents |
| `bump2v --version` | Print bump2v's own version |

Options for every command: `--json` (one JSON result on stdout), `--no-push`, `--push`, `--pr` (release through a pull request, [below](https://github.com/maimul/bump2v#release-through-a-pull-request)), `--repair` (fix a release that went wrong, [below](https://github.com/maimul/bump2v#repair--true--fix-a-release-that-went-wrong)). For CI: `--sync` (fast-forward to the remote branch tip first; exit 7 if the tip is already a version commit), `--retry N` (if another run pushed first, catch up and bump again, up to N times; implies `--sync`), `--github-output` (write `version`, `previous_version`, `tag`, `sha`, `bumped`, `pushed` to `$GITHUB_OUTPUT`), `--summary` (a release card in the job summary, [below](https://github.com/maimul/bump2v#the-release-card)). `bump2v <part> --help` lists every bumpversion option (`--config-file`, `--allow-dirty`, `--no-commit`, `--no-tag`, `--new-version`, ...).

To set an exact version, skip the part: `bump2v --new-version 2.0.0` (or `bump2v plan --new-version 2.0.0` to preview). An unknown part (`bump2v pach`) stops with exit code 2 and lists the parts your config has, before anything is written.

You can run bump2v from any folder of the repository: from a subfolder it uses the nearest config above it (up to the repository root) and runs from that folder.

If your config defines a part named `release`, `bump2v release` on its own still bumps that part; `bump2v release patch` is the command.

### `auto`: pick the bump from your commits

`bump2v auto` (or `bump2v plan auto` to preview) reads the commits since the last release and follows [Conventional Commits](https://www.conventionalcommits.org/). The last release is the newest tag your `tag_name` could have made (`baseline-v{new_version}` → tags matching `baseline-v*`), or, with `tag = False`, the last commit whose subject matches your `message`.

| Commit | Bump |
|---|---|
| `feat: ...` | minor |
| `fix: ...`, `chore: ...`, anything else | patch |
| `feat!: ...`, or a `BREAKING CHANGE:` footer | major |

Scopes count (`feat(auth):` is `feat`), and the highest level across all the commits wins. For a merge commit (`Merge pull request #12 from …`), the PR title on the first line of its body is what counts, so `feat: …` PR titles work even when the commits inside aren't conventional. With no earlier release it bumps patch. With nothing new since the last release it stops with exit code 7. In a shallow clone that hides the last release, bump2v first fetches the rest of the history (`fetch-depth: 0` in GitHub Actions saves that step); if it can't, it stops with exit code 1 instead of guessing.

**Commits your pipeline makes for itself** (say it commits the digest of the image it built, `ci: store the image digest [skip ci]`) are still commits, so the next run, or a re-run, would release a patch for them. List them in `ignore_commits`, one regular expression per line, and `auto` leaves them out:

```ini
[bumpversion]
ignore_commits =
    ^ci: store the image digest
    ^chore\(deps\): pin digests
```

Each pattern is searched for in a commit's subject, and in a merge commit's pull request title; GitHub's squash-merge suffix (` (#12)`) is dropped first, so a pattern may end in `$`. In TOML it's a list (`ignore_commits = ['^ci: store the image digest']`). The report and `--json` (`auto.ignored`) list what was left out, so a broad pattern can't hide a change quietly. When every new commit is left out, it stops with exit code 7 (nothing to release), and its `--json` error lists them in `ignored`. It's off unless you set it. bump2v 1.14 and older don't know the key and count those commits, so pin 1.15 or later.

---

## Setup by project type

### Node.js / React

The version lives in `package.json`. bump2v finds and updates it there.

**`.bumpversion.cfg`:**
```ini
[bumpversion]
current_version = 1.0.0
commit = True
tag = True
message = Version Updated: {current_version} → {new_version} 🚀 [skip ci]

[bumpversion:file:package.json]
search = "version": "{current_version}"
replace = "version": "{new_version}"
```

The `current_version` in `.bumpversion.cfg` must always match the `"version"` field in `package.json`. bump2v keeps them in sync automatically — never edit either one by hand.

---

### Python

The version lives in `appInfo.py` (or wherever you store your app metadata).

**`app/appInfo.py`:**
```python
app_name = "Your App Name"
__version__ = "1.0.0"
description = "Describe your app here"
```

**`main.py`:**
```python
from appInfo import __version__, app_name, description

app = FastAPI(
    title=app_name,
    description=description,
    version=f"🏭 Prod:{__version__}",
)
```

**`.bumpversion.cfg`:**
```ini
[bumpversion]
current_version = 1.0.0
commit = True
tag = True
message = Version Updated: {current_version} → {new_version} 🚀 [skip ci]

[bumpversion:file:app/appInfo.py]
search = __version__ = "{current_version}"
replace = __version__ = "{new_version}"
```

Again, `current_version` in `.bumpversion.cfg` must match `__version__` in `appInfo.py`. bump2v keeps them in sync.

---

### Multiple files

You can target as many files as needed:

```ini
[bumpversion]
current_version = 1.0.0
commit = True
tag = True

[bumpversion:file:package.json]
search = "version": "{current_version}"
replace = "version": "{new_version}"

[bumpversion:file:app/appInfo.py]
search = __version__ = "{current_version}"
replace = __version__ = "{new_version}"
```

### A repository with several parts

A product often lives in one repository with several parts: a React frontend, a FastAPI backend, a
Rust tool. `bump2v init` reads every folder git tracks, and gives them one version:

```text
$ bump2v init
Found: FastAPI (backend), React + TypeScript (frontend), Rust (tools/cli)
Wrote .bumpversion.cfg for version 2.3.0 (main: frontend/package.json):
  frontend/package.json          "version": "{current_version}"
  backend/pyproject.toml         version = "{current_version}"
  backend/app/__init__.py        __version__ = "{current_version}"
skipped tools/cli/Cargo.toml: has 1.4.0, not 2.3.0
bump2v init --align would set 2.3.0 in every part:
  tools/cli/Cargo.toml           1.4.0 → 2.3.0
Review it, commit it, then preview a release with: bump2v plan patch
```

- **The main version** is the one in a version file at the root (`package.json`, `pyproject.toml`,
  `VERSION`, ...), as before. Without one, it's the app people see (React, Next.js, Vue, Svelte,
  Angular, Expo, ...), then the other manifests. A placeholder `0.0.0` comes last (at the root
  too, when other parts have real versions), and among equals the version that most parts share
  wins. `--main PATH` picks the file yourself.
- **Parts at that version** go in the config. A part at another version is listed and left out;
  `init` warns when it's above the main version, or when a newer `v*` release is tagged on the
  branch, and shows what `--align` would change. `bump2v init --align` rewrites those files to the
  highest version found (the main one, a part's, or the newest release tag's), through the same
  search the config uses, and adds them. It checks every file before it writes any, and leaves out
  a version that isn't MAJOR.MINOR.PATCH (a prerelease, `1.2.3+45`). Run `bump2v check`
  afterwards.
- **Left out by where they are:** anything git ignores, `node_modules` and other vendored or build
  folders, and folders for tests, fixtures, examples, templates, docs and benchmarks. In a declared
  workspace (npm, yarn or pnpm `workspaces`, Cargo `[workspace] members`, uv), only its members
  count. Every file left out is printed with the reason.
- **Packages that each keep a version of their own** are left out of the product's version: the
  members of a workspace, or three or more sibling folders such as `services/*`, with three or more
  versions among them or each at a version no other one has. (`apps/a` and `apps/b` at 2.3.0 with
  `apps/c` at 0.1.0 is one product with a part behind, which `--align` brings up.) When the
  repository has no version at its root, `init` then stops without writing anything and asks for
  `--main`. A config per package comes with monorepo support.
- **Another release tool:** with changesets, Lerna, release-please, semantic-release or Commitizen
  in the repository, `init` warns that two tools would set the same versions, and `--align` changes
  nothing.
- **A config already there** isn't changed. `init` lists the version files it doesn't cover, with
  their versions (and `missing` in `--json` holds the section to paste). `bump2v init --align` adds
  them to the config in its own format (INI or TOML, line endings kept) at its `current_version`,
  bringing those below it up; it never raises `current_version` (a release does that), so a file
  above it stays out, with the command to release that version first.
- **Lockfiles** (`package-lock.json`, `Cargo.lock`) also record the version. `init` names them;
  bump2v doesn't edit them yet. `npm ci` accepts the old version in `package-lock.json`, and the
  next `cargo build` refreshes `Cargo.lock`.
- **Labels** like "FastAPI" or "React + TypeScript" come from the dependencies, for the output only.
  Go modules take their version from git tags, so there's nothing to bump in `go.mod`; Maven,
  Gradle, .NET, Composer and Ruby gems are named but not read yet (add them to the config by
  hand).

---

## Semantic Versioning

| Command | Example | When to use |
|---|---|---|
| `bump2v patch` | `1.0.0 → 1.0.1` | Bug fixes, minor improvements |
| `bump2v minor` | `1.0.0 → 1.1.0` | New backward-compatible features |
| `bump2v major` | `1.0.0 → 2.0.0` | Breaking changes |
| `bump2v auto` | any of the above | Let the commit messages decide |

---

## GitHub Action

```yaml
on:
  push:
    branches: [development]

concurrency:                       # one release at a time per branch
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
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0           # auto reads the commits since the last release
      - id: bump
        uses: maimul/bump2v@v1     # the newest 1.x; or pin a commit SHA, see below
        with:
          part: auto               # major, minor, patch or auto (the default)

  build:
    needs: release
    steps:
      - uses: actions/checkout@v7
        with:
          ref: ${{ needs.release.outputs.sha }}   # build the version commit itself
```

What the action does for you:

- **Bumps from the branch tip.** CI checks out the commit that triggered the run; if another run pushed since, the action fast-forwards first instead of bumping a stale commit.
- **Retries a lost race.** If another run still pushes first, it drops its own version commit and tag, catches up and bumps again (`retry`, default 3).
- **Skips a released tip.** If the branch tip is already a version commit, it succeeds with `bumped=false` and the current version, so later steps still have a version to use.
- **Pushes atomically.** The branch and tag land together or not at all, so no orphan tags. It names exactly the branch and the new tag, so a lightweight tag, an upstream with another name or `push.default = nothing` can't get in the way, and it tries again when the network or the host fails.
- **Outputs** `version`, `previous-version`, `tag`, `sha` (the commit to build), `bumped`, `pushed`.
- **Runs from its own commit.** No `pip install`, nothing downloaded; pin it by SHA and that exact code runs. Needs Python 3.11+ on the runner (GitHub-hosted runners have it).
- **Makes the GitHub Release** when you ask: `github-release: "true"` creates it for the new tag, with GitHub's generated notes.
- **Shows a release card** in the job summary: the version and why, the tag, the commit, the files and the push; or, when it stops, why and what to do ([below](https://github.com/maimul/bump2v#the-release-card)). `summary: "false"` leaves it out.

Inputs: `part` (`auto`), `push` (`true`), `retry` (`3`), `working-directory` (`.`), `args` (extra bump2v options), `github-release` (`false`), `pull-request` (`false`; [release through a pull request](https://github.com/maimul/bump2v#release-through-a-pull-request)) `token` (the token that opens that pull request) and `summary` (`true`). In pull-request mode the step also outputs `pull-request` (its URL) and `proposed-version`.

### The release card

On the run's summary page, each release gets a card like this one. The Action adds it (`summary: "false"` turns it off); elsewhere, `--summary` writes it to `$GITHUB_STEP_SUMMARY`, with `release`, `bump` and `plan`.

> **bump2v: released 1.4.0**
>
> | | |
> |---|---|
> | Version | `1.3.2` → **`1.4.0`** |
> | Why | minor, from 2 commits since `v1.3.2` |
> | Tag | `v1.4.0` |
> | Commit | `5e14d6f` |
> | Files | `package.json`, `VERSION` |
> | Push | pushed |
>
> ▸ 2 commits, 1 ignored (each with the bump it counted for)

A run that releases nothing says why ("No commits since v1.4.0"), and lists what `ignore_commits` left out. A run that stops says why, with the fix (the branch rule to bypass, the permission to add). In pull-request mode the card names the tag it made and the pull request it opened. The card only reports: it never changes the exit code or the outputs, and a card that can't be written is a warning.

**Two read-only steps** in the same repository change nothing:

```yaml
      - id: version
        uses: maimul/bump2v/version@v1   # outputs version, tag-name, next-major, next-minor, next-patch
      - uses: maimul/bump2v/check@v1     # fails on a version file that drifted, or a newer tag on the branch
        with:
          compare-to: origin/main        # optional: also fail if main, publishing the same versions, is ahead
```

Use `version` in a job that builds or deploys what an earlier run released, and `check` on pull requests (with `fetch-depth: 0` for the tag checks). For image tags per environment and Argo CD, Kargo or Flux deploying them, see [Promote one build](https://maimul.github.io/bump2v/ci/gitops/).

**Pinning.** `@v1` follows the newest 1.x release. It moves only after that version has passed the tests on Linux, macOS and Windows and reached PyPI, and it never moves to 2.0. A tag can still be moved, so for a pipeline that must run exactly the code you reviewed, pin the commit, as GitHub recommends for third-party actions:

```yaml
        uses: maimul/bump2v@271fd9337f542aef1e4733ff470a8c4a065dec2b  # v1.12.0
```

`git ls-remote https://github.com/maimul/bump2v 'refs/tags/v1.12.0^{}'` prints the commit for a version. Dependabot (`package-ecosystem: github-actions`) keeps SHA pins up to date.

---

## In CI pipelines

```yaml
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0   # auto reads the commits since the last tag
      - name: Bump, tag and push
        id: bump
        run: |
          pip install "bump2v>=1.8,<2"
          bump2v release auto --sync --retry 3
          echo "version=$(bump2v show current_version)" >> "$GITHUB_OUTPUT"
```

- Pin a version range (`bump2v>=1.8,<2`) so a new major release can't change your pipeline.
- When git has no user set and `CI` is set, bump2v commits as `github-actions[bot]` on GitHub Actions (or `bump2v` elsewhere), so no `git config` step is needed.
- `bump2v show current_version` prints just the version; no need to grep the config.
- `bump2v release auto --json` returns the old and new version, files, commit SHA, tag and push result in one object.
- `--no-push` commits and tags without pushing, for jobs that push later or not at all.
- Pushes made with `GITHUB_TOKEN` don't start new workflow runs, so the version commit won't trigger the pipeline again. Use a `concurrency` group so two releases never race.
- bump2v stops before writing anything if the new tag already exists (exit 5), or if there is no branch to push to (exit 6): a detached HEAD (`detached_head`), a branch with no upstream (`no_upstream`), or one that tracks a branch of another name (`upstream_mismatch`, as `git checkout -b feature origin/main` sets up; `push.default = upstream` pushes there on purpose). Before 1.14 these failed after the commit and tag were made, as `push_failed`.
- On a CI that checks out a detached commit, bump2v first puts back the branch the CI names: GitLab, Bitbucket, Jenkins, Azure Pipelines, CircleCI, Buildkite, Travis CI and Drone, and elsewhere `BUMP2V_BRANCH`. It does so only when the checked-out commit is on that branch, and it refuses pull request runs, which check out a merge commit instead of a branch.
- When a push fails, the error says why, with the fix: a branch rule (and where to add a bypass), commits that must be signed, a missing permission (`contents: write`), or the network (tried three times first). It also gives the commands that push the version commit and tag later, or undo them. With `--json`, `error.reason` names the cause, and `retryable` is true only for the network. If the commit landed but its tag didn't, the next run says so, and `bump2v --tag-only` tags it (also when the version commit has `[skip ci]`).
- The branch and the tag are pushed together (`git push --atomic`): if the push is rejected because another run pushed first, no tag is left behind on the remote to block the next bump.

---

## Release through a pull request

When nobody may push to `main`, not even a release job, let bump2v propose each release in a pull request instead:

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
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - id: bump
        uses: maimul/bump2v@v1
        with:
          pull-request: "true"
```

1. A push to `main` with changes to release: bump2v commits the bump on its own branch, `bump2v/release-main`, and opens a pull request into `main` that lists the changes. `main` isn't touched, and nothing is tagged.
2. More changes land: the same pull request is updated to the new version (a `feat:` after a `fix:` turns 1.4.1 into 1.5.0). A run with nothing new leaves the branch alone, so approvals stay.
3. You merge the pull request (squash, merge or rebase): the run on `main` tags the merged commit, pushes the tag, and reports `bumped=true` with its `sha`, so the build jobs after it run as usual. The next change starts the next pull request.

Outside GitHub Actions: `bump2v release auto --pr` (or `pull_request = True` in the config; bump2v 1.13 and older ignore that key and push straight to the branch, so pin 1.14 or later). On GitHub it opens the pull request with `GITHUB_TOKEN`, `GH_TOKEN` or your `gh` login; on GitLab with push options (`merge_request.create`), so no token is needed beyond the push. Elsewhere it pushes the branch and tells you to open the pull request. `bump2v plan auto --pr` shows what would be proposed, and what the next run would tag.

- In the repository's settings, Actions > General > Workflow permissions: tick "Allow GitHub Actions to create and approve pull requests".
- Pull requests opened with the default `GITHUB_TOKEN` start no workflow runs, so their checks don't run. Pass a GitHub App token as `token` (and to `actions/checkout`) to have them run.
- bump2v owns `bump2v/release-*`: when more changes land it replaces the one commit there (a force push with a lease, so two runs can't overwrite each other), and commits you push to that branch are replaced too, as the pull request says. It never force-pushes any other branch. If a rule blocks force pushes on every branch, leave `bump2v/release-*` out of it. After a merge the branch stays until the next release reuses it; turn on "Automatically delete head branches" (Settings > General) to have GitHub remove it. On GitLab the merge request removes it.
- It needs `tag = True`, with a `tag_name` whose only placeholder is `{new_version}` (the default `v{new_version}` is fine): the missing tag is how bump2v knows a merged pull request still has to be released. Without it, `--pr` stops before changing anything.
- The version commit leaves out `[skip ci]`, so the merge starts the run that tags it.
- The first run in this mode also tags a version commit on the branch whose tag never landed. A version set by hand in an ordinary commit is never tagged for you: bump2v warns and prints the `git tag` command, in case that commit was a release.
- If the release is tagged but the next pull request can't be opened (a missing permission, say), the step still succeeds and reports the release, with a warning; the next run tries the pull request again.

---

## GitLab CI/CD and other CI

GitLab templates in the CI/CD component format (`templates/release.yml`, `templates/check.yml`), run in the bump2v image:

```yaml
include:
  - remote: https://raw.githubusercontent.com/maimul/bump2v/v1.14.1/templates/release.yml
    inputs:
      branches: /^(development|main)$/
  - remote: https://raw.githubusercontent.com/maimul/bump2v/v1.14.1/templates/check.yml
```

Later jobs get `BUMP2V_VERSION`, `BUMP2V_SHA` (the commit to build), `BUMP2V_TAG` and `BUMP2V_BUMPED`. Setup (the push token, inputs): [GitLab guide](https://maimul.github.io/bump2v/ci/gitlab/).

For any other CI, the container image `ghcr.io/maimul/bump2v` (tags `1.11.0`, `1.11`, `1`, `latest`; amd64 and arm64) has Python, git and bump2v, and no entrypoint: [any other CI](https://maimul.github.io/bump2v/ci/other/).

```zsh
docker run --rm -v "$PWD:/repo" ghcr.io/maimul/bump2v:1 bump2v plan auto
```

---

## pre-commit hook

Refuse a commit when a file listed in your config no longer holds `current_version`, because someone (or an agent) edited a version by hand:

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/maimul/bump2v
    rev: v1.14.1
    hooks:
      - id: bump2v-check
```

The hook runs `bump2v check`: it only reads files, with no network and no git writes, and bump2v's own version commits pass it. For a config elsewhere, add `args: [--config-file, release.cfg]`.

---

## Using with AI coding agents

```zsh
bump2v init --agents
```

adds a **Releasing** section to `CLAUDE.md` (or `AGENTS.md`) that tells Claude Code, Codex, Cursor and other agents to preview with `bump2v plan auto --json`, release with `bump2v release auto`, check with `bump2v check`, and never edit versions by hand.

To let an agent preview freely but ask before it releases, in Claude Code's `.claude/settings.json`:

```json
{
  "permissions": {
    "allow": ["Bash(bump2v plan *)", "Bash(bump2v show *)", "Bash(bump2v check *)"],
    "ask": ["Bash(bump2v release *)"]
  }
}
```

Output is plain text (no emoji) when it isn't going to a terminal, or when `NO_COLOR`, `CI` or `CLAUDECODE` is set.

---

## Exit codes and JSON output

| Exit code | Meaning |
|---|---|
| 0 | Done |
| 1 | Other error |
| 2 | Bad arguments or config |
| 3 | Working tree has uncommitted changes |
| 4 | A configured file doesn't contain the current version, there is no current version, or (`check`) a tag on this branch is newer, or a `--compare-to` branch is ahead |
| 5 | The new tag already exists |
| 6 | Push failed: the commit and tag are local, and the error says why and gives the commands to push or undo them. Or there is no branch to push to (a detached HEAD, no upstream), and nothing was written |
| 7 | Nothing to release |

Exit code 1 with the error code `commit_failed` means a git hook (pre-commit, commit-msg) or commit signing refused the version commit. bump2v has put the files and the git index back as they were, so fix what git reported and run it again. If the hook shouldn't run on version commits, set `commit_args = --no-verify`.

With `--json`, stdout carries one object (abbreviated here) and messages stay on stderr:

```json
{
  "format_version": "1.7",
  "command": "plan",
  "ok": true,
  "current_version": "1.2.3",
  "new_version": "1.3.0",
  "part": "minor",
  "files": [{"path": "package.json", "changed": true, "matches": 1}],
  "commit": {"enabled": true, "message": "Version Updated: 1.2.3 → 1.3.0", "sha": null},
  "tag": {"enabled": true, "name": "v1.3.0", "created": false},
  "push": {"enabled": true, "pushed": false}
}
```

On failure: `"ok": false`, `"exit_code"`, and `"error": {"code", "message", "hint", "retryable"}`. A failed push also has `"reason"`: `protected_branch`, `unsigned_commits`, `permission_denied`, `unreachable`, `remote_ahead`, `tag_exists` or `tag_not_pushed`. `format_version` changes minor for added fields and major for removed or renamed ones. 1.3 added `shallow`, `compared_to` and `version_behind` to `check`, and the `version` result of `--version --json`. 1.4 added `error.reason`, and `has` (the version a drifted file holds instead) to `check`'s `files`. 1.5 added, in pull-request mode, `mode` (`"pull_request"`), `pull_request` (`branch`, `base`, `version`, `sha`, `pushed`, `url`, `number`, `created`, `host`) `released` (the merged release this run tagged: `tag`, `version`, `previous_version`, `sha`) and, when the release was tagged but the next pull request failed, `warning` (`code`, `message`, `hint`); there `push.pushed` stays false, because nothing is pushed to the base branch. 1.5 also added `repaired`, a list of what `repair` did (`action`: `tagged`, `realigned` or `skipped`, with `tag` and `to`). 1.6 added to `init`: `parts` (each folder: `path`, `labels`, `files`, `note`), `main`, `owners` (other release tools: `tool`, `file`), `separately_versioned` (`folder`, `parts`, `versions`), `lockfiles`, `missing` (version files an existing config leaves out, with the `section` to paste), what `--align` would change (`align_plan`: `path`, `from`, `to`) and what it did (`aligned`, `added`). A repository of separately versioned packages with no root version fails with the code `separately_versioned`. 1.7 added `ignored` to `auto` (the subjects `ignore_commits` left out), and to the `nothing_to_release` error when it left out every new commit.

---

## Advanced Flags

### `--no-push` / `push = False` — Commit and tag without pushing

```zsh
bump2v patch --no-push
```

Or set `push = False` in `[bumpversion]`; `--push` overrides it for one run.

---

### `repair = True` — Fix a release that went wrong

```ini
[bumpversion]
repair = True
```

With `repair = True` (or `--repair` for one run), bump2v fixes three ways a release goes wrong instead of stopping or releasing the wrong version:

| What happened | Without repair | With repair |
|---|---|---|
| The version commit reached the branch, its tag didn't (a push cut off, a tag rule) | Exit 7 with a warning: nothing to release | Tags that commit, pushes the tag, and reports the release (`bumped=true`) so it gets built |
| A merge took an older config back, below a release tagged on this branch (`v1.2.0` is there, the config says 1.1.0) | Releases 1.1.1, which sorts below 1.2.0, with a warning | Releases 1.2.1 from 1.2.0 |
| The next version's tag is on a commit that isn't on this branch (a release whose push failed, or another branch's release) | Exit 5 | Releases the next free version (1.0.2 past a taken `v1.0.1`) and leaves the tag alone, since it may have published |

It never deletes or moves a tag, never pushes a tag without its commit, never steps past a major version, never overrides a `--new-version` you give, and realigns only to a tag whose commit has that version in this config. `plan` shows what it would do (`repaired` in `--json`). `bump2v init` writes `repair = True` in new configs; a config without it keeps the old results. Needs bump2v 1.14 or later; older versions ignore it.

---

### `replace_all` — Bump only the first match

By default every match of `search` in a file is replaced. If the same version string appears elsewhere (a dependency pinned to the same version), bump only the first match:

```ini
[bumpversion:file:pyproject.toml]
search = version = "{current_version}"
replace = version = "{new_version}"
replace_all = False
```

`bump2v plan` warns when a search matches more than once. `bump2v init` sets `replace_all = False` for `pyproject.toml` and `Cargo.toml`.

---

### `changelog = keepachangelog` — Cut the release in CHANGELOG.md

```ini
[bumpversion:file:CHANGELOG.md]
changelog = keepachangelog
```

For a changelog in the [Keep a Changelog](https://keepachangelog.com) format, a bump adds `## [1.3.0] - 2026-12-29` under `## [Unreleased]` and updates the compare links at the bottom (`[Unreleased]: …/compare/v1.3.0...HEAD`, plus a `[1.3.0]: …/compare/v1.2.3...v1.3.0` line). `search` and `replace` aren't used. Without an `## [Unreleased]` heading, the bump stops with exit code 4 before anything is written. `bump2v init` adds the section when it finds such a changelog. More in the [recipes](https://maimul.github.io/bump2v/recipes/).

---

### `--tag-only` — Tag without bumping

Tags the current HEAD using `current_version` from config, without bumping or committing. Useful when you need to commit a build artifact **between** the version bump commit and the release tag.

```zsh
bump2v patch --no-tag       # bump + commit, skip the tag
# ... build artifact, git add artifact, git commit ...
bump2v --tag-only           # now tag HEAD with the bumped version
```

Fixes [#256](https://github.com/c4urself/bump2version/issues/256).

---

### `--ignore-missing-version` — Skip files where version string is not found

When using glob patterns, some matched files may not contain a version string. Instead of crashing, bump2v logs a warning and skips those files.

```zsh
bump2v patch --ignore-missing-version
```

Or set it permanently in config:

```ini
[bumpversion]
ignore_missing_version = True
```

Fixes [#267](https://github.com/c4urself/bump2version/issues/267).

---

### `--extra-files` — Include generated files in the bump commit

Stage additional files (e.g. build artifacts, generated docs) alongside the version bump commit, even if they were not modified by bumpversion. Files can be dirty or untracked.

```zsh
bump2v patch --extra-files docs/changelog.md dist/summary.txt
```

Or set them in config:

```ini
[bumpversion]
extra_files = docs/changelog.md dist/summary.txt
```

Fixes [#259](https://github.com/c4urself/bump2version/issues/259).

---

### `sign_tags` config fix

Setting `sign_tags = False` in `.bumpversion.cfg` now works correctly. Previously it was silently ignored, causing GPG signing attempts to fail.

```ini
[bumpversion]
sign_tags = False
```

Fixes [#269](https://github.com/c4urself/bump2version/issues/269).

---

## Full config reference

```ini
[bumpversion]
current_version = 1.0.0       # must match the version in your source of truth file
commit = True
tag = True
sign_tags = False
message = Version Updated: {current_version} → {new_version} 🚀 [skip ci]
tag_name = v{new_version}
tag_message = Release {new_version}
commit_args =
ignore_missing_version = False
extra_files =
push = True                   # False: commit and tag, but don't push
pull_request = False          # True: release through a pull request (as --pr)
repair = False                # True: fix a release that went wrong (as --repair)
ignore_commits =              # regexes, one per line: commits `auto` leaves out
replace_all = True            # False: bump only the first match in each file
allow_dirty = False

[bumpversion:file:package.json]
search = "version": "{current_version}"
replace = "version": "{new_version}"
```

bump2v looks for its config in this order and uses the first it finds: `--config-file`, `$BUMP2V_CONFIG`, `.bumpversion.cfg`, `.bumpversion.toml`, `pyproject.toml` with a `[tool.bumpversion]` table, `setup.cfg`. With none of these in the current folder, it looks in the folders above, up to the repository root.

A bump changes only the `current_version` line of the config, so comments, multi-line values and spacing stay as you wrote them (in `.bumpversion.cfg`, `setup.cfg` and TOML alike).

In a multi-line `search` or `replace`, a line that starts with `#` or `;` is part of the value (a Markdown heading, say), not a comment, and indentation beyond the first line's is kept (for YAML).

A search that starts or ends with a digit doesn't match inside a longer number: with `current_version = 1.2.3`, `11.2.3` and `1.2.34` are left alone, while a four-part `1.2.3.0` (an `AssemblyVersion`, say) still becomes `1.2.4.0`.

### TOML config

`.bumpversion.toml` and `pyproject.toml` use the `[tool.bumpversion]` table (the same format as bump-my-version):

```toml
[tool.bumpversion]
current_version = "1.0.0"
commit = true
tag = true

[[tool.bumpversion.files]]
filename = "pyproject.toml"
search = 'version = "{current_version}"'
replace = 'version = "{new_version}"'
replace_all = false
```

bump2v updates `current_version` by editing that one line, so comments and formatting stay. Options it doesn't support (hooks, `regex`, ...) are reported and ignored.

---

## Tips

Remove all local tags if you need to reset:

```zsh
git tag -l | xargs -n 1 git tag -d
```

---

## Contributors

Maintained and extended by [@maimul](https://github.com/maimul).

Built on top of [bump2version](https://github.com/c4urself/bump2version) by Christian Verkerk.
