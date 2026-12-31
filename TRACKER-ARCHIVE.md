# TRACKER archive

Finished items moved out of [TRACKER.md](TRACKER.md), verbatim, newest first. Not read at session start.

## Done
- T-035 2026-12-29 1.12.0 on PyPI (all nine publish jobs green, image 1.12.0/1.12/1/latest, v1 at 1.12.0): B3 multi-line search/replace keep `#` lines and indentation; `changelog = keepachangelog` (release heading + compare links, `init` detects it); B8 `check` fails on a newer tag on the branch and warns about orphan tags that would block a bump; `plan` test-pushes the real push; [recipes page](website/recipes.md); --json format 1.2. The publish gate's macOS tests briefly ran on macos-26-intel after two 1.11.4 attempts got no arm64 runner; back on macos-latest (GitHub's standard arm64 label; Intel runners end Aug 2027) at the owner's call. All 15 team pilot configs parse and match the same as before. sync: —
- T-034 2026-12-29 Shipped in 1.12.0. Tag v1.11.4 exists but never reached PyPI (no macOS arm64 runner twice; the re-run was cancelled, since a late 1.11.4 Release would take GitHub's Latest badge), like 1.9.1: B1 version inside a longer one, B2 config keeps comments (one-line edit; the 1.12.0 version commit changed one line), B4 unknown part exits 2, B5 rejected commit puts files and index back, B6 runs from a subfolder, B7 `--new-version` without a part. Each has a test that fails on 1.11.3. sync: —
- T-036 2026-12-29 1.11.3 on PyPI: the description renders again (38 headings, 5 tables, 30 code blocks). PyPI shows .rst as plain text since 2026-12-07 (pypi/warehouse#21101), so README.md is now the PyPI description and README.rst is gone; all publish jobs green, image included. sync: —
- T-033 2026-12-29 Research 06: every bump2version, bumpversion and bump-my-version issue checked against bump2v (about 20 already fixed, 8 bugs reproduced, features ranked) plus DevOps pain points: [docs/research/06-user-pain-points.md](docs/research/06-user-pain-points.md). sync: —
- T-032 2026-12-29 1.11.2 on PyPI: tagline leads with what bump2v does, not "CLI wrapper" (READMEs, PyPI summary, CLAUDE.md, GitHub repo description); all publish jobs green. sync: —
- T-029 2026-10-27 1.11.0 on PyPI: image ghcr.io/maimul/bump2v (amd64+arm64, public, tags 1.11.0/1.11/1/latest), GitLab templates `release` and `check` (11 emulated-runner checks green on Linux CI), docs site live with llms.txt. sync: —
- T-014 2026-10-27 1.10.0 on PyPI: pre-commit hook `bump2v-check` (CI job; run from GitHub, autoupdate picks v1.10.0), GitHub Release per version, `v1` tag at v1.10.0 (moved by the publish workflow). sync: —
- T-023 2026-10-26 Team pilot, round 2: 12 pipelines on the Action (1.9.2); 11 first runs green end to end. Detail: [TRACKER-NOTES.md](TRACKER-NOTES.md#t-023) sync: —
- T-026 2026-10-26 1.9.0 (`auto` reads a merge commit's PR title) and 1.9.2 (outputs on a [skip ci] tip; explicit UTF-8). 1.9.1 never published. Detail: [TRACKER-NOTES.md](TRACKER-NOTES.md#t-026) sync: —
- T-025 2026-10-26 1.8.2 on PyPI: `auto` ignores tags when tag = False (it had counted from tags left over from before tagging was turned off and planned a major bump). Tests, Action (3 OSes) and publish green. sync: —
- T-009 2026-10-26 Team pilot: all 13 pin PRs (`bump2v>=1.6.2,<2`) open and mergeable; the round-2 pilot PR (move one pipeline to the Action) is open too. Merging is the team's call. sync: —
- T-018 2026-10-26 Removed the unused PyPI token secret, `PYPI_USERNAME` variable and `PYPI_API_TOKEN` environment; only the `pypi` environment (Trusted Publishing) remains. sync: —
- T-022 2026-10-26 1.8.0/1.8.1 on PyPI: `--sync`, `--retry`, `--github-output`, `show` fails on a missing value, the GitHub Action; 1.8.1 fixes Windows (git output decoded as UTF-8, init paths with /). Action verified on Linux, macOS and Windows; tests now gate publishing on all three OSes. sync: —
- T-019 2026-10-26 1.7.1 on PyPI: branch and tag pushed atomically, so a rejected push leaves no orphan tag (`4572d22`; test fails on the old code). sync: —
- T-008 2026-10-26 Team pipeline audit (dev/stg/prod): failures came from how pipelines call bump2v (push races, non-atomic tag push, missing config, branch rules), not from bump2v; no pipeline parses its output. Report kept outside this public repo. sync: —
- T-012 2026-10-26 1.7.0 on PyPI (wheel + sdist, requires-python >=3.11): plan/release/show/check/init, `--json`, exit codes, `--no-push`, TOML config, safer file edits, `auto` by tag_name or version commit. Installed fresh on 3.15 and run. sync: —
- T-010 2026-10-26 Published 1.7.0 through Trusted Publishing (run 40291785502); PyPI shows a provenance attestation from `pypi-publish.yml`. sync: —
- T-007 2026-10-26 1.6.2 on PyPI: never pushes on `--dry-run`/no commit (`3cea284`), runs on Python 3.15 (`sre_constants` removed, `6e71693`). sync: —
- T-002 2026-10-26 `test.yml` green on 3.10–3.15 × ubuntu/macos/windows (run 40285273117); CLAUDE.md corrected. sync: —
- T-011 2026-10-26 Scratch notebook removed; local builds no longer ship the `bump2version/` clone (`b95315e`). sync: —
- T-001 2026-10-26 Version files synced to 1.6.1 (a251bc9); the core dry-run now previews 1.6.2. sync: —
- T-006 2026-10-26 Research notes in docs/research/, roadmap in docs/ROADMAP.md. sync: —
- T-004 2026-10-26 GitHub repo description, PyPI homepage link and topics set. sync: —
- T-005 2026-06-21 1.6.1 published on PyPI (confirmed via the PyPI API on 2026-10-26). sync: —
