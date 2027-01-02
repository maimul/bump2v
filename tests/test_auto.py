import pytest
from bump2v.__main__ import _classify_commits


class TestClassifyCommits:
    # --- level detection ---

    def test_feat_gives_minor(self):
        level, _, _ = _classify_commits(["feat: add new API"])
        assert level == "minor"

    def test_fix_gives_patch(self):
        level, _, _ = _classify_commits(["fix: correct null dereference"])
        assert level == "patch"

    def test_perf_gives_patch(self):
        level, _, _ = _classify_commits(["perf: optimise query"])
        assert level == "patch"

    def test_chore_gives_patch(self):
        level, _, _ = _classify_commits(["chore: update deps"])
        assert level == "patch"

    def test_breaking_bang_gives_major(self):
        level, _, _ = _classify_commits(["feat!: redesign auth API"])
        assert level == "major"

    def test_fix_breaking_bang_gives_major(self):
        level, _, _ = _classify_commits(["fix!: remove deprecated endpoint"])
        assert level == "major"

    def test_breaking_footer_gives_major(self):
        msg = "feat: redesign login\n\nBREAKING CHANGE: removes /v1/login endpoint"
        level, _, _ = _classify_commits([msg])
        assert level == "major"

    def test_breaking_hyphen_footer_gives_major(self):
        msg = "fix: overhaul config\n\nBREAKING-CHANGE: config file format changed"
        level, _, _ = _classify_commits([msg])
        assert level == "major"

    # --- precedence (highest wins) ---

    def test_major_beats_minor(self):
        level, _, _ = _classify_commits(["feat: new endpoint", "feat!: drop old API"])
        assert level == "major"

    def test_major_beats_patch(self):
        level, _, _ = _classify_commits(["fix: null pointer", "feat!: redesign"])
        assert level == "major"

    def test_minor_beats_patch(self):
        level, _, _ = _classify_commits(["feat: new endpoint", "fix: null pointer"])
        assert level == "minor"

    def test_order_does_not_matter_major(self):
        # major first
        a, _, _ = _classify_commits(["feat!: break", "feat: add", "fix: bug"])
        # major last
        b, _, _ = _classify_commits(["feat: add", "fix: bug", "feat!: break"])
        assert a == b == "major"

    # --- scoped commits ---

    def test_scoped_feat(self):
        level, _, _ = _classify_commits(["feat(auth): add OAuth support"])
        assert level == "minor"

    def test_scoped_breaking_bang(self):
        level, _, _ = _classify_commits(["fix(api)!: remove deprecated endpoint"])
        assert level == "major"

    def test_scoped_fix(self):
        level, _, _ = _classify_commits(["fix(db): handle connection timeout"])
        assert level == "patch"

    # --- non-conventional commits ---

    def test_non_conventional_defaults_to_patch(self):
        level, _, found = _classify_commits(["Updated readme", "WIP stuff"])
        assert level == "patch"
        assert not found

    def test_non_conventional_rows_have_none_level(self):
        _, rows, _ = _classify_commits(["Updated readme"])
        assert rows[0][1] is None

    def test_mixed_conventional_and_non_conventional(self):
        level, rows, found = _classify_commits(["feat: new thing", "WIP some stuff"])
        assert level == "minor"
        assert found
        non_cc = [r for r in rows if r[0] == "WIP some stuff"]
        assert non_cc[0][1] is None

    # --- empty / edge cases ---

    def test_empty_list_gives_patch(self):
        level, rows, found = _classify_commits([])
        assert level == "patch"
        assert rows == []
        assert not found

    def test_blank_strings_are_ignored(self):
        level, rows, _ = _classify_commits(["", "   ", "\n"])
        assert level == "patch"
        assert rows == []

    def test_single_patch_commit(self):
        level, rows, found = _classify_commits(["fix: one small thing"])
        assert level == "patch"
        assert len(rows) == 1
        assert rows[0] == ("fix: one small thing", "patch")
        assert found

    # --- merge commits: the PR title in the body decides ---

    def test_merge_commit_uses_the_pr_title(self):
        msg = "Merge pull request #12 from org/add-exports\n\nfeat: add CSV exports"
        level, rows, found = _classify_commits([msg])
        assert level == "minor" and rows == [("feat: add CSV exports", "minor")] and found

    def test_merge_commit_with_breaking_pr_title(self):
        msg = "Merge pull request #13 from org/v2-api\n\nfeat(api)!: drop v1 endpoints"
        level, _, _ = _classify_commits([msg])
        assert level == "major"

    def test_merge_branch_without_body_stays_unclassified(self):
        level, rows, found = _classify_commits(["Merge branch 'staging' into development"])
        assert level == "patch" and rows == [("Merge branch 'staging' into development", None)]
        assert not found

    def test_prose_in_a_pr_title_is_not_a_level(self):
        msg = "Merge pull request #24 from org/lockfile\n\nUpdate the lockfile so the major CI runs"
        level, _, found = _classify_commits([msg])
        assert level == "patch" and not found

    # --- rows content ---

    def test_rows_first_line_only(self):
        msg = "feat: add thing\n\nLonger description that should not appear in rows."
        _, rows, _ = _classify_commits([msg])
        assert rows[0][0] == "feat: add thing"

    def test_breaking_footer_row_shows_first_line(self):
        msg = "feat: redesign\n\nBREAKING CHANGE: changes everything"
        _, rows, _ = _classify_commits([msg])
        assert rows[0][0] == "feat: redesign"
        assert rows[0][1] == "major"

    # --- found_conventional flag ---

    def test_found_conventional_true_when_cc_present(self):
        _, _, found = _classify_commits(["fix: something"])
        assert found

    def test_found_conventional_false_when_no_cc(self):
        _, _, found = _classify_commits(["random commit message"])
        assert not found


# --- push behaviour: only push what this run created ---

import subprocess
import sys

from bump2v import __main__ as bump2v_main
from bump2v.output import Output


def _git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo at 1.0.0 with a pushed first commit and one unpushed local commit."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "init", "-q", "-b", "main", str(work))
    _git(work, "config", "user.name", "Test")
    _git(work, "config", "user.email", "test@example.com")
    (work / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    (work / ".bumpversion.cfg").write_text(
        "[bumpversion]\ncurrent_version = 1.0.0\ncommit = True\ntag = True\n\n"
        "[bumpversion:file:VERSION]\n",
        encoding="utf-8",
    )
    _git(work, "add", ".")
    _git(work, "commit", "-q", "-m", "initial")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "push", "-q", "-u", "origin", "main")
    (work / "notes.txt").write_text("local work\n", encoding="utf-8")
    _git(work, "add", "notes.txt")
    _git(work, "commit", "-q", "-m", "local, not pushed")
    monkeypatch.chdir(work)
    return work, remote


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["bump2v", *args])
    bump2v_main.main()


class TestPush:
    def test_dry_run_pushes_nothing(self, repo, monkeypatch):
        work, remote = repo
        remote_head = _git(remote, "rev-parse", "main")
        _run(monkeypatch, "patch", "--dry-run")
        assert _git(remote, "rev-parse", "main") == remote_head
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"

    def test_no_commit_pushes_nothing(self, repo, monkeypatch):
        work, remote = repo
        remote_head = _git(remote, "rev-parse", "main")
        _run(monkeypatch, "patch", "--no-commit", "--no-tag")
        assert _git(remote, "rev-parse", "main") == remote_head
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.1\n"

    def test_bump_pushes_commit_and_tag(self, repo, monkeypatch):
        work, remote = repo
        _run(monkeypatch, "patch")
        assert _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")
        assert _git(remote, "tag", "--list") == "v1.0.1"


# --- subcommands, --json and exit codes ---

import json
import re


def _cli(monkeypatch, capsys, *args):
    """Run bump2v with args; return (exit code, stdout, stderr)."""
    monkeypatch.setattr(sys, "argv", ["bump2v", *args])
    code = 0
    try:
        bump2v_main.main()
    except SystemExit as e:
        code = e.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _json(monkeypatch, capsys, *args):
    code, out, _ = _cli(monkeypatch, capsys, *args, "--json")
    return code, json.loads(out)


class TestPlan:
    def test_plan_json_describes_the_bump_and_writes_nothing(self, repo, monkeypatch, capsys):
        work, _ = repo
        code, result = _json(monkeypatch, capsys, "plan", "minor")
        assert code == 0
        assert result["ok"] and result["command"] == "plan" and result["format_version"] == "1.7"
        assert (result["current_version"], result["new_version"]) == ("1.0.0", "1.1.0")
        assert result["files"] == [{"path": "VERSION", "changed": True, "matches": 1}]
        assert result["tag"]["name"] == "v1.1.0"
        assert _git(work, "status", "--porcelain") == ""
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"

    def test_plan_on_dirty_tree_fails_like_release_would(self, repo, monkeypatch, capsys):
        work, _ = repo
        (work / "VERSION").write_text("1.0.0\nedited\n", encoding="utf-8")
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 3
        assert not result["ok"] and result["error"]["code"] == "dirty_tree"

    def test_plan_auto_reports_the_commits(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0", "HEAD~1")
        (work / "feature.txt").write_text("x\n", encoding="utf-8")
        _git(work, "add", "feature.txt")
        _git(work, "commit", "-q", "-m", "feat: add a feature")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0
        assert result["auto"]["level"] == "minor" and result["auto"]["since"] == "v1.0.0"
        assert result["new_version"] == "1.1.0"

    def test_auto_with_nothing_since_the_tag_exits_7(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 7 and result["error"]["code"] == "nothing_to_release"


class TestRelease:
    def test_release_no_push_commits_and_tags_locally(self, repo, monkeypatch, capsys):
        work, remote = repo
        remote_head = _git(remote, "rev-parse", "main")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--no-push")
        assert code == 0 and result["command"] == "release"
        assert result["commit"]["sha"] == _git(work, "rev-parse", "HEAD")
        assert result["tag"] == {"enabled": True, "name": "v1.0.1", "created": True}
        assert result["push"] == {"enabled": False, "pushed": False}
        assert _git(remote, "rev-parse", "main") == remote_head

    def test_push_false_in_config_and_push_flag_override(self, repo, monkeypatch, capsys):
        work, remote = repo
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", "tag = True\npush = False\n"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: no push")
        remote_head = _git(remote, "rev-parse", "main")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 0 and not result["push"]["pushed"]
        assert _git(remote, "rev-parse", "main") == remote_head
        code, result = _json(monkeypatch, capsys, "patch", "--push")
        assert code == 0 and result["push"]["pushed"]
        assert _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")

    def test_existing_tag_fails_before_anything_is_written(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.1")
        head = _git(work, "rev-parse", "HEAD")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 5 and result["error"]["code"] == "tag_exists"
        assert _git(work, "rev-parse", "HEAD") == head
        assert _git(work, "status", "--porcelain") == ""

    def test_detached_head_stops_before_anything_is_written(self, repo, monkeypatch, capsys):
        work, remote = repo
        _git(work, "checkout", "-q", "--detach")
        remote_head = _git(remote, "rev-parse", "main")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 6 and result["error"]["code"] == "detached_head"
        assert "Nothing was changed" in result["error"]["message"]
        assert _git(work, "log", "-1", "--format=%s") == "local, not pushed"
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        assert _git(work, "tag", "--list") == ""
        assert _git(remote, "rev-parse", "main") == remote_head

    def test_release_alone_still_bumps_a_part_named_release(self, repo, monkeypatch, capsys):
        work, _ = repo
        (work / "VERSION").write_text("1.0.0-dev\n", encoding="utf-8")
        (work / ".bumpversion.cfg").write_text(
            "[bumpversion]\ncurrent_version = 1.0.0-dev\n"
            "parse = (?P<major>\\d+)\\.(?P<minor>\\d+)\\.(?P<patch>\\d+)(-(?P<release>\\w+))?\n"
            "serialize =\n\t{major}.{minor}.{patch}-{release}\n\t{major}.{minor}.{patch}\n\n"
            "[bumpversion:part:release]\noptional_value = final\nvalues =\n\tdev\n\tfinal\n\n"
            "[bumpversion:file:VERSION]\n",
            encoding="utf-8",
        )
        _git(work, "commit", "-q", "-am", "chore: release part")
        code, result = _json(monkeypatch, capsys, "release", "--no-push", "--no-tag")
        assert code == 0 and result["command"] == "bump"
        assert result["new_version"] == "1.0.0"


class TestShowAndCheck:
    def test_show_prints_a_single_field(self, repo, monkeypatch, capsys):
        code, out, _ = _cli(monkeypatch, capsys, "show", "current_version")
        assert code == 0 and out == "1.0.0\n"
        code, out, _ = _cli(monkeypatch, capsys, "show", "next.minor")
        assert out == "1.1.0\n"

    def test_show_unknown_field_is_a_usage_error(self, repo, monkeypatch, capsys):
        code, _, err = _cli(monkeypatch, capsys, "show", "nope")
        assert code == 2 and "Unknown field" in err

    def test_check_passes_when_files_match(self, repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "check")
        assert code == 0 and result["files"][0]["found"]

    def test_check_reports_drift_with_exit_4(self, repo, monkeypatch, capsys):
        work, _ = repo
        (work / "VERSION").write_text("1.0.9\n", encoding="utf-8")
        code, result = _json(monkeypatch, capsys, "check")
        assert code == 4 and result["error"]["code"] == "version_drift"
        assert result["files"] == [{"path": "VERSION", "found": False, "matches": 0, "has": "1.0.9",
                                    "ignored": False}]


class TestUsage:
    def test_no_arguments_prints_usage_and_exits_2(self, monkeypatch, capsys):
        code, _, err = _cli(monkeypatch, capsys)
        assert code == 2 and "usage: bump2v" in err

    def test_help_exits_0(self, monkeypatch, capsys):
        code, out, _ = _cli(monkeypatch, capsys, "--help")
        assert code == 0 and "exit codes" in out


# --- auto: which commits count as new ---

def _commit(work, name, message):
    (work / name).write_text(message + "\n", encoding="utf-8")
    _git(work, "add", name)
    _git(work, "commit", "-q", "-m", message)


class TestAutoBoundary:
    def test_only_tags_that_tag_name_makes_count(self, repo, monkeypatch, capsys):
        work, _ = repo
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", "tag = True\ntag_name = baseline-v{new_version}\n"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: baseline tags")
        _git(work, "tag", "baseline-v1.0.0")
        _commit(work, "a.txt", "feat: a feature")
        _git(work, "tag", "deploy-2026-10-26")  # someone else's tag, newer
        _commit(work, "b.txt", "fix: a fix")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0
        assert result["auto"]["since"] == "baseline-v1.0.0" and result["auto"]["level"] == "minor"

    def test_without_tags_the_last_version_commit_is_the_boundary(self, repo, monkeypatch, capsys):
        work, _ = repo
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", "tag = False\n"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "Bump version: 0.9.0 → 1.0.0")
        boundary = _git(work, "rev-parse", "HEAD")
        _commit(work, "a.txt", "feat: a feature")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0
        assert result["auto"]["since"] == boundary and result["auto"]["level"] == "minor"
        assert [c["subject"] for c in result["auto"]["commits"]] == ["feat: a feature"]

    def test_with_tagging_off_old_matching_tags_are_ignored(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v0.1.0", "HEAD~1")   # from before tagging was turned off
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", "tag = False\n"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: stop tagging releases")
        _commit(work, "old.txt", "feat!: an old breaking change, long released")
        _git(work, "commit", "-q", "--allow-empty", "-m", "Bump version: 0.9.0 → 1.0.0")
        boundary = _git(work, "rev-parse", "HEAD")
        _commit(work, "new.txt", "fix: the only new change")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0
        assert result["auto"]["since"] == boundary
        assert result["auto"]["level"] == "patch" and result["new_version"] == "1.0.1"

    def test_shallow_clone_fetches_the_history_it_needs(self, repo, tmp_path, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0", "HEAD~1")
        _commit(work, "a.txt", "feat: a feature")
        clone = tmp_path / "shallow"
        _git(tmp_path, "clone", "-q", "--depth", "1", "--no-tags", work.as_uri(), str(clone))
        monkeypatch.chdir(clone)
        code, out, err = _cli(monkeypatch, capsys, "plan", "auto", "--json")
        result = json.loads(out)
        assert code == 0 and result["auto"]["since"] == "v1.0.0" and result["new_version"] == "1.1.0"
        assert "fetched the full history" in err
        assert _git(clone, "rev-parse", "--is-shallow-repository") == "false"

    def test_shallow_clone_that_cannot_fetch_fails(self, repo, tmp_path, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0", "HEAD~1")
        _commit(work, "a.txt", "feat: a feature")
        clone = tmp_path / "shallow"
        _git(tmp_path, "clone", "-q", "--depth", "1", "--no-tags", work.as_uri(), str(clone))
        _git(clone, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
        monkeypatch.chdir(clone)
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 1 and result["error"]["code"] == "shallow_clone"
        assert "fetch-depth: 0" in result["error"]["hint"]


class TestCiIdentity:
    def test_commits_as_the_actions_bot_when_git_has_no_identity(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "config", "--unset", "user.name")
        _git(work, "config", "--unset", "user.email")
        for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            # setenv then delenv: monkeypatch records the key as absent, so whatever
            # bump2v sets with os.environ.setdefault is removed after the test.
            monkeypatch.setenv(key, "x")
            monkeypatch.delenv(key)
        monkeypatch.setenv("CI", "true")
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        code, result = _json(monkeypatch, capsys, "patch", "--no-push")
        assert code == 0
        assert _git(work, "log", "-1", "--format=%an <%ae>") == \
            "github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>"


class TestAtomicPush:
    def test_rejected_push_leaves_no_tag_on_the_remote(self, repo, tmp_path, monkeypatch, capsys):
        work, remote = repo
        other = tmp_path / "other"
        _git(tmp_path, "clone", "-q", str(remote), str(other))
        _git(other, "config", "user.name", "Other")
        _git(other, "config", "user.email", "other@example.com")
        _commit(other, "other.txt", "fix: pushed first by another run")
        _git(other, "push", "-q")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 6 and result["error"]["code"] == "push_rejected" and result["error"]["retryable"]
        assert _git(remote, "tag", "--list") == ""
        assert _git(work, "tag", "--list") == "v1.0.1"  # still there locally to push later

    def test_falls_back_when_the_remote_cannot_push_atomically(self, monkeypatch):
        calls = []

        class Result:
            def __init__(self, returncode, stderr=""):
                self.returncode, self.stdout, self.stderr = returncode, "", stderr

        def run(cmd, **kwargs):
            calls.append(cmd)
            if "--atomic" in cmd:
                return Result(128, "fatal: the receiving end does not support --atomic push\n")
            return Result(0)

        monkeypatch.setattr(bump2v_main.subprocess, "run", run)
        target = bump2v_main._Target("origin", "main")
        assert bump2v_main._push_branch_and_tags(Output(), target, ["v1.0.1"]) == ("ok", None, None)
        assert calls == [
            ["git", "push", "--atomic", "origin", "HEAD:refs/heads/main", "refs/tags/v1.0.1"],
            ["git", "push", "origin", "HEAD:refs/heads/main"],
            ["git", "push", "origin", "refs/tags/v1.0.1"],
        ]


# --- CI: --sync, --retry, --github-output ---

def _push_from_other_clone(tmp_path, remote, message, name="other"):
    other = tmp_path / name
    if not other.exists():
        _git(tmp_path, "clone", "-q", str(remote), str(other))
        _git(other, "config", "user.name", "Other")
        _git(other, "config", "user.email", "other@example.com")
    else:
        _git(other, "pull", "-q")
    count = len(list(other.glob("other-*.txt")))
    _commit(other, f"other-{count}.txt", message)
    _git(other, "push", "-q")
    return other


@pytest.fixture
def ci_repo(repo, monkeypatch):
    """The repo fixture as CI sees it: nothing unpushed, checked out at the pushed commit."""
    work, remote = repo
    _git(work, "push", "-q")
    return work, remote


class TestSync:
    def test_sync_bumps_from_the_remote_tip(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        _push_from_other_clone(tmp_path, remote, "fix: landed while this run was queued")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 0 and result["push"]["pushed"]
        assert _git(remote, "log", "-1", "--format=%s", "main").startswith("Bump version: 1.0.0")
        assert "fix: landed while this run was queued" in _git(remote, "log", "--format=%s", "main")

    def test_sync_stops_when_the_tip_is_already_a_version_commit(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        code, _ = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 0
        _git(work, "reset", "-q", "--hard", "HEAD~1")   # a stale checkout of the same branch
        _git(work, "tag", "-d", "v1.0.1")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 7 and result["error"]["code"] == "already_released"
        assert _git(remote, "tag", "--list") == "v1.0.1"

    def test_sync_works_before_the_upstream_was_fetched(self, ci_repo, tmp_path, monkeypatch, capsys):
        # A CI checkout can have branch.main.remote/merge set but no refs/remotes/origin/main yet.
        work, remote = ci_repo
        _push_from_other_clone(tmp_path, remote, "fix: landed while this run was queued")
        _git(work, "update-ref", "-d", "refs/remotes/origin/main")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 0 and result["push"]["pushed"]
        assert "fix: landed while this run was queued" in _git(remote, "log", "--format=%s", "main")

    def test_sync_refuses_a_diverged_branch(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        _push_from_other_clone(tmp_path, remote, "fix: remote work")
        _commit(work, "local.txt", "fix: local work")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 1 and result["error"]["code"] == "diverged"
        assert _git(work, "log", "-1", "--format=%s") == "fix: local work"


class TestRetry:
    def test_lost_race_is_retried_from_the_new_tip(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        real_push = bump2v_main._push_branch_and_tags
        calls = []

        def push_after_someone_else(*args):
            calls.append(1)
            if len(calls) == 1:   # another run lands between our bump and our push
                _push_from_other_clone(tmp_path, remote, "fix: the other run")
            return real_push(*args)

        monkeypatch.setattr(bump2v_main, "_push_branch_and_tags", push_after_someone_else)
        monkeypatch.setattr(bump2v_main.time, "sleep", lambda seconds: None)
        code, result = _json(monkeypatch, capsys, "release", "patch", "--retry", "2")
        assert code == 0 and result["attempts"] == 2 and result["push"]["pushed"]
        log = _git(remote, "log", "--format=%s", "main").splitlines()
        assert log[0].startswith("Bump version: 1.0.0") and log[1] == "fix: the other run"
        assert _git(remote, "tag", "--list") == "v1.0.1"

    def test_retry_gives_up_after_n_attempts(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        real_push = bump2v_main._push_branch_and_tags

        def always_beaten(*args):
            _push_from_other_clone(tmp_path, remote, "fix: yet another run")
            return real_push(*args)

        monkeypatch.setattr(bump2v_main, "_push_branch_and_tags", always_beaten)
        monkeypatch.setattr(bump2v_main.time, "sleep", lambda seconds: None)
        code, result = _json(monkeypatch, capsys, "release", "patch", "--retry=1")
        assert code == 6 and result["error"]["code"] == "push_rejected"
        assert _git(remote, "tag", "--list") == ""

    def test_retry_needs_a_number(self, ci_repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "release", "patch", "--retry", "lots")
        assert code == 2 and result["error"]["code"] == "usage"


class TestGithubOutput:
    def test_outputs_after_a_release(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, _ = ci_repo
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, _ = _json(monkeypatch, capsys, "release", "patch", "--github-output")
        assert code == 0
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs == {"version": "1.0.1", "previous_version": "1.0.0", "tag": "v1.0.1",
                           "sha": _git(work, "rev-parse", "HEAD"), "bumped": "true", "pushed": "true"}

    def test_outputs_when_there_is_nothing_to_release(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, _ = ci_repo
        _json(monkeypatch, capsys, "release", "patch")
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, _ = _json(monkeypatch, capsys, "release", "patch", "--sync", "--github-output")
        assert code == 7
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs["version"] == "1.0.1" and outputs["bumped"] == "false"


class TestSkipCiGuardOutputs:
    def test_outputs_are_written_when_head_is_a_skip_ci_version_commit(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, _ = ci_repo
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", "tag = True\nmessage = Version Updated: {current_version} → {new_version} [skip ci]\n"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: skip ci in version commits")
        _json(monkeypatch, capsys, "release", "patch")
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "release", "patch", "--github-output")
        assert code == 7 and result["error"]["code"] == "nothing_to_release"
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs["version"] == "1.0.1" and outputs["bumped"] == "false"


def test_show_fails_loudly_without_a_version(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
    code, _, err = _cli(monkeypatch, capsys, "show", "current_version")
    assert code == 4 and "current_version is not set" in err


# --- upstream bugs verified in docs/research/06 (B4-B7) through the CLI ---

class TestUpstreamBugs:
    def test_unknown_part_exits_2_and_changes_nothing(self, repo, monkeypatch, capsys):
        work, _ = repo
        head = _git(work, "rev-parse", "HEAD")
        for command in (("plan", "pach"), ("pach",)):
            code, result = _json(monkeypatch, capsys, *command)
            assert code == 2 and result["error"]["code"] == "unknown_part"
            assert "major, minor, patch" in result["error"]["hint"]
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        assert _git(work, "rev-parse", "HEAD") == head

    def test_rejected_commit_puts_everything_back(self, repo, monkeypatch, capsys):
        work, remote = repo
        hook = work / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho 'hook says no' >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        head = _git(work, "rev-parse", "HEAD")
        code, out, err = _cli(monkeypatch, capsys, "patch", "--json")
        result = json.loads(out)
        assert code == 1 and result["error"]["code"] == "commit_failed"
        assert "commit_args = --no-verify" in result["error"]["hint"]
        assert "Traceback" not in err
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        assert "current_version = 1.0.0" in (work / ".bumpversion.cfg").read_text(encoding="utf-8")
        assert _git(work, "status", "--porcelain", "--untracked-files=no") == ""
        assert _git(work, "rev-parse", "HEAD") == head and _git(work, "tag", "--list") == ""
        hook.unlink()
        code, result = _json(monkeypatch, capsys, "patch")  # not refused as dirty
        assert code == 0 and result["new_version"] == "1.0.1"

    def test_runs_from_a_subfolder(self, repo, monkeypatch, capsys):
        work, remote = repo
        (work / "src" / "deep").mkdir(parents=True)
        monkeypatch.chdir(work / "src" / "deep")
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and result["files"] == [{"path": "VERSION", "changed": True, "matches": 1}]
        monkeypatch.chdir(work / "src" / "deep")  # main() moved to the root; start again below it
        code, out, err = _cli(monkeypatch, capsys, "patch")
        assert code == 0 and "Using" in err
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.1\n"
        assert _git(remote, "tag", "--list") == "v1.0.1"

    def test_a_subfolder_config_wins_over_the_root(self, repo, monkeypatch, capsys):
        work, _ = repo
        package = work / "packages" / "app"
        package.mkdir(parents=True)
        (package / "VERSION").write_text("3.0.0\n", encoding="utf-8")
        (package / ".bumpversion.cfg").write_text(
            "[bumpversion]\ncurrent_version = 3.0.0\n\n[bumpversion:file:VERSION]\n", encoding="utf-8")
        (package / "src").mkdir()
        monkeypatch.chdir(package / "src")
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and result["new_version"] == "3.0.1"

    def test_no_config_anywhere_says_so(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "rm", "-q", ".bumpversion.cfg")
        _git(work, "commit", "-q", "-m", "no config")
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 4 and result["error"]["code"] == "no_current_version"

    def test_new_version_without_a_part(self, repo, monkeypatch, capsys):
        work, remote = repo
        code, out, _ = _cli(monkeypatch, capsys, "plan", "--new-version", "2.0.0")
        assert code == 0 and out.startswith("1.0.0 → 2.0.0  (--new-version)")
        code, result = _json(monkeypatch, capsys, "--new-version=2.0.0")
        assert code == 0 and result["part"] is None and result["new_version"] == "2.0.0"
        assert _git(remote, "tag", "--list") == "v2.0.0"
        code, result = _json(monkeypatch, capsys, "release", "--new-version", "2.1.0")
        assert code == 0 and result["command"] == "release" and result["part"] is None

    def test_usage_errors_name_bump2v(self, repo, monkeypatch, capsys):
        code, _, err = _cli(monkeypatch, capsys, "patch", "--no-such-flag")
        assert code == 2 and "usage: bump2v" in err and "bumpversion:" not in err


# --- T-035: check fails when a newer tag is on the branch (B8); plan's push preflight ---

class TestTagAhead:
    def test_a_newer_tag_on_the_branch_fails_check(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1")       # a moving major tag isn't a version
        _git(work, "tag", "v1.2.0")   # but this is, and it's ahead of 1.0.0
        code, result = _json(monkeypatch, capsys, "check")
        assert code == 4 and result["error"]["code"] == "tag_ahead"
        assert result["tag_ahead"] == {"name": "v1.2.0", "version": "1.2.0"}

    def test_a_newer_tag_on_another_branch_is_fine(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "checkout", "-q", "-b", "next")
        _commit(work, "n.txt", "feat: next")
        _git(work, "tag", "v2.0.0")
        _git(work, "checkout", "-q", "main")
        code, result = _json(monkeypatch, capsys, "check")
        assert code == 0 and result["tag_ahead"] is None and result["orphan_tags"] == []


    def test_an_orphan_tag_is_reported(self, repo, monkeypatch, capsys):
        work, _ = repo
        # A release whose push failed: the version commit was dropped, its tag stayed.
        _git(work, "checkout", "-q", "--detach")
        _commit(work, "x.txt", "Bump version: 1.0.0 → 1.0.1")
        _git(work, "tag", "v1.0.1")
        _git(work, "checkout", "-q", "main")
        code, out, err = _cli(monkeypatch, capsys, "check")
        assert code == 0 and "v1.0.1 is newer than current_version and on no branch" in err
        assert "`bump2v patch` would stop on it with exit code 5" in err
        _git(work, "tag", "-d", "v1.0.1")
        _git(work, "checkout", "-q", "--detach")
        _commit(work, "y.txt", "a tag nothing would collide with")
        _git(work, "tag", "v1.0.5")
        _git(work, "checkout", "-q", "main")
        code, out, err = _cli(monkeypatch, capsys, "check")
        assert code == 0 and "is newer than current_version" not in err  # in --json, not warned
        code, result = _json(monkeypatch, capsys, "check")
        assert result["orphan_tags"] == [{"name": "v1.0.5", "version": "1.0.5", "blocks": None}]
        assert result["tag_ahead"] is None


class TestPushPreflight:
    def test_plan_checks_the_push(self, repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and result["push"]["preflight"] == {"ok": True, "code": None, "message": None}

    def test_plan_warns_when_the_remote_moved_on(self, repo, tmp_path, monkeypatch, capsys):
        work, remote = repo
        _push_from_other_clone(tmp_path, remote, "someone else's change")
        code, out, err = _cli(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and "warning: push:" in err and "--sync" in err
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert result["push"]["preflight"]["code"] == "remote_ahead"

    def test_plan_without_a_remote(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "remote", "remove", "origin")
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and result["push"]["preflight"]["code"] in ("no_remote", "no_upstream")

    def test_plan_on_a_branch_without_upstream(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "config", "push.default", "simple")
        _git(work, "checkout", "-q", "-b", "feature")
        code, out, err = _cli(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and "(checked)" not in out and "no upstream branch" in err
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert result["push"]["preflight"]["code"] == "no_upstream"

    def test_plan_with_an_unreachable_remote(self, repo, tmp_path, monkeypatch, capsys):
        work, _ = repo
        _git(work, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and not result["push"]["preflight"]["ok"]
        assert result["push"]["preflight"]["code"] != "remote_ahead"

    def test_no_preflight_when_push_is_off(self, repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "plan", "patch", "--no-push")
        assert result["push"]["preflight"] is None


# --- 1.13: --version, show --github-output, check --compare-to ---

from bump2v import __version__


class TestVersionFlag:
    def test_version_prints_bump2vs_own_version(self, monkeypatch, capsys):
        code, out, _ = _cli(monkeypatch, capsys, "--version")
        assert code == 0 and out == f"bump2v {__version__}\n"

    def test_version_json(self, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "--version")
        assert code == 0 and result["command"] == "version" and result["version"] == __version__

    def test_version_needs_no_config(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        code, out, _ = _cli(monkeypatch, capsys, "-V")
        assert code == 0 and out.startswith("bump2v ")


def _outputs(path):
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())


class TestShowGithubOutput:
    def test_show_writes_the_version_tag_and_next_versions(self, repo, tmp_path, monkeypatch, capsys):
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, out, _ = _cli(monkeypatch, capsys, "show", "current_version", "--github-output")
        assert code == 0 and out == "1.0.0\n"
        assert _outputs(out_file) == {"version": "1.0.0", "tag_name": "v1.0.0", "next_major": "2.0.0",
                                      "next_minor": "1.1.0", "next_patch": "1.0.1"}

    def test_show_github_output_without_a_version_fails(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "show", "--github-output")
        assert code == 4 and result["error"]["code"] == "no_current_version"
        assert not out_file.exists()


def _branch_at(work, branch, version):
    """A branch off HEAD whose config and VERSION are at `version`."""
    _git(work, "checkout", "-q", "-b", branch)
    cfg = (work / ".bumpversion.cfg").read_text(encoding="utf-8")
    old = cfg.split("current_version = ")[1].split("\n")[0]
    (work / ".bumpversion.cfg").write_text(cfg.replace(f"current_version = {old}",
                                                        f"current_version = {version}"),
                                           encoding="utf-8")
    (work / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    _git(work, "commit", "-qam", f"Bump version: {old} → {version}")
    _git(work, "checkout", "-q", "-")


class TestCompareTo:
    def test_a_branch_ahead_fails_with_version_behind(self, repo, monkeypatch, capsys):
        work, _ = repo
        _branch_at(work, "development", "1.3.0")
        code, result = _json(monkeypatch, capsys, "check", "--compare-to", "development")
        assert code == 4 and result["error"]["code"] == "version_behind"
        assert result["version_behind"] == {"ref": "development", "version": "1.3.0"}
        assert result["compared_to"] == [{"ref": "development", "version": "1.3.0"}]

    def test_the_highest_of_several_refs_is_reported(self, repo, monkeypatch, capsys):
        work, _ = repo
        _branch_at(work, "a", "1.2.0")
        _branch_at(work, "b", "1.10.0")   # numerically, not as text
        code, result = _json(monkeypatch, capsys, "check", "--compare-to", "a", "--compare-to=b")
        assert code == 4 and result["version_behind"] == {"ref": "b", "version": "1.10.0"}

    def test_a_branch_behind_or_level_passes(self, repo, monkeypatch, capsys):
        work, _ = repo
        _branch_at(work, "old", "0.9.0")
        code, result = _json(monkeypatch, capsys, "check", "--compare-to", "old",
                             "--compare-to", "HEAD")
        assert code == 0 and result["version_behind"] is None
        assert [c["version"] for c in result["compared_to"]] == ["0.9.0", "1.0.0"]

    def test_works_with_tagging_off(self, repo, monkeypatch, capsys):
        work, _ = repo
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True", "tag = False"),
                       encoding="utf-8")
        _git(work, "commit", "-qam", "chore: no tags")
        _branch_at(work, "development", "1.0.1")
        code, out, err = _cli(monkeypatch, capsys, "check", "--compare-to", "development")
        assert code == 4 and "development is at 1.0.1, ahead of current_version 1.0.0" in err

    def test_an_unknown_ref_says_how_to_fetch_it(self, repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "check", "--compare-to", "origin/nope")
        assert code == 1 and result["error"]["code"] == "unknown_ref"
        assert "fetch-depth: 0" in result["error"]["hint"]

    def test_without_compare_to_nothing_is_compared(self, repo, monkeypatch, capsys):
        work, _ = repo
        _branch_at(work, "development", "9.0.0")
        code, result = _json(monkeypatch, capsys, "check")
        assert code == 0 and result["compared_to"] == [] and result["version_behind"] is None

    def test_only_check_takes_compare_to(self, repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "plan", "patch", "--compare-to", "main")
        assert code == 2 and "only with `bump2v check`" in result["error"]["message"]

    def test_compare_to_needs_a_value(self, repo, monkeypatch, capsys):
        code, _, err = _cli(monkeypatch, capsys, "check", "--compare-to")
        assert code == 2 and "--compare-to needs a branch or commit" in err


class TestShallowClone:
    def test_check_warns_in_a_shallow_clone(self, repo, tmp_path, monkeypatch, capsys):
        work, remote = repo
        _git(work, "push", "-q", "--tags")
        shallow = tmp_path / "shallow"
        _git(tmp_path, "clone", "-q", "--depth", "1", remote.as_uri(), str(shallow))
        monkeypatch.chdir(shallow)
        code, out, err = _cli(monkeypatch, capsys, "check")
        assert code == 0 and "shallow clone" in err and "fetch-depth: 0" in err
        code, result = _json(monkeypatch, capsys, "check")
        assert result["shallow"] is True

    def test_a_full_clone_does_not_warn(self, repo, monkeypatch, capsys):
        code, out, err = _cli(monkeypatch, capsys, "check")
        assert code == 0 and "shallow" not in err


# --- a release that always reaches the remote, or stops with nothing half-done ---

def _config_line(work, line):
    cfg = work / ".bumpversion.cfg"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", f"tag = True\n{line}\n"),
                   encoding="utf-8")
    _git(work, "commit", "-q", "-am", "chore: config")


def _hook(remote, script):
    hook = remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\n" + script, encoding="utf-8", newline="\n")
    hook.chmod(0o755)


class TestPushTarget:
    def test_a_lightweight_tag_reaches_the_remote(self, repo, monkeypatch, capsys):
        # --follow-tags pushes annotated tags only; tag_message left empty makes a lightweight one.
        work, remote = repo
        _config_line(work, "tag_message =")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 0 and result["push"]["pushed"]
        assert _git(remote, "tag", "--list") == "v1.0.1"
        assert _git(remote, "cat-file", "-t", "v1.0.1") == "commit"

    def test_push_default_nothing_still_pushes(self, repo, monkeypatch, capsys):
        work, remote = repo
        _git(work, "config", "push.default", "nothing")
        code, _ = _json(monkeypatch, capsys, "patch")
        assert code == 0
        assert _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")
        assert _git(remote, "tag", "--list") == "v1.0.1"

    def test_an_upstream_with_another_name_stops_before_anything_is_written(self, repo, monkeypatch, capsys):
        # git checkout -b feature origin/main tracks main; pushing there would publish the feature.
        work, remote = repo
        _git(work, "branch", "-m", "main", "feature")
        _git(work, "branch", "--set-upstream-to", "origin/main")
        remote_head = _git(remote, "rev-parse", "main")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 6 and result["error"]["code"] == "upstream_mismatch"
        assert _git(remote, "rev-parse", "main") == remote_head
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        _git(work, "config", "push.default", "upstream")   # on purpose
        code, _ = _json(monkeypatch, capsys, "patch")
        assert code == 0 and _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")
        assert _git(remote, "branch", "--list", "feature") == ""

    def test_only_the_new_tag_is_pushed(self, repo, monkeypatch, capsys):
        work, remote = repo
        _git(work, "tag", "-a", "my-scratch-tag", "-m", "not for the remote")
        code, _ = _json(monkeypatch, capsys, "patch")
        assert code == 0 and _git(remote, "tag", "--list") == "v1.0.1"

    def test_no_upstream_stops_before_anything_is_written(self, repo, monkeypatch, capsys):
        work, remote = repo
        _git(work, "branch", "--unset-upstream")
        head = _git(work, "rev-parse", "HEAD")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 6 and result["error"]["code"] == "no_upstream"
        assert "git push -u origin main" in result["error"]["hint"]
        assert _git(work, "rev-parse", "HEAD") == head and _git(work, "tag", "--list") == ""
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        code, _ = _json(monkeypatch, capsys, "patch", "--no-push")
        assert code == 0

    def test_push_default_matching_without_an_upstream_still_pushes(self, repo, monkeypatch, capsys):
        work, remote = repo
        _git(work, "branch", "--unset-upstream")
        _git(work, "config", "push.default", "matching")
        code, _ = _json(monkeypatch, capsys, "patch")
        assert code == 0 and _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")

    def test_auto_setup_remote_pushes_and_sets_the_upstream(self, repo, monkeypatch, capsys):
        work, remote = repo
        _git(work, "branch", "--unset-upstream")
        _git(work, "config", "push.autoSetupRemote", "true")
        code, _ = _json(monkeypatch, capsys, "patch")
        assert code == 0 and _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")
        assert _git(work, "config", "branch.main.merge") == "refs/heads/main"


class TestCiCheckout:
    def test_a_detached_checkout_releases_the_branch_the_ci_names(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _git(work, "checkout", "-q", "--detach")
        _git(work, "update-ref", "-d", "refs/heads/main")   # a CI clone often has no local branch
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        monkeypatch.setenv("CI", "true")
        monkeypatch.setenv("BITBUCKET_BRANCH", "main")
        code, out, err = _cli(monkeypatch, capsys, "release", "patch", "--sync", "--retry", "1", "--json")
        assert code == 0 and json.loads(out)["push"]["pushed"]
        assert "releasing main (from BITBUCKET_BRANCH)" in err
        assert _git(work, "symbolic-ref", "--short", "HEAD") == "main"
        assert _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")

    def test_a_pull_request_run_stops_before_anything_is_written(self, ci_repo, monkeypatch, capsys):
        work, _ = ci_repo
        _git(work, "checkout", "-q", "--detach")
        for name, value in (("CI", "true"), ("GITHUB_ACTIONS", "true"), ("GITHUB_HEAD_REF", "feature"),
                            ("GITHUB_REF_TYPE", "branch"), ("GITHUB_REF_NAME", "12/merge")):
            monkeypatch.setenv(name, value)
        code, result = _json(monkeypatch, capsys, "release", "auto", "--sync")
        assert code == 6 and result["error"]["code"] == "detached_head"
        assert "pull request" in result["error"]["message"]
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"

    @pytest.mark.parametrize("args", [("patch", "--dry-run"), ("plan", "patch"), ("patch", "--no-push"),
                                      ("patch", "--no-commit", "--no-tag")])
    def test_a_pull_request_run_that_wont_push_works_as_before(self, ci_repo, monkeypatch, capsys, args):
        work, _ = ci_repo
        _git(work, "checkout", "-q", "--detach")
        for name, value in (("CI", "true"), ("GITHUB_ACTIONS", "true"), ("GITHUB_HEAD_REF", "feature")):
            monkeypatch.setenv(name, value)
        code, _ = _json(monkeypatch, capsys, *args)
        assert code == 0

    def test_a_commit_that_isnt_on_the_named_branch_isnt_released_as_it(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _commit(work, "side.txt", "fix: a commit only this clone has")
        _git(work, "checkout", "-q", "--detach")
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        monkeypatch.setenv("CI", "true")
        monkeypatch.setenv("CI_COMMIT_BRANCH", "main")
        remote_head = _git(remote, "rev-parse", "main")
        code, out, err = _cli(monkeypatch, capsys, "patch", "--json")
        assert code == 6 and json.loads(out)["error"]["code"] == "detached_head"
        assert "isn't on origin/main" in err
        assert _git(remote, "rev-parse", "main") == remote_head
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"

    @pytest.mark.parametrize("env, branch", [
        ({"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main"}, "main"),
        ({"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.0.0"}, None),
        ({"CI": "true", "CI_COMMIT_BRANCH": "develop"}, "develop"),
        ({"CI": "true", "CI_COMMIT_TAG": "v1.0.0"}, None),
        ({"CI": "true", "CI_MERGE_REQUEST_IID": "4", "CI_COMMIT_BRANCH": "feature"}, None),
        ({"TF_BUILD": "True", "BUILD_SOURCEBRANCH": "refs/heads/release/2.x"}, "release/2.x"),
        ({"JENKINS_URL": "https://ci.example.com", "GIT_BRANCH": "origin/main"}, "main"),
        ({"JENKINS_URL": "https://ci.example.com", "BRANCH_NAME": "PR-3", "CHANGE_ID": "3"}, None),
        ({"BUILDKITE": "true", "BUILDKITE_BRANCH": "main", "BUILDKITE_PULL_REQUEST": "false"}, "main"),
        ({"BUILDKITE": "true", "BUILDKITE_BRANCH": "main", "BUILDKITE_PULL_REQUEST": "7"}, None),
        ({"CI": "true", "CIRCLE_BRANCH": "main"}, "main"),
        ({"BUMP2V_BRANCH": "refs/heads/trunk"}, "trunk"),
        ({}, None),
    ])
    def test_the_branch_each_ci_names(self, monkeypatch, env, branch):
        for name in ("CI", "GITHUB_ACTIONS"):
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        assert bump2v_main._ci_branch()[0] == branch


class TestPushFailures:
    def test_a_network_failure_is_tried_again(self, repo, tmp_path, monkeypatch, capsys):
        work, remote = repo
        marker = (tmp_path / "failed-once").as_posix()
        _hook(remote, f'if [ ! -e "{marker}" ]; then touch "{marker}"; '
                      'echo "error: RPC failed; HTTP 503" >&2; exit 1; fi\nexit 0\n')
        monkeypatch.setattr(bump2v_main.time, "sleep", lambda seconds: None)
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 0 and result["push"]["pushed"]
        assert _git(remote, "tag", "--list") == "v1.0.1"

    def test_a_branch_rule_says_which_rule_and_what_to_do(self, repo, monkeypatch, capsys):
        work, remote = repo
        _hook(remote, "echo 'error: GH013: Repository rule violations found for refs/heads/main.' >&2\n"
                      "echo '- Changes must be made through a pull request.' >&2\nexit 1\n")
        code, result = _json(monkeypatch, capsys, "patch")
        error = result["error"]
        assert code == 6 and error["code"] == "push_failed" and error["reason"] == "protected_branch"
        assert "GH013" in error["message"] and "bypass list" in error["hint"]
        assert not error["retryable"]
        assert "git push --atomic origin HEAD:refs/heads/main refs/tags/v1.0.1" in error["hint"]
        assert "git tag -d v1.0.1 && git reset --keep HEAD~1" in error["hint"]

    def test_a_tag_the_remote_refused_is_reported_then_flagged(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _git(remote, "config", "receive.advertiseAtomic", "false")
        _hook(remote, "while read old new ref; do case $ref in refs/tags/*) "
                      "echo 'tags are locked' >&2; exit 1;; esac; done\nexit 0\n")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 6 and result["error"]["reason"] == "tag_not_pushed"
        assert "git push origin refs/tags/v1.0.1" in result["error"]["hint"]
        assert _git(remote, "log", "-1", "--format=%s", "main").startswith("Bump version: 1.0.0")
        code, out, err = _cli(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 7
        assert "its tag v1.0.1 isn't on origin" in err and "git push origin refs/tags/v1.0.1" in err

    def test_sync_tries_a_failed_fetch_again(self, ci_repo, monkeypatch, capsys):
        real_git, failed = bump2v_main._git, []

        def flaky(*args):
            if args[0] == "fetch" and not failed:
                failed.append(args)
                return subprocess.CompletedProcess(args, 128, "", "fatal: Could not resolve host: h\n")
            return real_git(*args)

        monkeypatch.setattr(bump2v_main, "_git", flaky)
        monkeypatch.setattr(bump2v_main.time, "sleep", lambda seconds: None)
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 0 and failed and result["push"]["pushed"]

    @pytest.mark.parametrize("stderr, reason", [
        ("remote: error: GH006: Protected branch update failed for refs/heads/main.", "protected_branch"),
        ("remote: - Commits must have verified signatures.\n"
         "remote: error: GH013: Repository rule violations found for refs/heads/main.", "unsigned_commits"),
        ("remote: GitLab: You are not allowed to push code to protected branches on this project.",
         "protected_branch"),
        ("remote: Permission to o/r.git denied to github-actions[bot].\nfatal: unable to access "
         "'https://github.com/o/r/': The requested URL returned error: 403", "permission_denied"),
        ("fatal: unable to access 'https://h/': Could not resolve host: h", "unreachable"),
        ("error: RPC failed; HTTP 502 curl 22 The requested URL returned error: 502", "unreachable"),
        (" ! [rejected]        main -> main (fetch first)", "remote_ahead"),
        (" ! [rejected]        v1.0.1 -> v1.0.1 (already exists)", "tag_exists"),
        ("error: something else entirely", None),
    ])
    def test_why_a_push_failed(self, stderr, reason):
        assert bump2v_main._push_error(stderr)[0] == reason


class TestClearerStops:
    def test_auto_reads_a_config_named_with_equals(self, repo, monkeypatch, capsys):
        work, _ = repo
        (work / ".bumpversion.cfg").rename(work / "release.cfg")
        cfg = work / "release.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            "tag = True\n", "tag = True\ntag_name = rel-{new_version}\n"), encoding="utf-8")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "chore: move the config")
        _git(work, "tag", "rel-1.0.0", "HEAD~2")
        _commit(work, "a.txt", "feat: a feature")
        code, result = _json(monkeypatch, capsys, "plan", "auto", "--config-file=release.cfg")
        assert code == 0 and result["auto"]["since"] == "rel-1.0.0" and result["new_version"] == "1.1.0"

    def test_drift_names_the_version_the_file_has(self, repo, monkeypatch, capsys):
        work, _ = repo
        (work / "VERSION").write_text("1.0.9\n", encoding="utf-8")
        _git(work, "commit", "-q", "-am", "fix: edited by hand")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 4 and "(it has 1.0.9 there)" in result["error"]["message"]
        code, out, _ = _cli(monkeypatch, capsys, "check")
        assert code == 4 and "has 1.0.9, not 1.0.0" in out


class TestTagOnly:
    def _released_without_tag(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _config_line(work, "message = Version Updated: {current_version} → {new_version} [skip ci]")
        _git(work, "push", "-q")
        code, _ = _json(monkeypatch, capsys, "patch", "--no-tag")
        assert code == 0 and _git(remote, "tag", "--list") == ""
        return work, remote

    def test_tags_a_skip_ci_version_commit_whose_tag_is_missing(self, ci_repo, monkeypatch, capsys):
        work, remote = self._released_without_tag(ci_repo, monkeypatch, capsys)
        code, result = _json(monkeypatch, capsys, "--tag-only")
        assert code == 0 and result["tag"]["created"] == ["v1.0.1"] and result["push"]["pushed"]
        assert _git(remote, "rev-parse", "v1.0.1^{commit}") == _git(work, "rev-parse", "HEAD")

    def test_stops_when_the_tag_exists(self, ci_repo, monkeypatch, capsys):
        work, remote = self._released_without_tag(ci_repo, monkeypatch, capsys)
        _git(work, "tag", "v1.0.1")
        code, result = _json(monkeypatch, capsys, "--tag-only")
        assert code == 5 and result["error"]["code"] == "tag_exists"
        assert "git push origin refs/tags/v1.0.1" in result["error"]["hint"]


# --- releasing through a pull request (--pr) ---

import http.server
import threading


class _FakeGitHub:
    """The three pull request endpoints bump2v calls, kept in memory."""

    def __init__(self):
        self.pulls, self.requests, self.fail = [], [], None

    def handler(self):
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, data):
                body = json.dumps(data).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _record(self):
                length = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(length) or b"null") if length else None
                fake.requests.append((self.command, self.path, data, self.headers.get("Authorization")))
                return data

            def do_GET(self):
                self._record()
                self._send(200, [p for p in fake.pulls if p["state"] == "open"])

            def do_POST(self):
                data = self._record()
                if fake.fail:
                    return self._send(*fake.fail)
                pull = {"number": len(fake.pulls) + 1, "state": "open", **data}
                pull["html_url"] = f"https://github.example/o/r/pull/{pull['number']}"
                fake.pulls.append(pull)
                self._send(201, pull)

            def do_PATCH(self):
                data = self._record()
                pull = fake.pulls[int(self.path.rsplit("/", 1)[1]) - 1]
                pull.update(data)
                self._send(200, pull)

        return Handler


@pytest.fixture
def github(monkeypatch):
    fake = _FakeGitHub()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), fake.handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("BUMP2V_HOST", "github")   # the test remote is a local path
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_TOKEN", "a-test-token")
    monkeypatch.setenv("NO_PROXY", "*")
    yield fake
    server.shutdown()
    server.server_close()


def _merged_feature(work, name="feature.txt", message="feat: a feature"):
    if not _git(work, "tag", "--list", "v1.0.0"):   # released at 1.0.0, so auto has a start
        _git(work, "tag", "v1.0.0")
        _git(work, "push", "-q", "origin", "v1.0.0")
    _commit(work, name, message)
    _git(work, "push", "-q")


def _merge_release_pull_request(tmp_path, remote, how):
    other = tmp_path / f"merger-{how}"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    _git(other, "config", "user.name", "Maintainer")
    _git(other, "config", "user.email", "maintainer@example.com")
    _git(other, "fetch", "-q", "origin", "bump2v/release-main")
    if how == "squash":
        _git(other, "merge", "-q", "--squash", "origin/bump2v/release-main")
        _git(other, "commit", "-q", "-m", "Bump version: 1.0.0 → 1.1.0 (#1)")
    elif how == "merge":
        _git(other, "merge", "-q", "--no-ff", "-m", "Merge pull request #1 from o/bump2v/release-main",
             "origin/bump2v/release-main")
    else:  # rebase: the version commit lands as it is
        _git(other, "merge", "-q", "--ff-only", "origin/bump2v/release-main")
    _git(other, "push", "-q", "origin", "main")
    return _git(other, "rev-parse", "HEAD")


class TestPullRequestMode:
    def test_proposes_the_release_in_a_pull_request(self, ci_repo, github, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        remote_main = _git(remote, "rev-parse", "main")
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")
        assert code == 0 and result["mode"] == "pull_request"
        assert result["pull_request"]["url"] == "https://github.example/o/r/pull/1"
        assert result["pull_request"]["created"] and result["new_version"] == "1.1.0"
        assert _git(remote, "rev-parse", "main") == remote_main          # main untouched
        assert _git(remote, "tag", "--list") == "v1.0.0"                  # tagged after the merge
        assert _git(remote, "log", "-1", "--format=%s", "bump2v/release-main") == "Bump version: 1.0.0 → 1.1.0"
        assert _git(remote, "rev-parse", "bump2v/release-main~1") == remote_main
        assert _git(work, "symbolic-ref", "--short", "HEAD") == "main"
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        method, path, data, auth = github.requests[-1]
        assert (method, path) == ("POST", "/repos/o/r/pulls") and auth == "Bearer a-test-token"
        assert data["head"] == "bump2v/release-main" and data["base"] == "main"
        assert data["title"] == "Bump version: 1.0.0 → 1.1.0" and "feat: a feature (minor)" in data["body"]

    def test_more_changes_update_the_same_pull_request(self, ci_repo, github, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        assert _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")[0] == 0
        _merged_feature(work, "breaking.txt", "feat!: a breaking change")
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")
        assert code == 0 and not result["pull_request"]["created"] and result["new_version"] == "2.0.0"
        assert [r[0] for r in github.requests].count("POST") == 1 and github.requests[-1][0] == "PATCH"
        assert github.pulls[0]["title"] == "Bump version: 1.0.0 → 2.0.0"
        assert _git(remote, "rev-parse", "bump2v/release-main~1") == _git(remote, "rev-parse", "main")

    @pytest.mark.parametrize("how", ["squash", "merge", "rebase"])
    def test_merging_the_pull_request_is_the_release(self, ci_repo, github, tmp_path, monkeypatch, capsys, how):
        work, remote = ci_repo
        _merged_feature(work)
        assert _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")[0] == 0
        merged = _merge_release_pull_request(tmp_path, remote, how)
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync", "--github-output")
        assert code == 0 and result["released"]["tag"] == "v1.1.0" and result["pull_request"] is None
        assert _git(remote, "rev-parse", "v1.1.0^{commit}") == merged
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs["bumped"] == "true" and outputs["tag"] == "v1.1.0" and outputs["sha"] == merged
        assert (outputs["version"], outputs["previous_version"]) == ("1.1.0", "1.0.0")
        code, _ = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")
        assert code == 7   # released, and nothing new since

    def test_a_feature_after_the_merge_is_proposed_next(self, ci_repo, github, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        assert _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")[0] == 0
        _merge_release_pull_request(tmp_path, remote, "squash")
        github.pulls[0]["state"] = "closed"   # GitHub closes a pull request when it's merged
        _git(work, "pull", "-q")
        _merged_feature(work, "fix.txt", "fix: after the release")
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")
        assert code == 0 and result["released"]["tag"] == "v1.1.0" and result["new_version"] == "1.1.1"
        assert len(github.pulls) == 2

    def test_nothing_to_release(self, ci_repo, github, tmp_path, monkeypatch, capsys):
        work, _ = ci_repo
        _git(work, "tag", "v1.0.0")
        _git(work, "push", "-q", "--tags")
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, _ = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync", "--github-output")
        assert code == 7 and github.requests == []
        assert "bumped=false" in out_file.read_text(encoding="utf-8")

    def test_a_refused_pull_request_says_how_to_allow_it(self, ci_repo, github, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        github.fail = (403, {"message": "GitHub Actions is not permitted to create or approve pull requests."})
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 1 and result["error"]["code"] == "pull_request_failed"
        assert "Allow GitHub Actions to create and approve pull requests" in result["error"]["hint"]
        assert _git(remote, "branch", "--list", "bump2v/release-main") != ""

    def test_without_a_known_host_the_branch_is_pushed(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        code, out, err = _cli(monkeypatch, capsys, "release", "patch", "--pr", "--json")
        assert code == 0 and "Open a pull request from bump2v/release-main into main" in err
        assert _git(remote, "log", "-1", "--format=%s", "bump2v/release-main") == "Bump version: 1.0.0 → 1.0.1"

    def test_gitlab_gets_push_options(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        _git(remote, "config", "receive.advertisePushOptions", "true")
        seen = (tmp_path / "options").as_posix()
        _hook(remote, f'i=0; while [ "$i" -lt "${{GIT_PUSH_OPTION_COUNT:-0}}" ]; do '
                      f'eval "echo \\$GIT_PUSH_OPTION_$i" >> "{seen}"; i=$((i+1)); done\nexit 0\n')
        monkeypatch.setenv("BUMP2V_HOST", "gitlab")
        code, _ = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 0
        options = (tmp_path / "options").read_text(encoding="utf-8").splitlines()
        assert "merge_request.create" in options and "merge_request.target=main" in options
        assert "merge_request.title=Bump version: 1.0.0 → 1.1.0" in options

    def test_the_commit_leaves_out_skip_ci(self, ci_repo, monkeypatch, capsys):
        # A merge that carries [skip ci] would start no pipeline to tag the release.
        work, remote = ci_repo
        _config_line(work, "message = Version Updated: {current_version} → {new_version} [skip ci]")
        _git(work, "push", "-q")
        code, _ = _json(monkeypatch, capsys, "release", "patch", "--pr")
        assert code == 0
        assert _git(remote, "log", "-1", "--format=%s", "bump2v/release-main") == "Version Updated: 1.0.0 → 1.0.1"

    def test_the_config_can_turn_it_on(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _config_line(work, "pull_request = True")
        _git(work, "push", "-q")
        remote_main = _git(remote, "rev-parse", "main")
        code, result = _json(monkeypatch, capsys, "patch")
        assert code == 0 and result["mode"] == "pull_request"
        assert _git(remote, "rev-parse", "main") == remote_main
        code, result = _json(monkeypatch, capsys, "patch", "--dry-run")
        assert code == 0 and result["dry_run"] and result["mode"] == "pull_request"
        code, result = _json(monkeypatch, capsys, "patch", "--no-push")
        assert code == 0 and "mode" not in result     # --no-push: the plain bump, as before

    def test_a_version_commit_not_on_the_remote_is_not_tagged(self, ci_repo, github, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("1.0.0", "1.0.1"), encoding="utf-8")
        (work / "VERSION").write_text("1.0.1\n", encoding="utf-8")
        _git(work, "commit", "-q", "-am", "Bump version: 1.0.0 → 1.0.1")   # not pushed
        code, out, err = _cli(monkeypatch, capsys, "release", "patch", "--pr", "--json")
        assert "isn't on origin/main yet, so it isn't tagged" in err
        assert _git(remote, "tag", "--list") == "v1.0.0"

    def test_plan_previews_it_and_changes_nothing(self, ci_repo, github, tmp_path, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        refs = _git(remote, "for-each-ref")
        code, out, _ = _cli(monkeypatch, capsys, "plan", "auto", "--pr")
        assert code == 0 and "push:   bump2v/release-main, in a pull request into main\n" in out
        assert "tag:    v1.1.0 (once the pull request is merged)" in out
        assert _git(remote, "for-each-ref") == refs and github.requests == []
        assert _json(monkeypatch, capsys, "release", "auto", "--pr")[0] == 0
        merged = _merge_release_pull_request(tmp_path, remote, "squash")
        _git(work, "pull", "-q")
        code, result = _json(monkeypatch, capsys, "plan", "auto", "--pr")
        assert code == 0 and result["released"]["sha"] == merged and result["pull_request"] is None
        _merged_feature(work, "fix.txt", "fix: after the merge")
        code, result = _json(monkeypatch, capsys, "plan", "auto", "--pr")
        assert code == 0 and result["new_version"] == "1.1.1"
        assert result["auto"]["since"] == merged and len(result["auto"]["commits"]) == 1

    def test_a_version_set_by_hand_is_not_tagged(self, ci_repo, github, monkeypatch, capsys):
        # current_version changed in an ordinary commit and was never tagged: tagging it
        # could start a publish of something that was never released.
        work, remote = ci_repo
        _merged_feature(work)
        cfg = work / ".bumpversion.cfg"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("1.0.0", "1.0.5"), encoding="utf-8")
        (work / "VERSION").write_text("1.0.5\n", encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: set the version by hand")
        sha = _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q")
        code, out, err = _cli(monkeypatch, capsys, "release", "auto", "--pr", "--json")
        assert code == 0 and json.loads(out)["released"] is None
        assert f"git tag v1.0.5 {sha} && git push origin refs/tags/v1.0.5" in err
        assert _git(remote, "tag", "--list") == "v1.0.0"

    def test_a_rerun_with_nothing_new_leaves_the_branch(self, ci_repo, github, monkeypatch, capsys):
        # Replacing the commit would drop approvals ("dismiss stale reviews") and restart checks.
        work, remote = ci_repo
        _merged_feature(work)
        monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-01T10:00:00Z")
        assert _json(monkeypatch, capsys, "release", "auto", "--pr")[0] == 0
        first = _git(remote, "rev-parse", "bump2v/release-main")
        monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-01T11:00:00Z")
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 0 and not result["pull_request"]["pushed"]
        assert _git(remote, "rev-parse", "bump2v/release-main") == first
        assert [r[0] for r in github.requests] == ["GET", "POST", "GET"]   # no PATCH either

    def test_a_refused_push_leaves_the_checkout_as_it_was(self, ci_repo, github, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        head = _git(work, "rev-parse", "HEAD")
        _hook(remote, 'echo "remote: error: GH013: Repository rule violations found for refs/heads/bump2v/release-main." >&2\n'
                      'echo "remote: - Cannot force-push to this branch" >&2\nexit 1\n')
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 6 and result["error"]["reason"] == "protected_branch"
        assert "Leave bump2v/release-* out of the rule" in result["error"]["hint"]
        assert _git(work, "symbolic-ref", "--short", "HEAD") == "main"
        assert _git(work, "rev-parse", "HEAD") == head and _git(work, "status", "--porcelain") == ""
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"
        assert github.requests == []

    def test_a_dirty_tree_is_refused(self, ci_repo, monkeypatch, capsys):
        work, _ = ci_repo
        (work / "VERSION").write_text("local edit\n", encoding="utf-8")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--pr")
        assert code == 3 and result["error"]["code"] == "dirty"
        assert (work / "VERSION").read_text(encoding="utf-8") == "local edit\n"

    def test_a_taken_tag_stops_before_anything_is_pushed(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _merged_feature(work)
        _git(work, "push", "-q", "origin", "HEAD~1:refs/tags/v1.1.0")   # on the remote only
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 5 and result["error"]["code"] == "tag_exists"
        assert _git(remote, "branch", "--list", "bump2v/release-main") == ""

    def test_a_run_on_the_release_branch_has_nothing_to_do(self, ci_repo, monkeypatch, capsys):
        work, _ = ci_repo
        _git(work, "checkout", "-q", "-b", "bump2v/release-main")
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 7 and result["error"]["code"] == "nothing_to_release"

    def test_dry_run_under_the_config_previews_the_pull_request(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _config_line(work, "pull_request = True")
        _git(work, "push", "-q")
        code, out, _ = _cli(monkeypatch, capsys, "patch", "--dry-run")
        assert code == 0 and "in a pull request into main" in out
        code, out, _ = _cli(monkeypatch, capsys, "release", "patch", "--pr", "--dry-run")
        assert code == 0 and "in a pull request into main" in out
        assert _git(remote, "branch", "--list", "bump2v/release-main") == ""

    def test_a_failed_proposal_still_reports_the_release_it_tagged(self, ci_repo, github, tmp_path,
                                                                    monkeypatch, capsys):
        # Otherwise the tag is pushed, the step fails without outputs, and the re-run sees
        # the tag and reports bumped=false: that release would never be built.
        work, remote = ci_repo
        _merged_feature(work)
        assert _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")[0] == 0
        _merge_release_pull_request(tmp_path, remote, "squash")
        github.pulls[0]["state"] = "closed"
        _git(work, "pull", "-q")
        _merged_feature(work, "fix.txt", "fix: after the release")
        github.fail = (403, {"message": "Resource not accessible by integration"})
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync", "--github-output")
        assert code == 0 and result["released"]["tag"] == "v1.1.0" and result["pull_request"] is None
        assert result["warning"]["code"] == "pull_request_failed"
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs["bumped"] == "true" and outputs["tag"] == "v1.1.0"
        assert "v1.1.0" in _git(remote, "tag", "--list")
        github.fail = None
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync")
        assert code == 0 and result["new_version"] == "1.1.1"    # proposed on the next run

    def test_a_failed_proposal_with_nothing_tagged_fails(self, ci_repo, github, monkeypatch, capsys):
        work, _ = ci_repo
        _merged_feature(work)
        github.fail = (403, {"message": "Resource not accessible by integration"})
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr")
        assert code == 1 and result["error"]["code"] == "pull_request_failed"

    @pytest.mark.parametrize("line", ["tag = False", "tag_name = {now:%Y}-v{new_version}"])
    def test_it_needs_tags(self, ci_repo, monkeypatch, capsys, line):
        work, remote = ci_repo
        cfg = work / ".bumpversion.cfg"
        text = cfg.read_text(encoding="utf-8")
        cfg.write_text(text.replace("tag = True\n", "tag = False\n") if line == "tag = False"
                       else text.replace("tag = True\n", f"tag = True\n{line}\n"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: config")
        _git(work, "push", "-q")
        refs = _git(remote, "for-each-ref")
        for command in ("release", "plan"):
            code, result = _json(monkeypatch, capsys, command, "patch", "--pr")
            assert code == 2 and "needs tag = True" in result["error"]["message"]
        assert _git(remote, "for-each-ref") == refs

    @pytest.mark.parametrize("where", ["toml", "pyproject", "subfolder"])
    def test_the_config_turns_it_on_wherever_it_is(self, ci_repo, monkeypatch, capsys, where):
        # Missing it would push straight to the base branch.
        work, _ = ci_repo
        if where == "subfolder":
            _config_line(work, "pull_request = True")
            (work / "sub").mkdir()
            monkeypatch.chdir(work / "sub")
        else:
            (work / ".bumpversion.cfg").unlink()
            name = ".bumpversion.toml" if where == "toml" else "pyproject.toml"
            (work / name).write_text(
                '[tool.bumpversion]\ncurrent_version = "1.0.0"\ncommit = true\ntag = true\n'
                'pull_request = true\n\n[[tool.bumpversion.files]]\nfilename = "VERSION"\n',
                encoding="utf-8")
            _git(work, "add", "-A")
            _git(work, "commit", "-q", "-m", "chore: toml config")
        code, result = _json(monkeypatch, capsys, "plan", "patch")
        assert code == 0 and result["mode"] == "pull_request"

    def test_no_push_is_a_usage_error(self, ci_repo, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "release", "patch", "--pr", "--no-push")
        assert code == 2 and result["error"]["code"] == "usage"


class TestVersionCommitSubjects:
    TEMPLATE = "Version Updated: {current_version} → {new_version} [skip ci]"

    @pytest.mark.parametrize("subject", [
        "Version Updated: 1.2.3 → 1.3.0 [skip ci]",
        "Version Updated: 1.2.3 → 1.3.0",
        "Version Updated: 1.2.3 → 1.3.0 (#12)",
    ])
    def test_pull_request_mode_reads_a_merged_release(self, subject):
        regex = bump2v_main._template_regex(self.TEMPLATE, loose=True)
        assert regex.match(bump2v_main._normalize_subject(subject))

    @pytest.mark.parametrize("subject, matches", [
        ("Version Updated: 1.2.3 → 1.3.0 [skip ci]", True),
        ("Version Updated: 1.2.3 → 1.3.0", False),
        ("Version Updated: 1.2.3 → 1.3.0 (#12)", False),
    ])
    def test_other_modes_match_as_before(self, subject, matches):
        regex = bump2v_main._template_regex(self.TEMPLATE)
        assert bool(regex.match(bump2v_main._normalize_subject(subject, loose=False))) is matches

    def test_a_squashed_subject_still_bumps_outside_pull_request_mode(self, ci_repo, monkeypatch, capsys):
        # As in 1.13: only the exact version commit subject stops a plain release.
        work, remote = ci_repo
        _config_line(work, "message = Version Updated: {current_version} → {new_version} [skip ci]")
        _commit(work, "x.txt", "Version Updated: 0.9.0 → 1.0.0 (#12)")
        _git(work, "push", "-q")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 0 and result["new_version"] == "1.0.1"

    def test_release_subject_names_both_versions(self, repo):
        regex = bump2v_main._release_subject([], "1.0.0", "1.1.0")
        assert regex.match("Bump version: 1.0.0 → 1.1.0")
        assert not regex.match("Bump version: 1.0.0 → 1.2.0")



# --- repair (repair = True, --repair) ---

def _set_version(work, version, message):
    cfg = work / ".bumpversion.cfg"
    text = re.sub(r"current_version = \S+", f"current_version = {version}", cfg.read_text(encoding="utf-8"))
    cfg.write_text(text, encoding="utf-8")
    (work / "VERSION").write_text(version + "\n", encoding="utf-8")
    _git(work, "commit", "-q", "-am", message)


@pytest.fixture
def behind(ci_repo):
    """v1.2.0 is on main, but a merge took the config back to 1.0.0."""
    work, remote = ci_repo
    _set_version(work, "1.2.0", "Bump version: 1.0.0 → 1.2.0")
    _git(work, "tag", "v1.2.0")
    _set_version(work, "1.0.0", "chore: take the old config back")
    _commit(work, "after.txt", "fix: after")
    _git(work, "push", "-q", "origin", "main", "--tags")
    return work, remote


@pytest.fixture
def orphan(ci_repo):
    """v1.0.1 is on a commit on no branch, as a release whose push failed leaves it."""
    work, remote = ci_repo
    sha = _git(work, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Bump version: 1.0.0 → 1.0.1")
    _git(work, "tag", "v1.0.1", sha)
    _git(work, "push", "-q", "origin", "v1.0.1")
    return work, remote


@pytest.fixture
def untagged(ci_repo):
    """The version commit for 1.0.1 landed, its tag didn't."""
    work, remote = ci_repo
    _set_version(work, "1.0.1", "Bump version: 1.0.0 → 1.0.1")
    _git(work, "push", "-q")
    return work, remote


class TestRepairOff:
    """Without repair, each case keeps its 1.13 result, with a warning or hint naming the fix."""

    def test_behind_a_release_on_the_branch(self, behind, monkeypatch, capsys):
        work, remote = behind
        code, out, err = _cli(monkeypatch, capsys, "release", "patch", "--sync", "--json")
        assert code == 0 and json.loads(out)["new_version"] == "1.0.1" and "repaired" not in json.loads(out)
        assert "bump2v release --new-version 1.2.1 (or repair = True)" in err

    def test_next_tag_taken_off_the_branch(self, orphan, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync")
        assert code == 5 and result["error"]["code"] == "tag_exists"
        assert "repair = True" in result["error"]["hint"]

    def test_version_commit_without_its_tag(self, untagged, monkeypatch, capsys):
        work, remote = untagged
        code, out, err = _cli(monkeypatch, capsys, "release", "auto", "--sync", "--json")
        assert code == 7 and "repair = True does this for you" in err
        assert _git(remote, "tag", "--list") == ""

    def test_push_later_names_the_branch_and_tag(self, ci_repo, monkeypatch, capsys):
        code, _, err = _cli(monkeypatch, capsys, "patch", "--no-push")
        assert code == 0 and "git push --atomic origin HEAD:refs/heads/main refs/tags/v1.0.1" in err


class TestRepairOn:
    def test_realigns_to_the_release_on_the_branch(self, behind, monkeypatch, capsys):
        work, remote = behind
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync", "--repair")
        assert code == 0 and result["new_version"] == "1.2.1"
        assert result["repaired"] == [{"action": "realigned", "tag": "v1.2.0", "from": "1.0.0", "to": "1.2.1"}]
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.2.1\n"
        assert "v1.2.1" in _git(remote, "tag", "--list").split()

    def test_a_higher_tag_that_isnt_this_configs_release_is_left(self, ci_repo, monkeypatch, capsys):
        # A tag made by hand on a commit whose config doesn't say that version.
        work, remote = ci_repo
        _git(work, "tag", "v9.0.0", "HEAD~1")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--repair")
        assert code == 0 and result["new_version"] == "1.0.1" and "repaired" not in result

    def test_steps_past_a_tag_off_the_branch(self, orphan, monkeypatch, capsys):
        work, remote = orphan
        orphan_sha = _git(remote, "rev-parse", "v1.0.1")
        code, result = _json(monkeypatch, capsys, "release", "patch", "--sync", "--repair")
        assert code == 0 and result["new_version"] == "1.0.2"
        assert result["repaired"] == [{"action": "skipped", "tag": "v1.0.1", "to": "1.0.2"}]
        assert _git(remote, "rev-parse", "v1.0.1") == orphan_sha     # left as it was

    def test_never_steps_past_a_major(self, orphan, monkeypatch, capsys):
        work, _ = orphan
        sha = _git(work, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Bump version: 1.0.0 → 2.0.0")
        _git(work, "tag", "v2.0.0", sha)
        code, result = _json(monkeypatch, capsys, "release", "major", "--repair")
        assert code == 5 and result["error"]["code"] == "tag_exists"

    def test_an_explicit_new_version_is_kept(self, behind, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "release", "patch", "--new-version", "1.0.5", "--repair")
        assert code == 0 and result["new_version"] == "1.0.5" and "repaired" not in result

    def test_finishes_a_release_whose_tag_never_landed(self, untagged, tmp_path, monkeypatch, capsys):
        work, remote = untagged
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "release", "auto", "--sync", "--repair", "--github-output")
        head = _git(work, "rev-parse", "HEAD")
        assert code == 0 and result["repaired"] == [{"action": "tagged", "tag": "v1.0.1", "to": "1.0.1"}]
        assert _git(remote, "rev-parse", "v1.0.1^{commit}") == head
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs == {"version": "1.0.1", "previous_version": "1.0.0", "tag": "v1.0.1",
                           "sha": head, "bumped": "true", "pushed": "true"}
        code, _ = _json(monkeypatch, capsys, "release", "auto", "--sync", "--repair")
        assert code == 7      # finished: nothing more to do

    def test_a_tag_this_clone_made_is_pushed(self, ci_repo, monkeypatch, capsys):
        # The non-atomic fallback: the branch landed, the tag (made here) didn't.
        work, remote = ci_repo
        _set_version(work, "1.0.1", "Bump version: 1.0.0 → 1.0.1")
        _git(work, "tag", "-a", "v1.0.1", "-m", "Bump version: 1.0.0 → 1.0.1")
        _git(work, "push", "-q", "origin", "main")
        tag_object = _git(work, "rev-parse", "v1.0.1")
        code, _ = _json(monkeypatch, capsys, "release", "patch", "--sync", "--repair")
        assert code == 0 and _git(remote, "rev-parse", "v1.0.1") == tag_object

    def test_an_unpushed_version_commit_goes_out_with_its_tag(self, ci_repo, monkeypatch, capsys):
        # bump2v patch --no-push, the tag lost; then a run with repair. The tag must never
        # reach the remote without its commit.
        work, remote = ci_repo
        _set_version(work, "1.0.1", "Bump version: 1.0.0 → 1.0.1")
        code, result = _json(monkeypatch, capsys, "patch", "--repair")
        assert code == 0 and result["repaired"][0]["action"] == "tagged"
        assert _git(remote, "rev-parse", "main") == _git(work, "rev-parse", "HEAD")
        assert _git(remote, "rev-parse", "v1.0.1^{commit}") == _git(work, "rev-parse", "HEAD")

    def test_a_refused_branch_leaves_no_tag_anywhere(self, ci_repo, monkeypatch, capsys):
        work, remote = ci_repo
        _set_version(work, "1.0.1", "Bump version: 1.0.0 → 1.0.1")
        _hook(remote, 'while read old new ref; do [ "$ref" = refs/heads/main ] && '
                      '{ echo "refused main" >&2; exit 1; }; done\nexit 0\n')
        code, result = _json(monkeypatch, capsys, "patch", "--repair")
        assert code == 6 and result["error"]["code"] == "push_failed"
        assert _git(remote, "tag", "--list") == "" and _git(work, "tag", "--list") == ""

    @pytest.mark.parametrize("how", ["config push = False", "--no-tag"])
    def test_push_off_or_no_tag_finish_nothing(self, ci_repo, monkeypatch, capsys, how):
        work, remote = ci_repo
        args = ["release", "auto", "--sync", "--repair"]
        if how == "--no-tag":
            args.append("--no-tag")
        else:   # in the version commit itself, so it stays the branch tip
            cfg = work / ".bumpversion.cfg"
            cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True\n", "tag = True\npush = False\n"),
                           encoding="utf-8")
        _set_version(work, "1.0.1", "Bump version: 1.0.0 → 1.0.1")
        _git(work, "push", "-q")
        code, _ = _json(monkeypatch, capsys, *args)
        assert code == 7 and _git(remote, "tag", "--list") == ""

    def test_no_tag_steps_past_nothing(self, orphan, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "release", "patch", "--no-tag", "--no-push", "--repair")
        assert code == 0 and result["new_version"] == "1.0.1" and "repaired" not in result

    def test_dry_run_and_no_push_finish_nothing(self, untagged, monkeypatch, capsys):
        work, remote = untagged
        for flag in ("--dry-run", "--no-push"):
            code, _ = _json(monkeypatch, capsys, "release", "auto", "--sync", "--repair", flag)
            assert code == 7
        assert _git(remote, "tag", "--list") == "" and _git(work, "tag", "--list") == ""

    def test_plan_previews_the_repair(self, behind, monkeypatch, capsys):
        work, remote = behind
        refs = _git(remote, "for-each-ref")
        code, result = _json(monkeypatch, capsys, "plan", "patch", "--repair")
        assert code == 0 and result["new_version"] == "1.2.1" and result["repaired"][0]["action"] == "realigned"
        assert _git(remote, "for-each-ref") == refs

    def test_pull_request_mode_repairs_too(self, behind, github, monkeypatch, capsys):
        code, result = _json(monkeypatch, capsys, "release", "patch", "--pr", "--repair")
        assert code == 0 and result["new_version"] == "1.2.1" and result["repaired"][0]["action"] == "realigned"
        assert github.pulls[0]["title"] == "Bump version: 1.0.0 → 1.2.1"

    @pytest.mark.parametrize("where", ["cfg", "toml", "pyproject", "subfolder"])
    def test_the_config_turns_it_on_wherever_it_is(self, orphan, monkeypatch, capsys, where):
        # The orphan case, which reads no history: a realign needs the tag's commit to
        # have this config file, and a config moved to TOML after it hasn't.
        work, _ = orphan
        if where in ("cfg", "subfolder"):
            _config_line(work, "repair = True")
            if where == "subfolder":
                (work / "sub").mkdir()
                monkeypatch.chdir(work / "sub")
        else:
            (work / ".bumpversion.cfg").unlink()
            name = ".bumpversion.toml" if where == "toml" else "pyproject.toml"
            (work / name).write_text(
                '[tool.bumpversion]\ncurrent_version = "1.0.0"\ncommit = true\ntag = true\n'
                'repair = true\npull_request = false\n\n[[tool.bumpversion.files]]\nfilename = "VERSION"\n',
                encoding="utf-8")
            _git(work, "add", "-A")
            _git(work, "commit", "-q", "-m", "chore: toml config")
        code, out, err = _cli(monkeypatch, capsys, "plan", "patch", "--json")
        assert code == 0 and json.loads(out)["new_version"] == "1.0.2"
        assert "Ignoring unsupported option" not in err


class TestIgnoreCommits:
    """ignore_commits: `auto` leaves out a pipeline's own record-keeping commits (opt-in)."""

    RECORD = "ci: store the image digest sha256:0f3c [skip ci]"

    @staticmethod
    def _ignore(work, *patterns):
        cfg = work / ".bumpversion.cfg"
        lines = "".join(f"    {p}\n" for p in patterns)
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            "tag = True\n", f"tag = True\nignore_commits =\n{lines}"), encoding="utf-8")
        _git(work, "commit", "-q", "-am", "chore: ignore the pipeline's own commits")

    def test_off_by_default_a_record_commit_still_releases_a_patch(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0")
        _commit(work, "promoted.txt", self.RECORD)
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0 and result["new_version"] == "1.0.1"
        assert result["auto"]["ignored"] == []

    def test_matching_commits_are_left_out_and_listed(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0")
        self._ignore(work, r"^ci: store the image digest ", r"^chore: ignore the pipeline")
        _commit(work, "promoted.txt", self.RECORD)
        _commit(work, "feature.txt", "feat: a feature")
        code, out, err = _cli(monkeypatch, capsys, "plan", "auto")
        assert code == 0
        assert "ignored" in err and self.RECORD[:40] in err
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0 and result["auto"]["level"] == "minor" and result["new_version"] == "1.1.0"
        assert [c["subject"] for c in result["auto"]["commits"]] == ["feat: a feature"]
        assert result["auto"]["ignored"] == [self.RECORD, "chore: ignore the pipeline's own commits"]

    def test_a_merge_commit_is_matched_by_its_pull_request_title(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0")
        self._ignore(work, r"^ci: store ", r"^chore: ignore ")
        _git(work, "checkout", "-q", "-b", "record")
        _commit(work, "promoted.txt", self.RECORD)
        _git(work, "checkout", "-q", "main")
        _git(work, "merge", "-q", "--no-ff", "record",
             "-m", "Merge pull request #3 from o/record", "-m", self.RECORD)
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 7 and result["error"]["code"] == "nothing_to_release"
        assert result["ignored"].count(self.RECORD) == 2   # the commit and the merge that brought it

    def test_only_ignored_commits_is_nothing_to_release(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, _ = ci_repo
        _json(monkeypatch, capsys, "release", "patch")
        self._ignore(work, r"^ci: store the image digest ", r"^chore: ignore ")
        _commit(work, "promoted.txt", self.RECORD)
        _git(work, "push", "-q")
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "release", "auto", "--github-output")
        assert code == 7 and result["error"]["code"] == "nothing_to_release"
        assert "ignore_commits" in result["error"]["message"]
        assert self.RECORD in result["ignored"]
        outputs = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
        assert outputs["version"] == "1.0.1" and outputs["bumped"] == "false"
        assert _git(work, "tag", "--list") == "v1.0.1"

    def test_a_bad_pattern_is_a_usage_error(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0")
        self._ignore(work, "chore: (unclosed")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 2 and result["error"]["code"] == "usage"
        assert "ignore_commits" in result["error"]["message"] and result["error"]["hint"]

    def test_toml_takes_a_list(self, repo, monkeypatch, capsys):
        work, _ = repo
        (work / ".bumpversion.cfg").unlink()
        (work / ".bumpversion.toml").write_text(
            '[tool.bumpversion]\ncurrent_version = "1.0.0"\ncommit = true\ntag = true\n'
            "ignore_commits = ['^ci: store the image digest ', '^chore: toml']\n\n"
            '[[tool.bumpversion.files]]\nfilename = "VERSION"\n', encoding="utf-8")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "chore: toml config")
        _git(work, "tag", "v1.0.0")
        _commit(work, "promoted.txt", self.RECORD)
        _commit(work, "fix.txt", "fix: a fix")
        code, out, err = _cli(monkeypatch, capsys, "plan", "auto", "--json")
        result = json.loads(out)
        assert code == 0 and result["new_version"] == "1.0.1"
        assert result["auto"]["ignored"] == [self.RECORD]
        assert "Ignoring unsupported option" not in err

    def test_pull_request_mode_opens_nothing_for_ignored_commits(self, ci_repo, github, tmp_path,
                                                                 monkeypatch, capsys):
        work, _ = ci_repo
        _git(work, "tag", "v1.0.0")
        _git(work, "push", "-q", "--tags")
        self._ignore(work, r"^ci: store the image digest ", r"^chore: ignore ")
        _commit(work, "promoted.txt", self.RECORD)
        _git(work, "push", "-q")
        out_file = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
        code, result = _json(monkeypatch, capsys, "release", "auto", "--pr", "--sync", "--github-output")
        assert code == 7 and github.requests == []
        assert self.RECORD in result["ignored"]
        assert "bumped=false" in out_file.read_text(encoding="utf-8")

    @pytest.mark.parametrize("form", ["cfg", "cfg-untagged", "toml"])
    def test_a_release_skips_them_and_a_rerun_releases_nothing(self, ci_repo, monkeypatch, capsys, form):
        work, _ = ci_repo
        patterns = [r"^ci: store the image digest ", r"^chore: ignore "]
        if form == "toml":
            (work / ".bumpversion.cfg").unlink()
            (work / ".bumpversion.toml").write_text(
                '[tool.bumpversion]\ncurrent_version = "1.0.0"\ncommit = true\ntag = true\n'
                f"ignore_commits = {patterns!r}\n\n"
                '[[tool.bumpversion.files]]\nfilename = "VERSION"\n', encoding="utf-8")
            _git(work, "add", "-A")
            _git(work, "commit", "-q", "-m", "chore: ignore them, in TOML")
        else:
            self._ignore(work, *patterns)
            if form == "cfg-untagged":
                cfg = work / ".bumpversion.cfg"
                cfg.write_text(cfg.read_text(encoding="utf-8").replace("tag = True", "tag = False"),
                               encoding="utf-8")
                _git(work, "commit", "-q", "-am", "chore: ignore tags too")
        code, _ = _json(monkeypatch, capsys, "release", "patch")   # the last release: 1.0.1
        assert code == 0
        _commit(work, "digest.txt", self.RECORD)
        _commit(work, "fix.txt", "fix: a fix")
        code, result = _json(monkeypatch, capsys, "release", "auto")
        assert code == 0 and result["new_version"] == "1.0.2" and result["push"]["pushed"]
        assert result["auto"]["ignored"] == [self.RECORD]
        config = (work / (".bumpversion.toml" if form == "toml" else ".bumpversion.cfg")).read_text(encoding="utf-8")
        assert all(p in config for p in patterns) and "1.0.2" in config
        tags = _git(work, "tag", "--list")
        _commit(work, "digest-2.txt", self.RECORD)   # the pipeline records the 1.0.2 image
        code, result = _json(monkeypatch, capsys, "release", "auto")
        assert code == 7 and result["error"]["code"] == "nothing_to_release"
        assert (work / "VERSION").read_text(encoding="utf-8") == "1.0.2\n"
        assert _git(work, "tag", "--list") == tags == ("" if form == "cfg-untagged" else "v1.0.1\nv1.0.2")

    def test_a_squash_merge_suffix_doesnt_defeat_an_anchored_pattern(self, repo, monkeypatch, capsys):
        work, _ = repo
        _git(work, "tag", "v1.0.0")
        self._ignore(work, r"^ci: store the image digest$", r"^chore: ignore ")
        _commit(work, "digest.txt", "ci: store the image digest (#41)")
        _commit(work, "fix.txt", "fix: a fix (#42)")
        code, result = _json(monkeypatch, capsys, "plan", "auto")
        assert code == 0 and result["auto"]["ignored"][0] == "ci: store the image digest (#41)"
        assert [c["subject"] for c in result["auto"]["commits"]] == ["fix: a fix (#42)"]


class TestSummary:
    """--summary: the release card in $GITHUB_STEP_SUMMARY, for each way a run ends."""

    @staticmethod
    def _card(tmp_path, monkeypatch):
        path = tmp_path / "step_summary.md"
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
        return path

    def test_a_release_writes_the_card(self, ci_repo, tmp_path, monkeypatch, capsys):
        card = self._card(tmp_path, monkeypatch)
        code, result = _json(monkeypatch, capsys, "release", "patch", "--summary")
        assert code == 0 and result["new_version"] == "1.0.1"   # --json is unchanged
        text = card.read_text(encoding="utf-8")
        assert text.startswith("### bump2v: released 1.0.1")
        assert "| Tag | `v1.0.1` |" in text and "| Push | pushed |" in text

    def test_nothing_to_release_writes_the_card_and_keeps_exit_7(self, ci_repo, tmp_path, monkeypatch, capsys):
        work, _ = ci_repo
        _git(work, "tag", "v1.0.0")
        card = self._card(tmp_path, monkeypatch)
        code, _, _ = _cli(monkeypatch, capsys, "release", "auto", "--summary")
        assert code == 7 and "nothing to release" in card.read_text(encoding="utf-8")

    def test_a_stop_writes_what_to_do(self, repo, tmp_path, monkeypatch, capsys):
        work, _ = repo
        (work / "VERSION").write_text("changed\n", encoding="utf-8")
        card = self._card(tmp_path, monkeypatch)
        code, _, _ = _cli(monkeypatch, capsys, "release", "patch", "--summary")
        text = card.read_text(encoding="utf-8")
        assert code == 3 and "stopped (`dirty_tree`, exit code 3)" in text and "What to do" in text

    def test_plan_previews_the_card(self, repo, tmp_path, monkeypatch, capsys):
        card = self._card(tmp_path, monkeypatch)
        code, _, _ = _cli(monkeypatch, capsys, "plan", "minor", "--summary")
        assert code == 0 and card.read_text(encoding="utf-8").startswith("### bump2v: would release 1.1.0")

    def test_off_by_default_and_only_for_releases(self, repo, tmp_path, monkeypatch, capsys):
        card = self._card(tmp_path, monkeypatch)
        _cli(monkeypatch, capsys, "plan", "patch")
        _cli(monkeypatch, capsys, "show", "--summary")
        assert not card.exists()

    def test_without_a_job_summary_it_only_warns(self, repo, monkeypatch, capsys):
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        code, _, err = _cli(monkeypatch, capsys, "plan", "patch", "--summary")
        assert code == 0 and "GITHUB_STEP_SUMMARY is not set" in err

    def test_a_card_that_breaks_never_fails_the_release(self, ci_repo, tmp_path, monkeypatch, capsys):
        card = self._card(tmp_path, monkeypatch)

        def broken(*args, **kwargs):
            raise KeyError("new_version")

        monkeypatch.setattr(bump2v_main.summary, "card", broken)
        code, _, err = _cli(monkeypatch, capsys, "release", "patch", "--summary")
        assert code == 0 and "couldn't make the release card" in err and not card.exists()
