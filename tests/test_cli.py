import pytest
from bump2v.bumpversion.cli import _check_files_contain_version
from bump2v.bumpversion.exceptions import VersionNotFoundException
from bump2v.bumpversion.utils import ConfiguredFile
from bump2v.bumpversion.version_part import VersionConfig


@pytest.fixture
def semver_config():
    return VersionConfig(
        parse=r"(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)",
        serialize=["{major}.{minor}.{patch}"],
        search="{current_version}",
        replace="{new_version}",
    )


@pytest.fixture
def context():
    return {"current_version": "1.0.0"}


class TestCheckFilesContainVersion:
    def test_raises_when_version_missing(self, tmp_path, semver_config, context):
        f = tmp_path / "test.txt"
        f.write_text("no version here", encoding="utf-8")
        cf = ConfiguredFile(str(f), semver_config)
        version = semver_config.parse("1.0.0")

        with pytest.raises(VersionNotFoundException):
            _check_files_contain_version([cf], version, context)

    def test_ignore_missing_does_not_raise(self, tmp_path, semver_config, context):
        f = tmp_path / "test.txt"
        f.write_text("no version here", encoding="utf-8")
        cf = ConfiguredFile(str(f), semver_config)
        version = semver_config.parse("1.0.0")

        # Must not raise with ignore_missing=True
        _check_files_contain_version([cf], version, context, ignore_missing=True)

    def test_passes_when_version_present(self, tmp_path, semver_config, context):
        f = tmp_path / "test.txt"
        f.write_text("current version is 1.0.0 here", encoding="utf-8")
        cf = ConfiguredFile(str(f), semver_config)
        version = semver_config.parse("1.0.0")

        # Must not raise
        _check_files_contain_version([cf], version, context)

    def test_ignore_missing_still_passes_found_files(self, tmp_path, semver_config, context):
        found = tmp_path / "found.txt"
        found.write_text("version is 1.0.0", encoding="utf-8")
        missing = tmp_path / "missing.txt"
        missing.write_text("no version here", encoding="utf-8")

        cf_found = ConfiguredFile(str(found), semver_config)
        cf_missing = ConfiguredFile(str(missing), semver_config)
        version = semver_config.parse("1.0.0")

        # Mixed: one found, one missing — should not raise with ignore_missing=True
        _check_files_contain_version([cf_found, cf_missing], version, context, ignore_missing=True)

    def test_empty_file_list_is_noop(self, semver_config, context):
        version = semver_config.parse("1.0.0")
        _check_files_contain_version([], version, context)


# --- file edits: line endings, BOM, match count, no partial bumps ---

from bump2v.bumpversion import cli
from bump2v.bumpversion.utils import FileChange


def _bump(tmp_path, monkeypatch, config, files, *args):
    """Run the core in a directory without version control and return the files' bytes."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".bumpversion.cfg").write_bytes(config)
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    cli.main(["patch", *args])
    return {name: (tmp_path / name).read_bytes() for name in files}


CFG = b"[bumpversion]\ncurrent_version = 1.0.0\n\n[bumpversion:file:v.txt]\n"


class TestFileEdits:
    def test_crlf_file_keeps_crlf(self, tmp_path, monkeypatch):
        out = _bump(tmp_path, monkeypatch, CFG, {"v.txt": b"a\r\nversion 1.0.0\r\nb\r\n"})
        assert out["v.txt"] == b"a\r\nversion 1.0.1\r\nb\r\n"

    def test_mixed_line_endings_kept_per_line(self, tmp_path, monkeypatch):
        out = _bump(tmp_path, monkeypatch, CFG, {"v.txt": b"a\r\nversion 1.0.0\nb\r\n"})
        assert out["v.txt"] == b"a\r\nversion 1.0.1\nb\r\n"

    def test_bom_kept_and_line_start_search_matches(self, tmp_path, monkeypatch):
        cfg = CFG + b'search = __version__ = "{current_version}"\nreplace = __version__ = "{new_version}"\n'
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": b'\xef\xbb\xbf__version__ = "1.0.0"\n'})
        assert out["v.txt"] == b'\xef\xbb\xbf__version__ = "1.0.1"\n'

    def test_multiline_search_matches_crlf(self, tmp_path, monkeypatch):
        cfg = CFG + b"search = [app]\n  version = {current_version}\nreplace = [app]\n  version = {new_version}\n"
        data = b"[lib]\r\nversion = 1.0.0\r\n[app]\r\nversion = 1.0.0\r\n"
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": data})
        assert out["v.txt"] == b"[lib]\r\nversion = 1.0.0\r\n[app]\r\nversion = 1.0.1\r\n"

    def test_replace_all_is_the_default(self, tmp_path, monkeypatch):
        out = _bump(tmp_path, monkeypatch, CFG, {"v.txt": b"1.0.0\ndep==1.0.0\n"})
        assert out["v.txt"] == b"1.0.1\ndep==1.0.1\n"

    def test_replace_all_false_bumps_first_match_only(self, tmp_path, monkeypatch):
        cfg = CFG + b"replace_all = False\n"
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\ndep==1.0.0\n"})
        assert out["v.txt"] == b"1.0.1\ndep==1.0.0\n"

    def test_replace_all_false_as_global_default(self, tmp_path, monkeypatch):
        cfg = CFG.replace(b"current_version = 1.0.0\n", b"current_version = 1.0.0\nreplace_all = False\n")
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\ndep==1.0.0\n"})
        assert out["v.txt"] == b"1.0.1\ndep==1.0.0\n"

    def test_custom_search_never_falls_back_to_bare_version(self, tmp_path, monkeypatch):
        cfg = CFG + b'search = "version": "{current_version}"\nreplace = "version": "{new_version}"\n'
        data = b'{"name": "x", "dep": "1.0.0"}\n'
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": data}, "--ignore-missing-version")
        assert out["v.txt"] == data

    def test_config_with_bom_and_mixed_newlines(self, tmp_path, monkeypatch):
        cfg = b"\xef\xbb\xbf[bumpversion]\r\ncurrent_version = 1.0.0\n\n[bumpversion:file:v.txt]\r\n"
        _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\n"})
        written = (tmp_path / ".bumpversion.cfg").read_bytes()
        # Only the current_version line changes; the BOM and each line ending stay.
        assert written == cfg.replace(b"1.0.0", b"1.0.1")

    def test_failed_write_restores_files_already_written(self, tmp_path, monkeypatch):
        cfg = CFG + b"\n[bumpversion:file:w.txt]\n"
        original_write = FileChange.write

        def write(self):
            if self.path == "w.txt":
                raise OSError("disk full")
            original_write(self)

        monkeypatch.setattr(FileChange, "write", write)
        with pytest.raises(OSError):
            _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\n", "w.txt": b"1.0.0\n"})
        assert (tmp_path / "v.txt").read_bytes() == b"1.0.0\n"
        assert b"current_version = 1.0.0" in (tmp_path / ".bumpversion.cfg").read_bytes()


# --- TOML config ([tool.bumpversion], bump-my-version's format) ---

def _run_core(tmp_path, monkeypatch, files, *args):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    cli.main(list(args))
    return {name: (tmp_path / name).read_text(encoding="utf-8") for name in files}


PYPROJECT = '''[project]
name = "demo"
version = "1.0.0"  # keep this comment
dependencies = ["other==1.0.0"]

[tool.bumpversion]
# release settings
current_version = "1.0.0"
commit = false

[[tool.bumpversion.files]]
filename = "pyproject.toml"
search = 'version = "{current_version}"'
replace = 'version = "{new_version}"'

[[tool.bumpversion.files]]
filename = "src.py"
'''


class TestTomlConfig:
    def test_pyproject_is_config_and_bumped_file(self, tmp_path, monkeypatch):
        out = _run_core(tmp_path, monkeypatch,
                        {"pyproject.toml": PYPROJECT, "src.py": '__version__ = "1.0.0"\n'}, "minor")
        assert out["pyproject.toml"] == (
            PYPROJECT.replace('version = "1.0.0"  #', 'version = "1.1.0"  #')
            .replace('current_version = "1.0.0"', 'current_version = "1.1.0"')
        )
        assert '"other==1.0.0"' in out["pyproject.toml"]
        assert out["src.py"] == '__version__ = "1.1.0"\n'

    def test_bumpversion_toml_with_parts_and_serialize(self, tmp_path, monkeypatch):
        config = '''[tool.bumpversion]
current_version = "1.0.0-dev"
parse = "(?P<major>\\\\d+)\\\\.(?P<minor>\\\\d+)\\\\.(?P<patch>\\\\d+)(-(?P<release>\\\\w+))?"
serialize = ["{major}.{minor}.{patch}-{release}", "{major}.{minor}.{patch}"]

[tool.bumpversion.parts.release]
optional_value = "final"
values = ["dev", "final"]

[[tool.bumpversion.files]]
filename = "VERSION"
'''
        out = _run_core(tmp_path, monkeypatch,
                        {".bumpversion.toml": config, "VERSION": "1.0.0-dev\n"}, "release")
        assert out["VERSION"] == "1.0.0\n"
        assert 'current_version = "1.0.0"' in out[".bumpversion.toml"]

    def test_same_file_listed_twice_with_different_searches(self, tmp_path, monkeypatch):
        config = '''[tool.bumpversion]
current_version = "1.0.0"

[[tool.bumpversion.files]]
filename = "app.json"
search = '"version": "{current_version}"'
replace = '"version": "{new_version}"'

[[tool.bumpversion.files]]
filename = "app.json"
search = '"runtimeVersion": "{current_version}"'
replace = '"runtimeVersion": "{new_version}"'
'''
        app = '{"version": "1.0.0", "runtimeVersion": "1.0.0", "sdk": "1.0.0"}\n'
        out = _run_core(tmp_path, monkeypatch, {".bumpversion.toml": config, "app.json": app}, "patch")
        assert out["app.json"] == '{"version": "1.0.1", "runtimeVersion": "1.0.1", "sdk": "1.0.0"}\n'

    def test_unsupported_option_is_ignored_with_a_warning(self, tmp_path, monkeypatch, caplog):
        config = '[tool.bumpversion]\ncurrent_version = "1.0.0"\nsetup_hooks = ["echo hi"]\n\n' \
                 '[[tool.bumpversion.files]]\nfilename = "VERSION"\nregex = true\n'
        out = _run_core(tmp_path, monkeypatch, {".bumpversion.toml": config, "VERSION": "1.0.0\n"}, "patch")
        assert out["VERSION"] == "1.0.1\n"
        assert "setup_hooks" in caplog.text and "regex" in caplog.text


class TestConfigDiscovery:
    def test_order(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        assert cli._determine_config_file(None) == ".bumpversion.cfg"
        (tmp_path / "setup.cfg").write_text("[metadata]\n", encoding="utf-8")
        assert cli._determine_config_file(None) == "setup.cfg"
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
        assert cli._determine_config_file(None) == "setup.cfg"
        (tmp_path / "pyproject.toml").write_text('[tool.bumpversion]\ncurrent_version = "1.0.0"\n', encoding="utf-8")
        assert cli._determine_config_file(None) == "pyproject.toml"
        (tmp_path / ".bumpversion.toml").write_text("", encoding="utf-8")
        assert cli._determine_config_file(None) == ".bumpversion.toml"
        (tmp_path / ".bumpversion.cfg").write_text("", encoding="utf-8")
        assert cli._determine_config_file(None) == ".bumpversion.cfg"
        monkeypatch.setenv("BUMP2V_CONFIG", "custom.cfg")
        assert cli._determine_config_file(None) == "custom.cfg"
        assert cli._determine_config_file("explicit.cfg") == "explicit.cfg"


class TestSameFileTwice:
    def test_ini_file_sections_with_suffix_both_apply(self, tmp_path, monkeypatch):
        cfg = (b'[bumpversion]\ncurrent_version = 1.0.0\n\n'
               b'[bumpversion:file:app.json]\nsearch = "version": "{current_version}"\nreplace = "version": "{new_version}"\n\n'
               b'[bumpversion:file(2):app.json]\nsearch = "runtimeVersion": "{current_version}"\n'
               b'replace = "runtimeVersion": "{new_version}"\n')
        out = _bump(tmp_path, monkeypatch, cfg,
                    {"app.json": b'{"version": "1.0.0", "runtimeVersion": "1.0.0", "sdk": "1.0.0"}\n'})
        assert out["app.json"] == b'{"version": "1.0.1", "runtimeVersion": "1.0.1", "sdk": "1.0.0"}\n'


# --- upstream bugs verified in docs/research/06 (B1, B2, B4, B7) ---

from bump2v.bumpversion.exceptions import UsageException


class TestVersionInsideALongerOne:
    """B1, c4urself/bump2version#71: 1.0.0 is not a match inside 11.0.0 or 1.0.01."""

    def test_longer_versions_are_left_alone(self, tmp_path, monkeypatch):
        data = b"1.0.0\nlib 11.0.0\nother 1.0.01\nfour 0.1.0.0\n"
        out = _bump(tmp_path, monkeypatch, CFG, {"v.txt": data})
        assert out["v.txt"] == b"1.0.1\nlib 11.0.0\nother 1.0.01\nfour 0.1.0.0\n"

    def test_a_four_part_form_still_matches(self, tmp_path, monkeypatch):
        out = _bump(tmp_path, monkeypatch, CFG, {"v.txt": b'[assembly: AssemblyVersion("1.0.0.0")]\n'})
        assert out["v.txt"] == b'[assembly: AssemblyVersion("1.0.1.0")]\n'

    def test_a_custom_search_ending_in_the_version_is_bounded_too(self, tmp_path, monkeypatch):
        cfg = CFG + b"search = version: {current_version}\nreplace = version: {new_version}\n"
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"version: 1.0.0\nversion: 1.0.00\n"})
        assert out["v.txt"] == b"version: 1.0.1\nversion: 1.0.00\n"

    def test_a_file_with_only_a_longer_version_is_not_found(self, tmp_path, monkeypatch):
        with pytest.raises(VersionNotFoundException):
            _bump(tmp_path, monkeypatch, CFG, {"v.txt": b"lib 11.0.0\n"})
        assert (tmp_path / "v.txt").read_bytes() == b"lib 11.0.0\n"


INI_WITH_EVERYTHING = (
    b"# Release settings: keep this comment\n"
    b"[bumpversion]\n"
    b"current_version = 1.0.0\n"
    b"; and this one\n"
    b"commit = False\n"
    b"serialize =\n"
    b"    {major}.{minor}.{patch}\n"
    b"    {major}.{minor}\n"
    b"\n"
    b"[bumpversion:file:v.txt]\n"
    b"search =   version: {current_version}\n"
    b"replace =   version: {new_version}\n"
)


class TestConfigLineEdit:
    """B2, c4urself/bump2version#185: a bump changes only the current_version line."""

    def test_comments_multiline_values_and_spacing_are_kept(self, tmp_path, monkeypatch):
        _bump(tmp_path, monkeypatch, INI_WITH_EVERYTHING, {"v.txt": b"version: 1.0.0\n"})
        written = (tmp_path / ".bumpversion.cfg").read_bytes()
        assert written == INI_WITH_EVERYTHING.replace(b"current_version = 1.0.0",
                                                      b"current_version = 1.0.1")

    def test_delimiter_and_spacing_of_the_line_are_kept(self, tmp_path, monkeypatch):
        cfg = CFG.replace(b"current_version = 1.0.0", b"current_version:1.0.0")
        _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\n"})
        assert (tmp_path / ".bumpversion.cfg").read_bytes() == cfg.replace(b"1.0.0", b"1.0.1")

    def test_a_missing_line_is_added_under_the_section(self, tmp_path, monkeypatch):
        cfg = b"# top\n[bumpversion]\ncommit = False\n\n[bumpversion:file:v.txt]\n"
        _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\n"}, "--current-version", "1.0.0")
        assert (tmp_path / ".bumpversion.cfg").read_bytes() == (
            b"# top\n[bumpversion]\ncurrent_version = 1.0.1\ncommit = False\n\n"
            b"[bumpversion:file:v.txt]\n")

    def test_setup_cfg_as_config_and_bumped_file(self, tmp_path, monkeypatch):
        setup_cfg = (
            "[metadata]\nname = demo\nversion=1.0.0\n\n"
            "[bumpversion]\ncurrent_version = 1.0.0\n\n"
            "[bumpversion:file:setup.cfg]\nsearch = version={current_version}\n"
            "replace = version={new_version}\n"
        )
        out = _run_core(tmp_path, monkeypatch, {"setup.cfg": setup_cfg}, "patch")
        assert out["setup.cfg"] == setup_cfg.replace("1.0.0", "1.0.1")

    def test_only_current_version_differs_or_the_edit_is_not_used(self):
        text = "[bumpversion]\ncurrent_version = 1.0.0\n"
        assert cli._ini_set_current_version(text, "1.0.1", cli.RawConfigParser) == \
            "[bumpversion]\ncurrent_version = 1.0.1\n"
        # A current_version line in another section is not the one to change.
        other = "[other]\ncurrent_version = 9\n[bumpversion]\ncommit = False\n"
        assert cli._ini_set_current_version(other, "1.0.1", cli.RawConfigParser) == \
            "[other]\ncurrent_version = 9\n[bumpversion]\ncurrent_version = 1.0.1\ncommit = False\n"


class TestPartArguments:
    """B4 (#195) and B7 (#22): an unknown part fails early; --new-version needs no part."""

    def test_unknown_part_is_refused_before_anything_is_written(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".bumpversion.cfg").write_bytes(CFG)
        (tmp_path / "v.txt").write_bytes(b"1.0.0\n")
        with pytest.raises(UsageException) as raised:
            cli.main(["pach"])
        assert raised.value.code == "unknown_part"
        assert "major, minor, patch" in raised.value.hint
        assert (tmp_path / "v.txt").read_bytes() == b"1.0.0\n"

    def test_new_version_without_a_part(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".bumpversion.cfg").write_bytes(CFG)
        (tmp_path / "v.txt").write_bytes(b"1.0.0\n")
        cli.main(["--new-version", "2.0.0"])
        assert (tmp_path / "v.txt").read_bytes() == b"2.0.0\n"
        cli.main(["--new-version=2.1.0"])
        assert (tmp_path / "v.txt").read_bytes() == b"2.1.0\n"

    def test_no_part_and_no_new_version(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".bumpversion.cfg").write_bytes(CFG)
        (tmp_path / "v.txt").write_bytes(b"1.0.0\n")
        with pytest.raises(UsageException) as raised:
            cli.main(["--dry-run"])
        assert raised.value.code == "missing_part"


# --- T-035: multi-line search/replace kept as written (B3), Keep a Changelog target ---

class TestMultilineValues:
    """B3, c4urself/bump2version#235 and #199."""

    def test_keep_a_changelog_recipe_with_a_heading_line(self, tmp_path, monkeypatch):
        cfg = (b"[bumpversion]\ncurrent_version = 1.0.0\n\n[bumpversion:file:CHANGELOG.md]\n"
               b"search = ## [Unreleased]\nreplace = ## [Unreleased]\n    \n"
               b"    ## [{new_version}]\n")
        out = _bump(tmp_path, monkeypatch, cfg, {"CHANGELOG.md": b"# Log\n\n## [Unreleased]\n\n- x\n"})
        assert out["CHANGELOG.md"] == b"# Log\n\n## [Unreleased]\n\n## [1.0.1]\n\n- x\n"

    def test_indentation_beyond_the_first_line_is_kept(self, tmp_path, monkeypatch):
        cfg = (b"[bumpversion]\ncurrent_version = 1.0.0\n\n[bumpversion:file:values.yaml]\n"
               b"search =\n  image:\n    tag: {current_version}\nreplace =\n  image:\n    tag: {new_version}\n")
        data = b"other:\n  tag: 1.0.0\nimage:\n  tag: 1.0.0\n"
        out = _bump(tmp_path, monkeypatch, cfg, {"values.yaml": data})
        assert out["values.yaml"] == b"other:\n  tag: 1.0.0\nimage:\n  tag: 1.0.1\n"

    def test_comment_lines_elsewhere_are_still_comments(self, tmp_path, monkeypatch):
        cfg = (b"[bumpversion]\ncurrent_version = 1.0.0\n# a comment\nserialize =\n"
               b"    {major}.{minor}.{patch}\n    # not a format\n\n[bumpversion:file:v.txt]\n")
        out = _bump(tmp_path, monkeypatch, cfg, {"v.txt": b"1.0.0\n"})
        assert out["v.txt"] == b"1.0.1\n"


CHANGELOG = """# Changelog

## [Unreleased]

### Added
- A new thing.

## [1.0.0] - 2026-11-01

[Unreleased]: https://github.com/o/r/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/o/r/releases/tag/v1.0.0
"""


class TestKeepAChangelog:
    def _run(self, tmp_path, monkeypatch, changelog, section=b"changelog = keepachangelog\n"):
        cfg = b"[bumpversion]\ncurrent_version = 1.0.0\n\n[bumpversion:file:CHANGELOG.md]\n" + section
        return _bump(tmp_path, monkeypatch, cfg, {"CHANGELOG.md": changelog.encode()})

    def test_release_heading_and_compare_links(self, tmp_path, monkeypatch):
        monkeypatch.setitem(cli.time_context, "now", __import__("datetime").datetime(2026, 12, 29))
        out = self._run(tmp_path, monkeypatch, CHANGELOG)["CHANGELOG.md"].decode()
        assert "## [Unreleased]\n\n## [1.0.1] - 2026-12-29\n\n### Added\n- A new thing." in out
        assert ("[Unreleased]: https://github.com/o/r/compare/v1.0.1...HEAD\n"
                "[1.0.1]: https://github.com/o/r/compare/v1.0.0...v1.0.1\n"
                "[1.0.0]: https://github.com/o/r/releases/tag/v1.0.0\n") in out

    def test_crlf_changelog_stays_crlf(self, tmp_path, monkeypatch):
        out = self._run(tmp_path, monkeypatch, CHANGELOG.replace("\n", "\r\n"))["CHANGELOG.md"]
        assert b"\n" not in out.replace(b"\r\n", b"")
        assert b"## [1.0.1] - " in out

    def test_no_unreleased_heading_is_not_found(self, tmp_path, monkeypatch):
        with pytest.raises(VersionNotFoundException):
            self._run(tmp_path, monkeypatch, "# Changelog\n\n## [1.0.0]\n")

    def test_unknown_format_is_an_error(self, tmp_path, monkeypatch):
        with pytest.raises(ValueError, match="keepachangelog"):
            self._run(tmp_path, monkeypatch, CHANGELOG, b"changelog = towncrier\n")

    def test_toml_config(self, tmp_path, monkeypatch):
        pyproject = ('[tool.bumpversion]\ncurrent_version = "1.0.0"\n\n'
                     '[[tool.bumpversion.files]]\nfilename = "CHANGELOG.md"\nchangelog = "keepachangelog"\n')
        out = _run_core(tmp_path, monkeypatch,
                        {"pyproject.toml": pyproject, "CHANGELOG.md": CHANGELOG}, "patch")
        assert "## [Unreleased]\n\n## [1.0.1] - " in out["CHANGELOG.md"]
        assert "## [1.0.0] - 2026-11-01" in out["CHANGELOG.md"]  # the old release stays
        assert 'current_version = "1.0.1"' in out["pyproject.toml"]
