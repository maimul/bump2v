# TRACKER

Working board for Claude Code and Codex sessions in this repo. Read it at session start; update it
when work starts, finishes or blocks. One line per item, linking out for detail. IDs are `T-NNN` and
never reused. Done means verified, not just written: tests pass (`pytest --tb=short -q`), and for a
release, the new version shows on PyPI.

Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md). Research behind it: [docs/research/](docs/research/).

## Board
None. Personal repo with no team board, so `/track-sync` does not apply.

## Now
- T-036 PyPI shows the description as raw text since 1.11.2: PyPI stopped rendering .rst on 2026-12-07 (pypi/warehouse#21101). README.md is now the PyPI description and README.rst is gone; done when 1.11.3 renders on PyPI.

## Next
- T-034 Patch: fix the upstream bugs verified in research 06: B1 version inside a longer one (#71), B2 INI config rewrite loses comments (#185), B4 unknown part (#195), B5 rejected commit leaves a half bump (#124), B6 subdirectory (#225), B7 bare `--new-version` (#22).
- T-035 Minor: B3 `#` lines in multi-line replace (#235) with a Keep a Changelog target, B8 `check` fails when the newest tag is ahead, a push preflight in `plan` (protected branch, remote ahead), recipe pages (prereleases, CalVer, PEP 440, dates, print the next version, protected branches per host).
- T-013 Roadmap Phase 2: structured JSON/TOML/YAML/XML edits, presets, schemes and build counters, prereleases and environment-suffixed versions (`{version}-dev.{run}`, OCI-safe), tag-only targets, monorepo, hooks.
- T-020 `check --unreleased` (refuse a version that is already published, for promotion to prod) and `check --branches dev,staging,main` (version drift across branches).
- T-021 Decision: no stricter "HEAD is already a version commit" guard in 1.x. It would turn a green pipeline red when someone pushes a locally made version commit; the Action skips instead (bumped=false), and 2.0 can make it the default.
- T-015 Roadmap Phase 4: agent skill, Claude plugin marketplace, MCP server, agent eval.
- T-016 Roadmap Phase 5, rest: `bump2v check` in team CI, the Releasing section in team repos' agent docs, a demo for the team, then Teh C Labs repos.
- T-017 Roadmap Phase 6: 2.0 (explicit push), name decision, README rewrite, launch, event CFPs (FOSSASIA closes ~Dec 2026, Docker KL 30 Dec 2026).
- T-003 The `testing` branch is stale (last commit at 1.1.16). Delete it once the user confirms.

## Blocked
- T-031 Try the GitLab templates on a real GitLab project, then publish them to the CI/CD Catalog (a GitLab project whose pipeline creates releases with the `release` keyword). Unblocks: the user (a GitLab project).
- T-030 List the Action on GitHub Marketplace: edit the newest release, tick "Publish this Action to the GitHub Marketplace", category Continuous integration. Web UI with 2FA only. Unblocks: the user.
- T-027 Team pilot, last repo: its audit gate blocks the first bump; fix PR open 2026-10-27 (lockfile + zod 4, Verify green on Node 20 locally; no PR CI there). Unblocks: the repo owner (merge; bump-once decision); then check the first bump.
- T-028 A team repo's second dev branch couldn't deploy: 15 orphan tags from pre-1.7.1 non-atomic pushes collided with its next version. Tags deleted 2026-10-27 (0 left on the remote). Unblocks: the team's next push to that branch (none since mid-September); then check it builds the next version.
- T-024 Revoke the old PyPI API token on pypi.org (removed from GitHub, still valid until revoked). Unblocks: the user.

## Done
The last three; older items are in [TRACKER-ARCHIVE.md](TRACKER-ARCHIVE.md).
- T-033 2026-12-29 Research 06: every bump2version, bumpversion and bump-my-version issue checked against bump2v (about 20 already fixed, 8 bugs reproduced, features ranked) plus DevOps pain points: [docs/research/06-user-pain-points.md](docs/research/06-user-pain-points.md). sync: —
- T-032 2026-12-29 1.11.2 on PyPI: tagline leads with what bump2v does, not "CLI wrapper" (READMEs, PyPI summary, CLAUDE.md, GitHub repo description); all publish jobs green. sync: —
- T-029 2026-10-27 1.11.0 on PyPI: image ghcr.io/maimul/bump2v (amd64+arm64, public, tags 1.11.0/1.11/1/latest), GitLab templates `release` and `check` (11 emulated-runner checks green on Linux CI), docs site live with llms.txt. sync: —
