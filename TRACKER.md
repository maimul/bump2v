# TRACKER

Working board for Claude Code and Codex sessions in this repo. Read it at session start; update it
when work starts, finishes or blocks. One line per item, linking out for detail. IDs are `T-NNN` and
never reused. Done means verified, not just written: tests pass (`pytest --tb=short -q`), and for a
release, the new version shows on PyPI.

Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md). Research behind it: [docs/research/](docs/research/).

## Board
None. Personal repo with no team board, so `/track-sync` does not apply.

## Now
- T-039 (started 2026-12-31: the first repo's PR is open and its new `check` job passed; it waits for the team to merge it; the pin stays 1.13.0) Team adoption of 1.13: pin every pipeline (Action SHA or `==` for pip), the version step beside the hand-written read (shadow mode, staging then main), a `check` job on PRs, Releasing sections; owners decide the behaviour changes. Details stay in the private plan, not here.
- T-043 (started 2026-12-31) Robustness, the owner's goal: set up once, and a release never ends half-done or stuck. Every failure either recovers safely by itself or stops with nothing half-done and one exact command to fix it; each case reproduced in a throwaway repo first. Committed, not pushed or released (1.14.0 when the owner says yes, after a PR to main runs CI on three OSes): slice 1 (`911b822`, `c386287`) the push names its refs, network retries, refusals by cause, detached CI checkouts, shallow clones, drift; slice 3 (`e0e4204`, `312b871`, `8dbae92`) pull-request mode (`--pr`, `pull_request = True`, the Action's `pull-request` input) for branches nobody may push to. Old-vs-new matrix and both team replays re-run on the final code: unchanged. Owner decisions 2026-12-31: PR mode may force-update its own `bump2v/release-*` (with a lease), and `init` writes `repair = True` in new configs. GitLab merge requests via push options are untested on a live GitLab. Slice 2 (`repair = True`, `--repair`): finishes a version commit whose tag never landed, realigns a config a merge took back below a release on the branch, steps past a next tag taken off the branch; off, identical to 1.13 on 48 old-vs-new rows; `init` writes it in new configs. On the branch `robustness-1.14`, in a PR to main for CI before 1.14.0.

## Next
- T-040 Release gates, decided by the owner 2026-12-31: the next bump2v feature after the team rollout (T-039), with its own plan. bump2v doesn't bundle pytest or linters (`a92e5ec` removed running the caller's tests on purpose; zero dependencies; Python-only). Instead, opt-in commands in the config that run before anything is written and stop the release when one fails (the repo's own preflight script, `npm test`, ...), the same mechanism as T-013's lockfile and changelog hooks, and failing the bump when a hook fails (research 06, finding 3).
- T-013 Roadmap Phase 2: structured JSON/TOML/YAML/XML edits, presets, schemes and build counters, prereleases and environment-suffixed versions (`{version}-dev.{run}`, OCI-safe), tag-only targets, monorepo, hooks.
- T-020 `check --unreleased` (refuse a version that is already published, for promotion to prod) and `check --branches dev,staging,main` (version drift across branches; 1.13's `--compare-to` covers branches that publish the same versions).
- T-021 Decision: no stricter "HEAD is already a version commit" guard in 1.x. It would turn a green pipeline red when someone pushes a locally made version commit; the Action skips instead (bumped=false), and 2.0 can make it the default.
- T-015 Roadmap Phase 4: agent skill, Claude plugin marketplace, MCP server, agent eval.
- T-016 Roadmap Phase 5, rest: `bump2v check` in team CI, the Releasing section in team repos' agent docs, a demo for the team, then Teh C Labs repos.
- T-017 Roadmap Phase 6: 2.0 (explicit push), name decision, README rewrite, launch, event CFPs (FOSSASIA closes ~Dec 2026, Docker KL 30 Dec 2026).
- T-003 The `testing` branch is stale (last commit at 1.1.16). Delete it once the user confirms.

## Blocked
- T-042 PyPI says the trusted publisher accepts any GitHub environment; limit it to `pypi` (pypi.org > bump2v > Settings > Publishing), so only the protected environment can publish. The workflow already uses `pypi`, so releases keep working. Unblocks: the user.
- T-031 Try the GitLab templates on a real GitLab project, then publish them to the CI/CD Catalog (a GitLab project whose pipeline creates releases with the `release` keyword). Unblocks: the user (a GitLab project).
- T-030 List the Action on GitHub Marketplace: edit the newest release, tick "Publish this Action to the GitHub Marketplace", category Continuous integration. Web UI with 2FA only. Unblocks: the user.
- T-027 Team pilot, last repo: its audit gate blocks the first bump; fix PR open 2026-10-27 (lockfile + zod 4, Verify green on Node 20 locally; no PR CI there). Unblocks: the repo owner (merge; bump-once decision); then check the first bump.
- T-028 A team repo's second dev branch couldn't deploy: 15 orphan tags from pre-1.7.1 non-atomic pushes collided with its next version. Tags deleted 2026-10-27 (0 left on the remote). Unblocks: the team's next push to that branch (none since mid-September); then check it builds the next version.
- T-024 Revoke the old PyPI API token on pypi.org (removed from GitHub, still valid until revoked). Unblocks: the user.

## Done
The last three; older items are in [TRACKER-ARCHIVE.md](TRACKER-ARCHIVE.md).
- T-041 2026-12-31 1.13.1 on PyPI: the README demo GIF (VHS, `docs/demo/demo.tape`; 22 s, 219 KB) shows on GitHub and PyPI (the raw URL serves image/gif; the owner saw it on PyPI). Release is Latest, v1 at 1.13.1, image 1.13.1/1.13/1/latest. sync: —
- T-038 2026-12-30 1.13.0 on PyPI (all runs green on the release commit, the publish after one re-run of a job GitHub never gave a runner; image 1.13.0/1.13/1/latest, v1 at 1.13.0, Release is Latest). `bump2v --version`, `show --github-output`, `check --compare-to` (version_behind) and a shallow-clone warning, format_version 1.3; read-only steps maimul/bump2v/version and maimul/bump2v/check, Action input github-release (all run on the three OSes in action.yml); GitOps guide (Argo CD Image Updater v1.5, Kargo v1.12, Flux v1.3, checked against each release); README start, comparison table checked against the tools' docs. Dependabot's first PRs merged (actions v7, python 3.15-alpine). The demo GIF isn't in it (VHS wasn't installed; T-041). sync: —
- T-037 2026-12-29 1.12.1 on PyPI (all nine publish jobs green after three re-runs of a macOS arm64 job GitHub never assigned; image 1.12.1/1.12/1/latest, v1 at 1.12.1, Release is Latest). CI hardening: ruff and actionlint (lint.yml), coverage floor 85% (suite at 87%), package check (twine --strict, no runtime deps, installed wheel bumps a repo), every action pinned to a commit SHA, no stored credentials, job timeouts, Dependabot, SECURITY.md. Repo settings on 2026-12-29 (owner's OK): secret scanning and push protection, Dependabot alerts and security updates, private vulnerability reporting, CodeQL default setup (Python, Actions), rulesets (main: no force-push or deletion; `v*.*.*` tags: no update or deletion), `pypi` environment deploys from `v*.*.*` tags only. Every new job green on its first GitHub run; Dependabot opened its first two PRs (actions v7, python 3.15-alpine). sync: —
