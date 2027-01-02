"""The release card (--summary): what it says for each outcome, and that it never breaks a run."""

from bump2v import summary
from bump2v.output import Failure


def _payload(**overrides):
    payload = {
        "dry_run": False, "current_version": "1.3.2", "new_version": "1.4.0", "part": "minor",
        "auto": {"level": "minor", "since": "v1.3.2", "conventional": True,
                 "commits": [{"subject": "feat: export to CSV", "level": "minor"},
                             {"subject": "docs: a typo", "level": None}],
                 "ignored": ["ci: store the image digest [skip ci]"]},
        "files": [{"path": "package.json", "changed": True, "matches": 1},
                  {"path": "VERSION", "changed": True, "matches": 1}],
        "commit": {"enabled": True, "message": "Bump", "sha": "5e14d6f" + "0" * 33},
        "tag": {"enabled": True, "name": "v1.4.0", "created": True},
        "push": {"enabled": True, "pushed": True},
    }
    payload.update(overrides)
    return payload


class _Out:
    def __init__(self):
        self.said = []

    def say(self, text, fancy=None):
        self.said.append(text)


class TestCard:
    def test_a_release(self):
        text = summary.card("release", _payload())
        assert text.startswith("### bump2v: released 1.4.0\n")
        assert "| Version | `1.3.2` → **`1.4.0`** |" in text
        assert "| Why | minor, from 2 commits since `v1.3.2` |" in text
        assert "| Tag | `v1.4.0` |" in text and "| Commit | `5e14d6f` |" in text
        assert "| Files | `package.json`, `VERSION` |" in text and "| Push | pushed |" in text
        assert "<summary>2 commits, 1 ignored</summary>" in text
        assert "- docs: a typo — patch" in text
        assert "- ci: store the image digest \\[skip ci\\] — ignored" in text

    def test_a_preview_writes_nothing(self):
        text = summary.card("plan", _payload(dry_run=True, commit={"enabled": True, "sha": None},
                                             push={"enabled": True, "pushed": False}))
        assert text.startswith("### bump2v: would release 1.4.0")
        assert "nothing written (dry run)" in text and "| Commit |" not in text

    def test_a_part_given_by_hand_and_push_off(self):
        text = summary.card("release", _payload(auto=None, part="patch", new_version="1.3.3",
                                                push={"enabled": False, "pushed": False}))
        assert "| Why | patch, as asked |" in text and "not pushed (push is off)" in text
        assert "<details>" not in text

    def test_the_first_release(self):
        auto = {"level": "patch", "since": None, "commits": [], "conventional": False, "ignored": []}
        assert "the first release" in summary.card("release", _payload(auto=auto))

    def test_untagged_releases_name_the_version_commit(self):
        auto = dict(_payload()["auto"], since="a" * 40, conventional=False)
        text = summary.card("release", _payload(auto=auto, tag={"enabled": False, "name": None}))
        assert "since `aaaaaaa` (none are Conventional Commits)" in text and "| Tag |" not in text

    def test_commit_subjects_cant_add_markup(self):
        auto = dict(_payload()["auto"], commits=[
            {"subject": "fix: <img src=x onerror=alert(1)> [link](http://x) | *bold* #1", "level": "patch"}])
        text = summary.card("release", _payload(auto=auto))
        assert "<img" not in text and "&lt;img" in text
        assert "\\[link\\](http://x) \\| \\*bold\\* \\#1" in text

    def test_nothing_to_release_lists_what_was_ignored(self):
        failure = Failure(7, "nothing_to_release", "Only commits that ignore_commits leaves out (1).",
                          details={"ignored": ["ci: store the image digest"]})
        text = summary.card("release", failure=failure)
        assert text.startswith("### bump2v: nothing to release")
        assert "<summary>1 ignored</summary>" in text and "ci: store the image digest" in text

    def test_a_stop_says_what_to_do(self):
        failure = Failure(6, "push_rejected", "The push was refused by a branch rule.",
                          hint="Add a bypass for the release bot.", reason="protected_branch")
        text = summary.card("release", failure=failure)
        assert text.startswith("### bump2v: stopped (`push_rejected`, exit code 6)")
        assert "**What to do:** Add a bypass for the release bot." in text

    def test_pull_request_mode(self):
        payload = _payload(mode="pull_request", new_version="1.4.1",
                           released={"tag": "v1.4.0", "version": "1.4.0", "previous_version": "1.3.2",
                                     "sha": "b" * 40},
                           pull_request={"branch": "bump2v/release-main", "base": "main", "version": "1.4.1",
                                         "sha": "c" * 40, "pushed": True, "number": 12,
                                         "url": "https://github.com/o/r/pull/12", "created": True,
                                         "host": "github"})
        text = summary.card("release", payload)
        assert text.startswith("### bump2v: tagged v1.4.0, proposed 1.4.1")
        assert "| Tag | `v1.4.0` |" in text and "[#12](https://github.com/o/r/pull/12)" in text
        assert "on `bump2v/release-main` into `main`" in text

    def test_a_pull_request_that_failed_after_the_tag_is_a_warning(self):
        payload = {"dry_run": False, "mode": "pull_request", "pull_request": None, "new_version": None,
                   "released": {"tag": "v1.4.0", "version": "1.4.0", "previous_version": None, "sha": None},
                   "warning": {"code": "pull_request_failed", "message": "GitHub refused it.",
                               "hint": "Allow Actions to create pull requests."}}
        text = summary.card("release", payload)
        assert text.startswith("### bump2v: tagged v1.4.0")
        assert "**Warning:** GitHub refused it." in text and "**What to do:** Allow Actions" in text


class TestWrite:
    def test_appends_to_the_job_summary(self, tmp_path, monkeypatch):
        path = tmp_path / "summary.md"
        path.write_text("earlier step\n", encoding="utf-8")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
        summary.write(_Out(), "### card\n")
        assert path.read_text(encoding="utf-8") == "earlier step\n### card\n\n"

    def test_without_a_job_summary_it_warns(self, monkeypatch):
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        out = _Out()
        summary.write(out, "### card\n")
        assert "GITHUB_STEP_SUMMARY is not set" in out.said[0]

    def test_a_summary_it_cant_write_is_only_a_warning(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "missing" / "summary.md"))
        out = _Out()
        summary.write(out, "### card\n")
        assert "couldn't write" in out.said[0]
