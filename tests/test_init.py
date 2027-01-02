import json
import sys


from bump2v import __main__ as bump2v_main
from bump2v import init as setup
from bump2v.bumpversion import cli


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _init(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["bump2v", "init", *args, "--json"])
    code = 0
    try:
        bump2v_main.main()
    except SystemExit as e:
        code = e.code
    return code, json.loads(capsys.readouterr().out)


class TestDetect:
    def test_finds_each_kind_of_source(self, tmp_path):
        _write(tmp_path, {
            "package.json": '{"name": "x", "version": "1.2.3", "dependencies": {"y": "1.2.3"}}',
            "Cargo.toml": '[package]\nname = "x"\nversion = "1.2.3"\n\n[dependencies]\nz = { version = "1.2.3" }\n',
            "Chart.yaml": 'apiVersion: v2\nversion: "1.2.3"\nappVersion: "1.2.3"\n',
            "pkg/__init__.py": "__version__ = '1.2.3'\n",
            "VERSION": "1.2.3\n",
        })
        found = {s.path: s for s in setup.detect(str(tmp_path))}
        assert found["package.json"].search == '"version": "{current_version}"'
        assert found["Cargo.toml"].search == 'version = "{current_version}"'
        assert not found["Cargo.toml"].replace_all
        assert found["Chart.yaml"].search == 'version: "{current_version}"'
        assert found["pkg/__init__.py"].search == "__version__ = '{current_version}'"
        assert found["VERSION"].search == "{current_version}"

    def test_dynamic_pyproject_version_is_not_edited(self, tmp_path):
        _write(tmp_path, {"pyproject.toml": '[project]\nname = "x"\ndynamic = ["version"]\n'})
        (source,) = setup.detect(str(tmp_path))
        assert source.version is None and "dynamic" in source.note

    def test_a_dynamic_version_read_from_a_file_points_at_that_file(self, tmp_path):
        _write(tmp_path, {
            "pyproject.toml": '[project]\nname = "x"\ndynamic = ["version"]\n\n'
                              '[tool.setuptools.dynamic]\nversion = {file = "VERSION"}\n',
            "VERSION": "0.2.0\n",
            # a fallback for when the package isn't installed: a placeholder, not the version
            "src/x/__init__.py": 'try:\n    __version__ = read()\nexcept OSError:\n    __version__ = "0.0.0"\n',
        })
        sources = setup.detect(str(tmp_path))
        by_path = {s.path: s for s in sources}
        assert "read from VERSION" in by_path["pyproject.toml"].note
        assert by_path["VERSION"].authoritative
        version, used, skipped = setup.choose(sources)
        assert version == "0.2.0" and [s.path for s in used] == ["VERSION"]
        assert "src/x/__init__.py" in [s.path for s in skipped]

    def test_a_dynamic_version_from_an_attribute_or_git_is_only_noted(self, tmp_path):
        _write(tmp_path, {"pyproject.toml": '[project]\nname = "x"\ndynamic = ["version"]\n\n'
                                            '[tool.setuptools.dynamic]\nversion = {attr = "x.__version__"}\n'})
        (source,) = setup.detect(str(tmp_path))
        assert source.version is None and "x.__version__" in source.note and not source.reads

    def test_hatch_version_path_is_the_file_to_edit(self, tmp_path):
        _write(tmp_path, {
            "pyproject.toml": '[project]\nname = "x"\ndynamic = ["version"]\n\n'
                              '[tool.hatch.version]\npath = "src/x/__about__.py"\n',
            "src/x/__about__.py": '__version__ = "3.1.0"\n',
            "src/x/__init__.py": '__version__ = "0.0.0"\n',
        })
        version, used, _ = setup.choose(setup.detect(str(tmp_path)))
        assert version == "3.1.0" and [s.path for s in used] == ["src/x/__about__.py"]

    def test_expo_app_json(self, tmp_path):
        _write(tmp_path, {"app.json": '{"expo": {"name": "a", "version": "2.0.0", "runtimeVersion": "2.0.0"}}'})
        (source,) = setup.detect(str(tmp_path))
        assert source.version == "2.0.0" and source.search == '"version": "{current_version}"'

    def test_choose_takes_the_most_common_version(self, tmp_path):
        _write(tmp_path, {"package.json": '{"version": "1.0.0"}', "VERSION": "1.0.1\n",
                          "pkg/__init__.py": '__version__ = "1.0.1"\n'})
        version, used, skipped = setup.choose(setup.detect(str(tmp_path)))
        assert version == "1.0.1"
        assert [s.path for s in skipped] == ["package.json"]


class TestInitCommand:
    def test_generated_config_bumps_only_the_project_version(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        pyproject = '[project]\nname = "x"\nversion = "1.0.0"\ndependencies = ["dep==1.0.0"]\n'
        _write(tmp_path, {"pyproject.toml": pyproject, "x/__init__.py": '__version__ = "1.0.0"\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["created"] and result["current_version"] == "1.0.0"
        cli.main(["minor"])
        assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == pyproject.replace(
            'version = "1.0.0"', 'version = "1.1.0"', 1)
        assert (tmp_path / "x/__init__.py").read_text(encoding="utf-8") == '__version__ = "1.1.0"\n'

    def test_a_version_file_the_build_reads_is_what_gets_bumped(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        init_py = 'try:\n    __version__ = read()\nexcept OSError:\n    __version__ = "0.0.0"\n'
        _write(tmp_path, {
            "pyproject.toml": '[project]\nname = "x"\ndynamic = ["version"]\n\n'
                              '[tool.setuptools.dynamic]\nversion = {file = "VERSION"}\n',
            "VERSION": "0.2.0\n", "src/x/__init__.py": init_py,
        })
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["created"] and result["current_version"] == "0.2.0"
        cli.main(["patch"])
        assert (tmp_path / "VERSION").read_text(encoding="utf-8") == "0.2.1\n"
        assert (tmp_path / "src/x/__init__.py").read_text(encoding="utf-8") == init_py

    def test_existing_config_is_left_alone(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {".bumpversion.cfg": "[bumpversion]\ncurrent_version = 9.9.9\n", "VERSION": "1.0.0\n"})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and not result["created"]
        assert (tmp_path / ".bumpversion.cfg").read_text(encoding="utf-8") == "[bumpversion]\ncurrent_version = 9.9.9\n"

    def test_nothing_to_manage_exits_4(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        code, result = _init(monkeypatch, capsys)
        assert code == 4 and result["error"]["code"] == "nothing_detected"
        assert not (tmp_path / ".bumpversion.cfg").exists()

    def test_agents_section_goes_to_claude_md_when_present(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"VERSION": "1.0.0\n", "CLAUDE.md": "# Project\n"})
        code, result = _init(monkeypatch, capsys, "--agents")
        assert result["agents"] == {"file": "CLAUDE.md", "added": True}
        text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
        assert text.startswith("# Project\n\n## Releasing") and "bump2v release auto" in text
        assert not (tmp_path / "AGENTS.md").exists()
        code, result = _init(monkeypatch, capsys, "--agents")
        assert result["agents"]["added"] is False
        assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == text

    def test_agents_section_creates_agents_md_otherwise(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"VERSION": "1.0.0\n"})
        _init(monkeypatch, capsys, "--agents")
        assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8").startswith("## Releasing")

    def test_unknown_argument_is_a_usage_error(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        code, result = _init(monkeypatch, capsys, "--force")
        assert code == 2


def test_init_adds_a_keep_a_changelog_file(tmp_path, monkeypatch):
    from bump2v import init as setup
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n", encoding="utf-8")
    (tmp_path / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    assert setup.detect_changelog(str(tmp_path)) == "CHANGELOG.md"
    config = setup.render_config("1.0.0", setup.detect(str(tmp_path)), "CHANGELOG.md")
    assert "[bumpversion:file:CHANGELOG.md]\nchangelog = keepachangelog\n" in config
    (tmp_path / "CHANGELOG.md").write_text("# Changes\n\n1.0.0: first\n", encoding="utf-8")
    assert setup.detect_changelog(str(tmp_path)) is None


def test_a_new_config_has_repair_on(tmp_path):
    # Existing configs are never rewritten, so only new projects get it.
    (tmp_path / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    config = setup.render_config("1.0.0", setup.detect(str(tmp_path)))
    assert "\nrepair = True\n" in config


# --- the whole repository: several parts, one product version ---

import subprocess

import pytest


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


def _cli(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["bump2v", *args])
    code = 0
    try:
        bump2v_main.main()
    except SystemExit as e:
        code = e.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


PACKAGE = '{\n  "name": "web",\n  "version": "%s",\n  "dependencies": {"react": "^19.0.0"},\n  "devDependencies": {"typescript": "^5.6.0"}\n}\n'
PYPROJECT = '[project]\nname = "api"\nversion = "%s"\ndependencies = ["fastapi>=0.115", "pydantic==%s"]\n'
CARGO = '[package]\nname = "cli"\nversion = "%s"\n\n[dependencies]\nserde = { version = "%s" }\n'


@pytest.fixture
def polyglot(tmp_path, monkeypatch):
    """A React + TypeScript frontend, a FastAPI backend and a Rust tool, all at 2.3.0, in
    git, with a test fixture and dependencies pinned at the same number as decoys."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    _write(tmp_path, {
        ".gitignore": ".gitconfig\nnode_modules/\n",
        "frontend/package.json": PACKAGE % "2.3.0",
        "frontend/tsconfig.json": "{}\n",
        "backend/pyproject.toml": PYPROJECT % ("2.3.0", "2.3.0"),
        "backend/app/__init__.py": '__version__ = "2.3.0"\n',
        "tools/cli/Cargo.toml": CARGO % ("2.3.0", "2.3.0"),
        "tests/fixtures/app/package.json": '{"name": "fixture", "version": "2.3.0"}\n',
        "frontend/node_modules/react/package.json": '{"name": "react", "version": "2.3.0"}\n',
    })
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.name", "T")
    _git(tmp_path, "config", "user.email", "t@example.com")
    return tmp_path


class TestWholeRepository:
    def test_every_part_shares_the_main_version(self, polyglot, monkeypatch, capsys):
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["current_version"] == "2.3.0"
        assert result["main"] == "frontend/package.json"
        assert [f["path"] for f in result["files"]] == [
            "frontend/package.json", "backend/pyproject.toml", "backend/app/__init__.py", "tools/cli/Cargo.toml"]
        labels = {p["path"]: p["labels"] for p in result["parts"]}
        assert labels["frontend"] == ["React + TypeScript"] and labels["backend"] == ["FastAPI"]
        assert labels["tools/cli"] == ["Rust"]
        skipped = {s["path"]: s["note"] for s in result["skipped"]}
        assert "tests folder" in skipped["tests/fixtures/app/package.json"]
        assert not any("node_modules" in p for p in skipped)

    def test_a_bump_changes_one_line_in_each_file(self, polyglot, monkeypatch, capsys):
        assert _init(monkeypatch, capsys)[0] == 0
        cli.main(["minor", "--no-commit", "--no-tag"])
        assert (polyglot / "frontend/package.json").read_text(encoding="utf-8") == PACKAGE % "2.4.0"
        assert (polyglot / "backend/pyproject.toml").read_text(encoding="utf-8") == PYPROJECT % ("2.4.0", "2.3.0")
        assert (polyglot / "backend/app/__init__.py").read_text(encoding="utf-8") == '__version__ = "2.4.0"\n'
        assert (polyglot / "tools/cli/Cargo.toml").read_text(encoding="utf-8") == CARGO % ("2.4.0", "2.3.0")
        assert (polyglot / "tests/fixtures/app/package.json").read_text(encoding="utf-8").count("2.3.0") == 1

    def test_a_placeholder_app_version_isnt_the_main_one(self, polyglot, monkeypatch, capsys):
        # A new Vite app is at 0.0.0: the backend's real version wins.
        _write(polyglot, {"frontend/package.json": PACKAGE % "0.0.0"})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["main"] == "backend/pyproject.toml" and result["current_version"] == "2.3.0"
        assert "frontend/package.json" not in [f["path"] for f in result["files"]]
        assert (polyglot / "frontend/package.json").read_text(encoding="utf-8") == PACKAGE % "0.0.0"   # untouched

    def test_align_brings_every_part_to_the_highest_version(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {"frontend/package.json": PACKAGE % "0.0.0",
                          "tools/cli/Cargo.toml": CARGO % ("2.5.0", "2.3.0")})
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and result["current_version"] == "2.5.0"
        assert (polyglot / "frontend/package.json").read_text(encoding="utf-8") == PACKAGE % "2.5.0"
        assert (polyglot / "backend/pyproject.toml").read_text(encoding="utf-8") == PYPROJECT % ("2.5.0", "2.3.0")
        assert (polyglot / "tools/cli/Cargo.toml").read_text(encoding="utf-8") == CARGO % ("2.5.0", "2.3.0")
        code, out, _ = _cli(monkeypatch, capsys, "check")
        assert code == 0 and out.count("ok ") == 4

    def test_main_can_be_chosen(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {"tools/cli/Cargo.toml": CARGO % ("1.4.0", "1.4.0")})
        code, result = _init(monkeypatch, capsys, "--main", "tools/cli/Cargo.toml")
        assert code == 0 and result["current_version"] == "1.4.0" and result["main"] == "tools/cli/Cargo.toml"
        (polyglot / ".bumpversion.cfg").unlink()
        code, result = _init(monkeypatch, capsys, "--main=nope/package.json")
        assert code == 2 and not (polyglot / ".bumpversion.cfg").exists()

    def test_an_existing_config_gets_a_report_then_align_adds_the_rest(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {".bumpversion.cfg": "[bumpversion]\ncurrent_version = 2.3.0\n\n"
                                              "[bumpversion:file:backend/app/__init__.py]\n"})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and not result["created"]
        missing = {m["path"]: m for m in result["missing"]}
        assert sorted(missing) == ["backend/pyproject.toml", "frontend/package.json", "tools/cli/Cargo.toml"]
        assert missing["frontend/package.json"]["section"] == (
            '[bumpversion:file:frontend/package.json]\nsearch = "version": "{current_version}"\n'
            'replace = "version": "{new_version}"')
        assert "frontend/package.json" not in (polyglot / ".bumpversion.cfg").read_text(encoding="utf-8")
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and len(result["added"]) == 3
        assert _cli(monkeypatch, capsys, "check")[0] == 0
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["missing"] == []

    def test_a_toml_config_gets_toml_entries(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {".bumpversion.toml": '[tool.bumpversion]\ncurrent_version = "2.3.0"\n\n'
                                               '[[tool.bumpversion.files]]\nfilename = "backend/app/__init__.py"\n'})
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and len(result["added"]) == 3
        assert "[[tool.bumpversion.files]]\nfilename = 'frontend/package.json'" in (
            polyglot / ".bumpversion.toml").read_text(encoding="utf-8")
        assert _cli(monkeypatch, capsys, "check")[0] == 0

    def test_a_newer_release_tag_raises_the_version(self, polyglot, monkeypatch, capsys):
        _git(polyglot, "add", "-A")
        _git(polyglot, "commit", "-q", "-m", "init")
        _git(polyglot, "tag", "v3.0.0")
        code, out, err = _cli(monkeypatch, capsys, "init")
        assert code == 0 and "v3.0.0 is tagged on this branch, above 2.3.0" in err
        assert "bump2v init --align would set 3.0.0 in every part (v3.0.0 is tagged on this branch):" in err
        assert "  tools/cli/Cargo.toml           2.3.0 → 3.0.0" in err
        # An existing config's current_version is never raised: that's a release's job.
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and result["current_version"] == "2.3.0" and result["aligned"] == []
        (polyglot / ".bumpversion.cfg").unlink()
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and result["current_version"] == "3.0.0"
        assert (polyglot / "tools/cli/Cargo.toml").read_text(encoding="utf-8") == CARGO % ("3.0.0", "2.3.0")
        assert _cli(monkeypatch, capsys, "check")[0] == 0

    def test_another_release_tool_blocks_align(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {".changeset/config.json": "{}\n", "tools/cli/Cargo.toml": CARGO % ("1.4.0", "1.4.0")})
        code, out, err = _cli(monkeypatch, capsys, "init")
        assert code == 0 and "changesets (.changeset/config.json) also sets versions here" in err
        (polyglot / ".bumpversion.cfg").unlink()
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 2 and result["error"]["code"] == "align_refused"
        assert not (polyglot / ".bumpversion.cfg").exists()
        assert (polyglot / "tools/cli/Cargo.toml").read_text(encoding="utf-8") == CARGO % ("1.4.0", "1.4.0")

    def test_workspace_packages_with_versions_of_their_own_are_left_out(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"package.json": '{"name": "root", "private": true, "workspaces": ["packages/*"]}\n',
                          "packages/a/package.json": '{"name": "a", "version": "1.2.0"}\n',
                          "packages/b/package.json": '{"name": "b", "version": "3.4.0"}\n',
                          "scripts/package.json": '{"name": "scripts", "version": "9.9.9"}\n'})
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 4 and result["error"]["code"] == "separately_versioned"
        assert "packages/* (1.2.0 to 3.4.0)" in result["error"]["message"]
        assert not (tmp_path / ".bumpversion.cfg").exists()
        assert "1.2.0" in (tmp_path / "packages/a/package.json").read_text(encoding="utf-8")   # untouched
        code, result = _init(monkeypatch, capsys, "--main", "packages/b/package.json")
        assert code == 0 and result["current_version"] == "3.4.0"
        assert [f["path"] for f in result["files"]] == ["packages/b/package.json"]

    def test_sibling_packages_with_versions_of_their_own_are_left_out(self, polyglot, monkeypatch, capsys):
        # Like a folder of separately released services: npm's default 1.0.0 in most of
        # them doesn't make them one product.
        _write(polyglot, {"servers/a/package.json": '{"version": "1.0.0"}\n',
                          "servers/b/package.json": '{"version": "1.1.0"}\n',
                          "servers/c/package.json": '{"version": "2.0.0"}\n'})
        _write(polyglot, {"servers/a/helper/package.json": '{"version": "2.3.0"}\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 4 and result["error"]["code"] == "separately_versioned"   # no root version: which is it?
        assert not (polyglot / ".bumpversion.cfg").exists()
        code, out, err = _cli(monkeypatch, capsys, "init", "--main", "frontend/package.json")
        assert code == 0 and "skipped servers/* (3 folders): each keeps a version of its own (1.0.0 to 2.0.0)" in err
        config = (polyglot / ".bumpversion.cfg").read_text(encoding="utf-8")
        assert "frontend/package.json" in config and "backend/pyproject.toml" in config and "servers/" not in config
        (polyglot / ".bumpversion.cfg").unlink()
        _write(polyglot, {"VERSION": "2.3.0\n"})                                  # a root version: it's the product
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["main"] == "VERSION" and "frontend/package.json" in [f["path"] for f in result["files"]]

    def test_sibling_packages_at_one_version_are_one_product(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {"apps/a/package.json": '{"version": "2.3.0"}\n',
                          "apps/b/package.json": '{"version": "2.3.0"}\n',
                          "apps/c/package.json": '{"version": "2.3.0"}\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and {"apps/a/package.json", "apps/c/package.json"} <= {f["path"] for f in result["files"]}

    def test_among_apps_the_version_most_parts_share_is_the_main_one(self, polyglot, monkeypatch, capsys):
        app = '{"version": "%s", "dependencies": {"react": "19"}}\n'
        _write(polyglot, {"frontend/package.json": app % "1.0.0", "web/a/package.json": app % "0.1.0",
                          "web/b/package.json": app % "0.1.0", "web/c/package.json": app % "0.1.0"})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["current_version"] == "0.1.0" and result["main"] == "web/a/package.json"

    def test_a_part_without_a_version_is_reported(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"VERSION": "1.0.0\n", "api/requirements.txt": "fastapi\nuvicorn\n",
                          "svc/go.mod": "module example.com/svc\n"})
        code, out, err = _cli(monkeypatch, capsys, "init")
        assert code == 0
        assert "api: no version file, so nothing to bump there" in err
        assert "svc: Go modules are versioned by their git tags" in err

    def test_a_root_only_project_gets_the_same_config_as_before(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"package.json": '{"version": "1.0.0"}', "VERSION": "1.0.1\n",
                          "pkg/__init__.py": '__version__ = "1.0.1"\n'})
        expected = setup.render_config(*setup.choose(setup.detect(str(tmp_path)))[:2])
        assert _init(monkeypatch, capsys)[0] == 0
        assert (tmp_path / ".bumpversion.cfg").read_text(encoding="utf-8") == expected

    def test_crlf_and_a_bom_survive_align(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        (tmp_path / "app").mkdir()
        (tmp_path / "VERSION").write_bytes(b"2.0.0\n")
        (tmp_path / "app/package.json").write_bytes(b'\xef\xbb\xbf{\r\n  "version": "1.0.0"\r\n}\r\n')
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and result["current_version"] == "2.0.0"
        assert (tmp_path / "app/package.json").read_bytes() == b'\xef\xbb\xbf{\r\n  "version": "2.0.0"\r\n}\r\n'

    def test_a_file_found_deep_by_the_root_patterns_doesnt_outrank_the_app(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {"backend/app/appInfo.py": '__version__ = "1.9.0"\n',
                          "frontend/package-lock.json": '{"name": "web", "version": "2.3.0"}\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["main"] == "frontend/package.json" and result["current_version"] == "2.3.0"
        assert result["lockfiles"] == ["frontend/package-lock.json"]

    def test_a_python_project_with_its_version_two_folders_down_is_as_before(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"requirements.txt": "fastapi\n", "app/core/appInfo.py": '__version__ = "1.2.0"\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["main"] == "app/core/appInfo.py" and result["current_version"] == "1.2.0"

    def test_one_part_behind_its_siblings_is_still_a_part(self, polyglot, monkeypatch, capsys):
        # apps/a and apps/b share 2.3.0 and apps/c is behind: one product, and --align brings
        # apps/c up. Versions alone can't tell this from separate packages that happen to share
        # npm's 1.0.0, so a group needs 3 versions, or each member at one of its own, to be apart.
        _write(polyglot, {"apps/a/package.json": '{"version": "2.3.0"}\n',
                          "apps/b/package.json": '{"version": "2.3.0"}\n',
                          "apps/c/package.json": '{"version": "0.1.0"}\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["separately_versioned"] == []
        assert {"path": "apps/c/package.json", "from": "0.1.0", "to": "2.3.0"} in result["align_plan"]
        (polyglot / ".bumpversion.cfg").unlink()
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and "apps/c/package.json" in [f["path"] for f in result["files"]]
        assert (polyglot / "apps/c/package.json").read_text(encoding="utf-8") == '{"version": "2.3.0"}\n'

    def test_existing_config_align_leaves_a_file_above_it(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {".bumpversion.cfg": "[bumpversion]\ncurrent_version = 2.3.0\n\n"
                                              "[bumpversion:file:backend/app/__init__.py]\n",
                          "tools/cli/Cargo.toml": CARGO % ("2.5.0", "2.3.0"),
                          "frontend/package.json": PACKAGE % "2.0.0"})
        code, out, err = _cli(monkeypatch, capsys, "init")
        assert code == 0 and "bump2v init --align adds 2 of them to .bumpversion.cfg at 2.3.0:" in err
        assert "--align leaves tools/cli/Cargo.toml as it is: has 2.5.0, above 2.3.0: release 2.5.0 first" in err
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and result["current_version"] == "2.3.0"
        assert sorted(a["path"] for a in result["added"]) == ["backend/pyproject.toml", "frontend/package.json"]
        assert (polyglot / "frontend/package.json").read_text(encoding="utf-8") == PACKAGE % "2.3.0"
        assert (polyglot / "tools/cli/Cargo.toml").read_text(encoding="utf-8") == CARGO % ("2.5.0", "2.3.0")
        assert _cli(monkeypatch, capsys, "check")[0] == 0

    def test_a_config_that_cant_take_entries_changes_nothing(self, polyglot, monkeypatch, capsys):
        config = ('[tool.bumpversion]\ncurrent_version = "2.3.0"\n'
                  'files = [{filename = "backend/app/__init__.py"}]\n')
        _write(polyglot, {".bumpversion.toml": config, "frontend/package.json": PACKAGE % "2.0.0"})
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 1 and result["error"]["code"] == "config_not_updated"
        assert (polyglot / ".bumpversion.toml").read_text(encoding="utf-8") == config
        assert (polyglot / "frontend/package.json").read_text(encoding="utf-8") == PACKAGE % "2.0.0"

    def test_an_existing_config_keeps_its_line_endings_and_bom(self, polyglot, monkeypatch, capsys):
        config = b"\xef\xbb\xbf[bumpversion]\r\ncurrent_version = 2.3.0\r\n\r\n[bumpversion:file:backend/app/__init__.py]\r\n"
        (polyglot / ".bumpversion.cfg").write_bytes(config)
        assert _init(monkeypatch, capsys, "--align")[0] == 0
        written = (polyglot / ".bumpversion.cfg").read_bytes()
        assert written.startswith(config) and b"\n" not in written.replace(b"\r\n", b"")
        assert _cli(monkeypatch, capsys, "check")[0] == 0

    def test_a_version_align_cant_compare_is_left_as_it_is(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {"tools/cli/Cargo.toml": CARGO % ("2.4.0-beta.1", "2.3.0")})
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 0 and result["current_version"] == "2.3.0"
        notes = {s["path"]: s["note"] for s in result["skipped"]}
        assert notes["tools/cli/Cargo.toml"] == "has 2.4.0-beta.1, which isn't MAJOR.MINOR.PATCH"
        assert "2.4.0-beta.1" in (polyglot / "tools/cli/Cargo.toml").read_text(encoding="utf-8")

    def test_align_refuses_a_main_version_it_cant_compare(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
        _write(tmp_path, {"VERSION": "2024.1\n", "app/package.json": '{"version": "1.0.0"}\n'})
        code, result = _init(monkeypatch, capsys, "--align")
        assert code == 2 and result["error"]["code"] == "align_refused"
        assert not (tmp_path / ".bumpversion.cfg").exists()

    def test_a_placeholder_root_doesnt_outrank_real_versions(self, polyglot, monkeypatch, capsys):
        _write(polyglot, {"package.json": '{"name": "monorepo", "version": "0.0.0", "private": true}\n'})
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["current_version"] == "2.3.0" and result["main"] == "frontend/package.json"

    def test_a_file_that_isnt_utf8_or_a_table_isnt_a_traceback(self, polyglot, monkeypatch, capsys):
        (polyglot / "worker").mkdir()
        (polyglot / "worker/requirements.txt").write_bytes("fastapi\r\n".encode("utf-16"))
        (polyglot / "worker/pyproject.toml").write_text('project = 1\ntool = "x"\n', encoding="utf-8")
        (polyglot / "native").mkdir()
        (polyglot / "native/Cargo.toml").write_text('workspace = 1\ndependencies = 2\n', encoding="utf-8")
        (polyglot / "native/VERSION").write_bytes("2.3.0".encode("utf-16"))
        code, result = _init(monkeypatch, capsys)
        assert code == 0 and result["current_version"] == "2.3.0"


@pytest.mark.parametrize("package", ["build", "docs", "coverage", "target", "templates", "examples"])
def test_a_package_named_like_a_skipped_folder_keeps_its_version(tmp_path, monkeypatch, capsys, package):
    # 1.13 found these; leaving them out would leave __version__ behind the manifest.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BUMP2V_CONFIG", raising=False)
    _write(tmp_path, {"pyproject.toml": f'[project]\nname = "{package}"\nversion = "1.2.0"\n',
                      f"src/{package}/__init__.py": '__version__ = "1.2.0"\n',
                      f"{package}/__init__.py": '__version__ = "1.2.0"\n'})
    expected = setup.render_config(*setup.choose(setup.detect(str(tmp_path)))[:2])
    assert f"[bumpversion:file:src/{package}/__init__.py]" in expected
    assert _init(monkeypatch, capsys)[0] == 0
    assert (tmp_path / ".bumpversion.cfg").read_text(encoding="utf-8") == expected
