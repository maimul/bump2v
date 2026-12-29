# What users of bump2version and its successors still struggle with, checked against bump2v (as of 2026-12-29)

Sections 1–3 come from the issue trackers. On 2026-12-29 every issue was downloaded through the
GitHub API from [c4urself/bump2version](https://github.com/c4urself/bump2version/issues) (177
issues, 90 open; 108 PRs, 25 open), the original
[peritus/bumpversion](https://github.com/peritus/bumpversion/issues) (163 issues, 77 open), and
[callowayproject/bump-my-version](https://github.com/callowayproject/bump-my-version/issues) (164
issues, 1 open). Issues were ranked by reactions × 2 + comments. Each one that bears on bump2v was
then reproduced against bump2v 1.11.2 in a throwaway repo. Counts are written `r` (reactions) and
`c` (comments) as of that day. Issue links: `#N` is bump2version, `pbv#N` is the original
bumpversion, and `bmv#N` is bump-my-version.

Section 4 covers what DevOps and CI users say outside these trackers. It does not repeat
[01-landscape.md](01-landscape.md#q3-common-user-complaints) or
[03-distribution-ci.md](03-distribution-ci.md#5-ci-pitfalls-for-a-tool-that-commits-tags-and-pushes).

## 1. Upstream issues bump2v already solves

### Takeaway
bump2v already closes most of the upstream issues with the most engagement. Leave these off the
backlog and use them as proof points in the README and the launch post. The upstream issues stay
open because bump2version is unmaintained.

### Cited Findings (each checked against bump2v 1.11.2 unless marked)
| Upstream issue | What users asked for | In bump2v |
|---|---|---|
| [#42](https://github.com/c4urself/bump2version/issues/42) r66 c29, [pbv#192](https://github.com/peritus/bumpversion/issues/192) r47 | Config in `pyproject.toml`: the most-wanted request across both trackers | `[tool.bumpversion]` in `pyproject.toml` and `.bumpversion.toml` (1.7) |
| [#57](https://github.com/c4urself/bump2version/issues/57) r5 c19, [bmv#15](https://github.com/callowayproject/bump-my-version/issues/15) c6, [bmv#195](https://github.com/callowayproject/bump-my-version/issues/195) c4 | Print the current version for scripts | `bump2v show`, `--json` |
| [#188](https://github.com/c4urself/bump2version/issues/188) c8 | A GitHub Action | `maimul/bump2v@v1` (1.7), also GitLab templates and an image (1.11) |
| [#224](https://github.com/c4urself/bump2version/issues/224) c3 | Fail when the tag already exists | Exit 5 before anything is written (verified) |
| [#223](https://github.com/c4urself/bump2version/issues/223) c5, [pbv#82](https://github.com/peritus/bumpversion/issues/82) c9 | Mixed line endings crash or get rewritten | Line endings and BOM kept byte for byte (1.7) |
| [#198](https://github.com/c4urself/bump2version/issues/198) c3, [pbv#120](https://github.com/peritus/bumpversion/issues/120) c8, [pbv#162](https://github.com/peritus/bumpversion/issues/162) r2 | A custom `search` that misses falls back to replacing the bare version anywhere | No fallback for a custom search; exit 4 (1.7) |
| [#4](https://github.com/c4urself/bump2version/issues/4) c7, [#87](https://github.com/c4urself/bump2version/issues/87) | The version appears more than once in a file | `replace_all = False` bumps the first match only; `plan` warns when a search matches several places |
| [#256](https://github.com/c4urself/bump2version/issues/256), [#267](https://github.com/c4urself/bump2version/issues/267) r3, [#269](https://github.com/c4urself/bump2version/issues/269), [#259](https://github.com/c4urself/bump2version/issues/259) | Tag separately, ignore a missing version, `sign_tags = False`, stage extra files | `--tag-only`, `--ignore-missing-version`, `sign_tags`, `--extra-files`. bump2v's own upstream PRs [#281](https://github.com/c4urself/bump2version/pull/281)–[#284](https://github.com/c4urself/bump2version/pull/284) are open and unmerged |
| [#84](https://github.com/c4urself/bump2version/issues/84) | Push the tag | Pushes by default, commit and tag in one atomic push; `--retry N` bumps again when another run pushed first |
| [#285](https://github.com/c4urself/bump2version/issues/285) (2026) | bump2version 1.0.1 breaks on Python 3.15 | CI runs 3.11–3.15 on Linux, macOS and Windows |
| [pbv#125](https://github.com/peritus/bumpversion/issues/125) r6 | The git hash in the version | `{commit_sha}` and `{distance_to_latest_tag}` work in `serialize` (verified) |
| [#133](https://github.com/c4urself/bump2version/issues/133) r15 c8, [pbv#150](https://github.com/peritus/bumpversion/issues/150) r7 | The release date in `replace` | `{now:%Y-%m-%d}` works (verified). Inherited, but undocumented in the README |
| [#124](https://github.com/c4urself/bump2version/issues/124) r2 c9, [bmv#62](https://github.com/callowayproject/bump-my-version/issues/62) c9 | pre-commit | Hook `bump2v-check` (1.10). A hook that *rejects the version commit* is still broken: see B5 |
| [bmv#381](https://github.com/callowayproject/bump-my-version/issues/381) c4 | An atomic bump: all files or none | Every file is checked before any is written, and restored if a write fails (1.7). Not after a failed commit: see B5 |
| [bmv#237](https://github.com/callowayproject/bump-my-version/issues/237) c8 | Commit extra files with the bump | `--extra-files` |
| [bmv#370](https://github.com/callowayproject/bump-my-version/issues/370) r6 c5, [bmv#172](https://github.com/callowayproject/bump-my-version/issues/172) c6, [bmv#32](https://github.com/callowayproject/bump-my-version/issues/32), [bmv#300](https://github.com/callowayproject/bump-my-version/issues/300) c5 | bump-my-version broke on click 8.3, pydantic 2 and prompt-toolkit conflicts, and fails to compile with Nuitka | No runtime dependencies, so none of these can happen |

### Inferences
- "Fixes N long-standing bump2version issues" can be said with links. That is a stronger
  migration pitch than "fork of".
- bump-my-version's dependency breakage (four issues) is concrete evidence for the zero-dependency
  claim.

## 2. Upstream bugs still present in bump2v (verified 2026-12-29)

### Takeaway
Eight reported bugs reproduce in bump2v 1.11.2. Two of them silently write wrong content (B1, B2).
Each is small, and each has an upstream issue to cite when it is fixed.

Status: B1, B2 and B4–B7 are fixed in 1.11.4 (T-034), each with a test that fails on 1.11.3.
B3 and B8 are fixed in 1.12.0 (T-035), along with a built-in Keep a Changelog target, the push
preflight in `plan` and the recipes page. For B8, `check` fails when a newer tag is on the branch,
and warns when a newer tag on no branch (the orphan a failed push leaves) would stop a bump with
exit 5; JSON lists every such orphan.

### Cited Findings
- **B1. A version inside a longer version is replaced.** [#71](https://github.com/c4urself/bump2version/issues/71)
  r2 c10. With `current_version = 1.2.3` and the default search, `bump2v patch` turned
  `lib 11.2.3` into `lib 11.2.4` and `other 1.2.34` into `other 1.2.44`. `plan` warned "3 matches",
  but the bump went ahead.
- **B2. Bumping rewrites the whole INI config and loses parts of it.**
  [#185](https://github.com/c4urself/bump2version/issues/185) r9 c5,
  [#201](https://github.com/c4urself/bump2version/issues/201),
  [pbv#78](https://github.com/peritus/bumpversion/issues/78) r4 c5,
  [pbv#65](https://github.com/peritus/bumpversion/issues/65) c12,
  [pbv#179](https://github.com/peritus/bumpversion/issues/179); unmerged fix PRs
  [#163](https://github.com/c4urself/bump2version/pull/163) and [#161](https://github.com/c4urself/bump2version/pull/161).
  After one bump, `.bumpversion.cfg` had lost a comment line, the continuation lines of a multi-line
  `replace`, and the leading spaces of `search = ␣␣version: {current_version}`. The cause is that
  `_compute_config_update` (`bump2v/bumpversion/cli.py`) re-serialises every INI config, including
  `setup.cfg`, through `configparser`. A TOML config already has only its `current_version` line
  changed.
- **B3. Multi-line `replace` lines that start with `#` are dropped, and leading spaces are
  stripped.** [#235](https://github.com/c4urself/bump2version/issues/235) r2,
  [#199](https://github.com/c4urself/bump2version/issues/199) c8,
  [pbv#199](https://github.com/peritus/bumpversion/issues/199) r7,
  [pbv#123](https://github.com/peritus/bumpversion/issues/123) r5,
  [pbv#103](https://github.com/peritus/bumpversion/issues/103),
  [pbv#217](https://github.com/peritus/bumpversion/issues/217). The Keep a Changelog recipe
  (`replace = ## [Unreleased]` plus a `## [{new_version}] - {now:%Y-%m-%d}` line) left
  `CHANGELOG.md` unchanged. The INI parser treats the indented `## …` line as a comment.
- **B4. An unknown part plans a no-op and then crashes.** [#195](https://github.com/c4urself/bump2version/issues/195)
  r3 c4, [pbv#24](https://github.com/peritus/bumpversion/issues/24) c8,
  [pbv#200](https://github.com/peritus/bumpversion/issues/200). `bump2v plan pach` printed
  `1.0.0 → 1.0.0`. `bump2v pach` ended in a Python traceback from `git commit` with exit 1.
- **B5. A rejected version commit leaves a half-done bump.** [#124](https://github.com/c4urself/bump2version/issues/124)
  r2 c9, [bmv#202](https://github.com/callowayproject/bump-my-version/issues/202) c6,
  [bmv#411](https://github.com/callowayproject/bump-my-version/issues/411) c5 (2026),
  [bmv#199](https://github.com/callowayproject/bump-my-version/issues/199) c5. With a pre-commit
  hook that fails, bump2v showed the hook's message, then a traceback and
  `git commit -F /var/folders/…/tmp… failed`, and exited 1. Neither the code nor the message is
  documented. The files stayed bumped and staged, so the next run is refused as dirty.
- **B6. Run from a subdirectory, the config isn't found.** [#225](https://github.com/c4urself/bump2version/issues/225),
  [#233](https://github.com/c4urself/bump2version/issues/233). From `sub/`, `bump2v patch` failed
  with `bumpversion: error: the following arguments are required: --new-version`. `bump2v plan patch`
  "succeeded" with no files, no commit and no tag.
- **B7. `--new-version` without a part fails.** [#22](https://github.com/c4urself/bump2version/issues/22)
  r5 c8, [#244](https://github.com/c4urself/bump2version/issues/244),
  [#264](https://github.com/c4urself/bump2version/issues/264),
  [#131](https://github.com/c4urself/bump2version/issues/131) c4. `bump2v --new-version 2.0.0`
  printed an argparse usage dump titled `bumpversion` and exited 2. `bump2v release --new-version 2.0.0`
  works.
- **B8. `check` passes when the newest tag is ahead of `current_version`.** Related:
  [bmv#318](https://github.com/callowayproject/bump-my-version/issues/318) r7 (its reverse: a dev
  version ahead of the tag is expected and should not warn). With tag `v9.9.9` and
  `current_version = 1.2.4`, `bump2v check` exited 0. This is the state that interrupted pushes
  leave behind (orphan tags), and the next bump then collides with them.

### Inferences
- B1 fix: for the default search, match the version only where no digit, or no `.` followed by a
  digit, touches it on either side. Key-path edits (T-013) end the problem for JSON, TOML and YAML.
- B2 fix: change only the `current_version` line, as the TOML path does. The rest of the file stays
  byte for byte.
- B3 fix: read multi-line option values without comment stripping, keeping indentation after the
  continuation indent. Also add a built-in Keep a Changelog target so the most common use needs no
  multi-line config. This changes how existing configs parse, so give it its own minor release and
  tests.
- B4–B7 are argument and error handling: check the part against the configured parts before any
  work (exit 2, list the valid parts); on a failed commit restore the files and the index and exit
  with a documented code and a hint; find the config at the repo root; accept a bare
  `--new-version`; name the program `bump2v` in usage text.
- B8 fix: `check` compares `current_version` with the newest tag matching `tag_name` and fails
  only when the tag is ahead.

### Gaps
- Not reproduced: optional and `values` parts ([#114](https://github.com/c4urself/bump2version/issues/114)
  c7, [#248](https://github.com/c4urself/bump2version/issues/248),
  [#230](https://github.com/c4urself/bump2version/issues/230)), and `setup.cfg` holding both
  `[bumpversion]` and `[metadata] version` ([#62](https://github.com/c4urself/bump2version/issues/62) r4 c5).
- `plan --verbose` prints no diff ([#215](https://github.com/c4urself/bump2version/issues/215)): it
  shows files and match counts only.

## 3. Feature requests bump2v doesn't cover yet, mapped to the roadmap

### Takeaway
Most of the open feature demand is already planned in roadmap Phase 2 (T-013): prereleases, one
source of truth, hooks, CalVer, build numbers and monorepos. The trackers show which of these
users ask for first.

### Cited Findings (ranked by engagement)
1. **Prereleases.** [#63](https://github.com/c4urself/bump2version/issues/63) r9 (npm-style
   `premajor`/`preminor`/`prepatch`), [pbv#128](https://github.com/peritus/bumpversion/issues/128)
   r5 c12, [bmv#45](https://github.com/callowayproject/bump-my-version/issues/45) c11 (the optional
   `release` part is confusing), [#114](https://github.com/c4urself/bump2version/issues/114) c7.
   Today a prerelease takes a hand-written `parse`, `serialize` and `values` part.
2. **One source of truth, no duplicated `current_version`.** [bmv#66](https://github.com/callowayproject/bump-my-version/issues/66)
   r6 c7, [bmv#301](https://github.com/callowayproject/bump-my-version/issues/301) r4,
   [bmv#215](https://github.com/callowayproject/bump-my-version/issues/215),
   [#62](https://github.com/c4urself/bump2version/issues/62) r4 c5. Users want the version read
   from `[project] version` or `package.json`, not kept twice.
3. **Run a command during the bump** (changelog tools, lockfiles, docs).
   [#100](https://github.com/c4urself/bump2version/issues/100) r4 c5 (towncrier; PR
   [#101](https://github.com/c4urself/bump2version/pull/101) unmerged),
   [bmv#208](https://github.com/callowayproject/bump-my-version/issues/208) c5. bump-my-version's
   hooks did not fail the bump when they failed
   ([bmv#236](https://github.com/callowayproject/bump-my-version/issues/236) c5).
4. **CalVer.** [#200](https://github.com/c4urself/bump2version/issues/200) c6,
   [pbv#130](https://github.com/peritus/bumpversion/issues/130) r4 c5,
   [#203](https://github.com/c4urself/bump2version/issues/203),
   [bmv#275](https://github.com/callowayproject/bump-my-version/issues/275) c6.
5. **Changelog entries with dates**, including conditional blocks.
   [pbv#144](https://github.com/peritus/bumpversion/issues/144) r3 c6,
   [bmv#189](https://github.com/callowayproject/bump-my-version/issues/189) c9,
   [#205](https://github.com/c4urself/bump2version/issues/205). B3 currently breaks the usual recipe.
6. **Independent versions in one repo.** [bmv#429](https://github.com/callowayproject/bump-my-version/issues/429)
   (open, 2026), [#249](https://github.com/c4urself/bump2version/issues/249) r3.
7. **Build numbers.** [#253](https://github.com/c4urself/bump2version/issues/253) c3 (Android
   `versionCode`, a counter that never resets).
8. **CI and PR build versions.** [#206](https://github.com/c4urself/bump2version/issues/206) (put
   the PR number in the version).
9. **Preview every possible bump.** [bmv#231](https://github.com/callowayproject/bump-my-version/issues/231) c9.
10. **Docs and recipes.** PEP 440 ([#240](https://github.com/c4urself/bump2version/issues/240) r4),
    CalVer ([#203](https://github.com/c4urself/bump2version/issues/203)), `parse` examples
    ([#120](https://github.com/c4urself/bump2version/issues/120)), PEP 440 spellings
    ([#178](https://github.com/c4urself/bump2version/issues/178) c5).

### Inferences
- Items 1, 2 and 5 are the strongest pull. Items 2 and 5 also stop drift and the B1/B3 class of
  bug for good.
- Items 9 and 10 are cheap: a `plan` of all three parts, and recipe pages on the docs site. The
  recipe pages also pull search traffic from people searching "bump2version prerelease" and
  similar.

## 4. DevOps and CI pain points outside these trackers

Gathered 2026-12-29 through the GitHub, Hacker News (Algolia), Stack Exchange and GitLab APIs, plus
page fetches. Quotes come from raw API bodies. Eight of the counts were re-checked through the
GitHub API the same day, and all matched.

### Takeaway
The biggest CI pain is permission to push, not computing a version. Next come drift in lockfiles
and secondary files, independent versions in monorepos, prerelease-to-stable steps and build
numbers that were already used. Several of these are things bump2v already does but doesn't
advertise.

### Cited Findings
- **The bot can't push to a protected branch.**
  - GitHub Discussion [community#13836](https://github.com/orgs/community/discussions/13836),
    "Allow github actions to bypass branch protection rules", has 1,878 upvotes. It has been open
    since 2022-03 and still gets +1s in 2026-10.
  - GitLab [#389060](https://gitlab.com/gitlab-org/gitlab/-/work_items/389060) asked for job-token
    pushes (closed, 199 upvotes). [#494324](https://gitlab.com/gitlab-org/gitlab/-/work_items/494324),
    a job-token allowlist for protected branches, is still open. The Stack Overflow question
    [51716044](https://stackoverflow.com/questions/51716044) (push from GitLab CI) has 132 votes
    and 189k views.
  - Bitbucket's rules change: per
    [Atlassian, 2026-11-04](https://www.atlassian.com/blog/bitbucket/more-control-over-permissions-in-bitbucket-pipelines-new-features-and-upcoming-changes),
    a branch restriction on the workspace user no longer lets pipelines push from 2026-11-30. From
    2027-04-30, steps that push must declare a git write scope in an `auth` block. The scope's exact
    name was not checked.
- **Races and tag triggers.** semantic-release
  [#1849](https://github.com/semantic-release/semantic-release/issues/1849) (+26, closed won't-fix):
  "If at least one PR is merged during that timeframe, the release executed at the end of the build
  will fail." GitHub [creates no push event](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)
  when more than three tags are pushed at once.
- **Lockfiles and secondary files drift.**
  - release-please [#2561](https://github.com/googleapis/release-please/issues/2561), "Support
    `uv.lock` files out-of-the-box", has +82 and is its most-reacted open issue.
  - changesets [#1139](https://github.com/changesets/changesets/issues/1139), version not updated
    in `package-lock.json`, has +25.
  - uv [#13827](https://github.com/astral-sh/uv/issues/13827) (+22): "other files need to be
    bumped (like a `Chart.yaml` file). Currently my team uses tools like bump-my-version or changie."
    uv calls commit and tag "out of scope in the short-term"
    ([#14644](https://github.com/astral-sh/uv/issues/14644)).
  - Helm [#8194](https://github.com/helm/helm/issues/8194) (+94) asks to set `appVersion` without
    editing `Chart.yaml`.
  - A polyglot monorepo write-up ([2026-02-20](https://luke.hsiao.dev/blog/changesets-polyglot-monorepo/))
    hand-rolls the usual pattern: the native bumper, then a regex sync into `Cargo.toml` and
    `pyproject.toml`, then `cargo update --workspace` and `uv lock`.
- **Monorepos.**
  - semantic-release [#193](https://github.com/semantic-release/semantic-release/issues/193) has
    +256 and has been open since 2016. A 2026-07 comment calls the plugins "unproven or abandoned".
  - release-please [#1870](https://github.com/googleapis/release-please/issues/1870): one release
    PR "creates a merge conflict for the others" through the shared manifest.
- **Prereleases and build numbers.**
  - release-please [#510](https://github.com/googleapis/release-please/issues/510), prerelease
    support, has +58 and has been open since 2020.
  - commitizen [#1068](https://github.com/commitizen-tools/commitizen/issues/1068): after
    `--prerelease alpha`, the next plain bump fails. A 2026-01 comment: "What is the expected
    process for bumping the version after a pre-release?"
  - Stack Overflow [68057944](https://stackoverflow.com/questions/68057944), "Version code 1 has
    already been used", has 209 votes and 219k views.
- **Print the next version, or tag without a bump commit.**
  - semantic-release [#753](https://github.com/semantic-release/semantic-release/issues/753) (+118)
    and [#1647](https://github.com/semantic-release/semantic-release/issues/1647) (+87) are both
    open.
  - uv [#8714](https://github.com/astral-sh/uv/issues/8714) (+73): "My CI workflows won't build
    from a dirty checkout".
  - commitizen [#753](https://github.com/commitizen-tools/commitizen/issues/753) (+12) asks to tag
    without a bump commit.
- **Changelogs.**
  - Parallel PRs conflict in `CHANGELOG.md`
    ([devenv, 2026-10-28](https://devenv.sh/blog/2026/10/28/keep-the-changelog-avoid-the-conflicts/)).
  - Wanted: entries from conventional commits (changesets
    [#862](https://github.com/changesets/changesets/issues/862), +73) and leaving out reverted
    commits (release-please [#296](https://github.com/googleapis/release-please/issues/296), +26).
- **Agents.** No first-hand report of an agent making a wrong bump was found. One agent file
  states the rule bump2v's `init --agents` writes: "Never bump `version` in `package.json` by hand"
  ([react-native-view-shot CLAUDE.md](https://github.com/gre/react-native-view-shot/blob/46de04f5c412c4c37fe590667374a9377c5ce9ec/CLAUDE.md)).
- **bump2version and bump-my-version outside their trackers.** These complaints are older (2020–2024).
  - On [discuss.python.org (2024-06)](https://discuss.python.org/t/version-bumping-in-python/55509),
    users dislike passing the current version, hit parse errors, and are tired of forks.
  - tbump's author ([2020](https://dev.to/tanker/automating-version-number-updates-what-could-go-wrong-83e))
    lists bumpversion's hidden defaults, a silent `--dry-run`, and a replace-all that also edits
    the config.

### Inferences
- bump2v already has answers to "print the next version" (`plan --json`, `show`), "tag without a
  bump commit" (`--tag-only`) and races (`--sync`, `--retry`, atomic push). The demand behind
  semantic-release #753 (+118) suggests these should be front and centre in the README and docs.
- New and cheap: a preflight in `plan` that checks before any edit whether the push will be
  rejected (protected branch, missing permission, remote ahead), with a recipe per host (GitHub,
  GitLab, Bitbucket's 2026 changes).
- Lockfile refresh after the bump (`npm install --package-lock-only`, `uv lock`,
  `cargo update -w`) belongs with T-013's hooks and presets.

### Gaps
- Reddit could not be read: direct requests get 403, the search tools refuse the domain, and auto
  mode blocked the archive APIs.
- Azure DevOps, Jenkins and signed-commit rules: only question titles and search summaries were
  found.
- No current evidence was found for promoting one build across environments.

## 5. Suggested order

1. **Patch release: B1, B2, B4, B5, B6, B7.** Small, verified, each with an upstream issue to cite
   ("Fixes #71").
2. **Minor release: B3 with a Keep a Changelog target, B8, a push preflight in `plan`, and recipe
   pages** (prereleases, CalVer, PEP 440, dates, "print the next version", protected branches per
   host).
3. **T-013 in slices:** key-path edits with `current_version` read from the source file, plus
   lockfile refresh; then prereleases with an explicit step to stable; then hooks, CalVer, build
   counters and monorepos.
