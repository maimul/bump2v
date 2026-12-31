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
- T-045 GitHub lists Claude among the contributors. The one commit that credits it, `8d31d5e` (2026-06-01), is off `main` (main has the same commit without the line, `a92e5ec`, same files and parent) but tag v1.6.1 still points at it, so GitHub keeps it. Fix: point v1.6.1 at `a92e5ec` (no GitHub Release uses the tag; PyPI 1.6.1 has the same files). It needs a forced tag update, which the "version tags are immutable" ruleset blocks, so it's the owner's: pause the ruleset, move the tag, turn the ruleset back on. GitHub's contributor list may take a while to drop it. New commits that credit Claude now fail CI (lint.yml). Unblocks: the user.
- T-042 PyPI says the trusted publisher accepts any GitHub environment; limit it to `pypi` (pypi.org > bump2v > Settings > Publishing), so only the protected environment can publish. The workflow already uses `pypi`, so releases keep working. Unblocks: the user.
- T-031 Try the GitLab templates on a real GitLab project, then publish them to the CI/CD Catalog (a GitLab project whose pipeline creates releases with the `release` keyword). Unblocks: the user (a GitLab project).
- T-030 List the Action on GitHub Marketplace: edit the newest release, tick "Publish this Action to the GitHub Marketplace", category Continuous integration. Web UI with 2FA only. Unblocks: the user.
- T-027 Team pilot, last repo: its audit gate blocks the first bump; fix PR open 2026-10-27 (lockfile + zod 4, Verify green on Node 20 locally; no PR CI there). Unblocks: the repo owner (merge; bump-once decision); then check the first bump.
- T-028 A team repo's second dev branch couldn't deploy: 15 orphan tags from pre-1.7.1 non-atomic pushes collided with its next version. Tags deleted 2026-10-27 (0 left on the remote). Unblocks: the team's next push to that branch (none since mid-September); then check it builds the next version.
- T-024 Revoke the old PyPI API token on pypi.org (removed from GitHub, still valid until revoked). Unblocks: the user.

## Done
The last three; older items are in [TRACKER-ARCHIVE.md](TRACKER-ARCHIVE.md).
- T-044 2026-12-31 1.14.0 on PyPI: holistic `init`. It reads every folder git tracks and gives the product one version across its parts (a React frontend, a FastAPI backend, a Rust tool), with a main source (the root's version file, else the app people see; `--main`), the parts at other versions listed with what `--align` would change, `--align` (checked before any write; never raises an existing config's current_version; refused beside changesets, Lerna, release-please, semantic-release, Commitizen), vendored, test, example, template and docs folders, workspace non-members and separately versioned package groups left out with the reason, a report for an existing config, lockfiles named. JSON format 1.6. PR 4 green on three OSes (one macOS job re-run: no runner was assigned); 55 local repos: every config the old init wrote byte-identical. sync: —
- T-043 2026-12-31 1.14.0 on PyPI (nine publish jobs green; image 1.14.0/1.14/1/latest at one digest; v1 at 1.14.0; Release is Latest): robustness, the owner's goal. Pushes name their refs and land atomically, network retries, refusals by cause with one exact fix, detached CI checkouts, shallow clones; pull-request mode (`--pr`, `pull_request = True`, Action input `pull-request`) on GitHub (REST) and GitLab (push options; not tried on a live GitLab, T-031); `repair = True` (written by init in new configs). PR 3 green on three OSes. Pull-request mode checked on a real private GitHub repo (maimul/bump2v-pr-mode-test, the owner deletes it): the 403 hint when Actions can't open PRs, a re-run, a fix landing while the PR is open, a squash merge tagged v1.1.0, the next proposal, a re-run with nothing new. sync: —
- T-041 2026-12-31 1.13.1 on PyPI: the README demo GIF (VHS, `docs/demo/demo.tape`; 22 s, 219 KB) shows on GitHub and PyPI (the raw URL serves image/gif; the owner saw it on PyPI). Release is Latest, v1 at 1.13.1, image 1.13.1/1.13/1/latest. sync: —
