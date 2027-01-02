"""`bump2v init`: find where a project keeps its version and write a config for it.

Detection only records a file when the version sits in a tight, recognisable string,
so the generated search can't match anything else in the file by accident.
"""
import glob
import json
import os
import re
import subprocess
import tomllib
from collections import Counter

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")

_DUNDER_VERSION = re.compile(r"""__version__\s*=\s*(["'])([^"']+)\1""")
_YAML_VERSION = re.compile(r"""^version:[ \t]*(["']?)([^"'\s#]+)\1[ \t]*(#.*)?$""", re.MULTILINE)
_JSON_VERSION = re.compile(r'"version"\s*:\s*"([^"]+)"')
_TOML_VERSION = re.compile(r"""^version\s*=\s*(["'])([^"']+)\1""", re.MULTILINE)

_DUNDER_CANDIDATES = (
    "appInfo.py", "*/appInfo.py", "*/*/appInfo.py",
    "version.py", "_version.py", "*/__init__.py", "*/_version.py", "*/version.py",
    "src/*/__init__.py", "src/*/_version.py", "src/*/version.py",
)


class Source:
    """One place a version lives: the file, the version found, and the search for it."""

    def __init__(self, path, version, search, replace_all=True, note=None):
        self.path = path
        self.version = version
        self.search = search
        self.replace_all = replace_all
        self.note = note
        self.reads = ()             # files a dynamic version is read from at build time
        self.authoritative = False  # the build reads the version from this file

    def as_dict(self):
        return {"path": self.path, "version": self.version, "search": self.search}


def _read(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def _template(matched_text, version):
    """Turn the text that matched into a search template: the version becomes a placeholder."""
    return matched_text.replace(version, "{current_version}", 1)


def _from_json(path):
    try:
        data = json.loads(_read(path))
    except (OSError, ValueError):
        return None
    version = data.get("version") if isinstance(data, dict) else None
    if path.endswith("app.json") and isinstance(data, dict) and isinstance(data.get("expo"), dict):
        version = data["expo"].get("version")
    if not isinstance(version, str):
        return None
    match = next((m for m in _JSON_VERSION.finditer(_read(path)) if m.group(1) == version), None)
    if not match:
        return None
    return Source(path, version, _template(match.group(0), version))


def _from_toml(path, tables):
    """pyproject.toml / Cargo.toml: a static version in one of `tables`."""
    try:
        text = _read(path)
        data = tomllib.loads(text)
    except (OSError, ValueError):   # ValueError: not UTF-8, or not TOML
        return None
    for dotted in tables:
        table = data
        for key in dotted.split("."):
            table = table.get(key, {}) if isinstance(table, dict) else {}
        if not isinstance(table, dict):
            continue
        dynamic = table.get("dynamic", [])
        if isinstance(dynamic, list) and "version" in dynamic:
            return _dynamic_source(path, data)
        version = table.get("version")
        if isinstance(version, str):
            match = next((m for m in _TOML_VERSION.finditer(text) if m.group(2) == version), None)
            if match:
                # Dependency pins can repeat the same string, so only bump the first match.
                return Source(path, version, _template(match.group(0), version), replace_all=False)
    return None


def _dynamic_source(path, data):
    """pyproject.toml with a dynamic version: where the build reads it from."""
    tool = data.get("tool", {}) if isinstance(data.get("tool"), dict) else {}
    setuptools = (tool.get("setuptools") or {}).get("dynamic") or {}
    hatch = (tool.get("hatch") or {}).get("version") or {}
    spec = setuptools.get("version") if isinstance(setuptools, dict) else None
    files = ()
    if isinstance(spec, dict) and spec.get("file"):
        files = spec["file"] if isinstance(spec["file"], list) else [spec["file"]]
    elif isinstance(hatch, dict) and isinstance(hatch.get("path"), str):
        files = [hatch["path"]]
    if files and all(isinstance(f, str) for f in files):
        source = Source(path, None, None,
                        note=f"version is dynamic, read from {', '.join(files)}; bump2v edits that instead")
        source.reads = tuple(f.replace("\\", "/").removeprefix("./") for f in files)
        return source
    if isinstance(spec, dict) and isinstance(spec.get("attr"), str):
        return Source(path, None, None, note=f"version is dynamic, read from {spec['attr']}; not edited")
    return Source(path, None, None, note="version is dynamic (set from git tags); not edited")


def _from_yaml(path):
    try:
        match = _YAML_VERSION.search(_read(path))
    except (OSError, ValueError):
        return None
    if not match:
        return None
    version = match.group(2)
    return Source(path, version, _template(match.group(0).split("#")[0].rstrip(), version))


def _from_dunder(path):
    try:
        match = _DUNDER_VERSION.search(_read(path))
    except (OSError, ValueError):
        return None
    if not match:
        return None
    return Source(path, match.group(2), _template(match.group(0), match.group(2)))


def _from_plain(path):
    try:
        text = _read(path).strip()
    except (OSError, ValueError):
        return None
    if "\n" in text or not re.match(r"^\d+(\.\d+)*([\-+.][\w.\-+]*)?$", text):
        return None
    return Source(path, text, "{current_version}")


def detect(root="."):
    """Every version source under root (paths relative to root), most authoritative first."""
    def exists(name):
        return os.path.isfile(os.path.join(root, name))

    found = []

    def add(source):
        if source is not None and source.path not in {s.path for s in found}:
            # Config paths use "/" on every OS, so a config written on Windows works elsewhere.
            source.path = source.path.replace(os.sep, "/")
            found.append(source)

    cwd = os.getcwd()
    os.chdir(root)
    try:
        if exists("package.json"):
            add(_from_json("package.json"))
        if exists("pyproject.toml"):
            pyproject = _from_toml("pyproject.toml", ("project", "tool.poetry"))
            add(pyproject)
            for name in getattr(pyproject, "reads", ()):
                if exists(name):
                    source = _from_plain(name) or _from_dunder(name)
                    if source is not None:
                        source.authoritative = True
                        add(source)
        if exists("Cargo.toml"):
            add(_from_toml("Cargo.toml", ("package", "workspace.package")))
        for name in ("Chart.yaml", "pubspec.yaml"):
            if exists(name):
                add(_from_yaml(name))
        if exists("app.json"):
            add(_from_json("app.json"))
        for pattern in _DUNDER_CANDIDATES:
            for path in sorted(glob.glob(pattern)):
                if "site-packages" not in path and not path.startswith((".", "node_modules")):
                    add(_from_dunder(path))
        for name in ("VERSION", "VERSION.txt", "version.txt"):
            if exists(name):
                add(_from_plain(name))
    finally:
        os.chdir(cwd)
    return found


def choose(sources):
    """Pick current_version: the most common version, ties going to the earlier source.

    Returns (version, used, skipped): the sources that hold it, and the ones that don't.
    """
    usable = [s for s in sources if s.version]
    if not usable:
        return None, [], sources
    counts = Counter(s.version for s in usable)
    best = max(counts.values())
    version = next(s.version for s in usable if counts[s.version] == best)
    # The file the build reads the version from wins, over placeholders such as a
    # `__version__ = "0.0.0"` fallback for when the package isn't installed.
    version = next((s.version for s in usable if s.authoritative), version)
    used = [s for s in usable if s.version == version]
    skipped = [s for s in sources if s not in used]
    return version, used, skipped


# --- the whole repository: every project folder, not only the root ------------

# Folders whose manifests are never the product's own version: vendored code, build
# output, and test, example or template trees (their 1.0.0 and 0.0.0 are placeholders).
_VENDORED = {"node_modules", "bower_components", "vendor", "third_party", "third-party", "external",
             "site-packages", "__pycache__", "venv", "env", "dist", "build", "out", "target",
             "coverage", "Pods"}
_NOT_THE_PRODUCT = {"fixtures", "fixture", "__fixtures__", "testdata", "test-data", "test_data",
                    "tests", "test", "__tests__", "spec", "specs", "e2e", "examples", "example",
                    "samples", "sample", "templates", "template", "demo", "demos", "docs",
                    "conformance", "benchmarks", "benchmark", "bench"}
# Files that make a folder a project ("part"). Only some of them hold a version bump2v edits.
_MANIFESTS = {"package.json", "pyproject.toml", "Cargo.toml", "Chart.yaml", "pubspec.yaml", "app.json",
              "VERSION", "VERSION.txt", "version.txt", "requirements.txt", "setup.py", "go.mod",
              "pom.xml", "build.gradle", "build.gradle.kts", "composer.json", "Gemfile"}
_UNSUPPORTED = {"go.mod": "Go modules are versioned by their git tags; nothing to bump there",
                "pom.xml": "Maven's version isn't read yet; add it to the config by hand",
                "build.gradle": "Gradle's version isn't read yet; add it to the config by hand",
                "build.gradle.kts": "Gradle's version isn't read yet; add it to the config by hand",
                "composer.json": "composer.json isn't read yet; add it to the config by hand",
                "Gemfile": "a Ruby gem's version isn't read yet; add it to the config by hand",
                ".csproj": ".NET project versions aren't read yet; add them to the config by hand"}
# package.json dependency -> label, most specific first. The first block are apps people
# see; one of those is the natural main version of a repo with no version at its root.
_JS_APPS = [("next", "Next.js"), ("nuxt", "Nuxt"), ("@sveltejs/kit", "SvelteKit"),
            ("@remix-run/react", "Remix"), ("astro", "Astro"), ("@angular/core", "Angular"),
            ("expo", "Expo"), ("react-native", "React Native"), ("electron", "Electron"),
            ("vue", "Vue"), ("svelte", "Svelte"), ("solid-js", "Solid"), ("react", "React")]
_JS_SERVERS = [("@nestjs/core", "NestJS"), ("express", "Express"), ("fastify", "Fastify"),
               ("hono", "Hono"), ("koa", "Koa")]
_PY_FRAMEWORKS = [("fastapi", "FastAPI"), ("django", "Django"), ("flask", "Flask"),
                  ("litestar", "Litestar"), ("starlette", "Starlette"), ("streamlit", "Streamlit"),
                  ("aiohttp", "aiohttp")]
_RUST_FRAMEWORKS = [("tauri", "Tauri"), ("axum", "Axum"), ("actix-web", "Actix Web"), ("rocket", "Rocket")]
_PLACEHOLDERS = {"0.0.0"}


class Part:
    """A project folder: its labels (output only), the version sources in it, and a note
    when it has none bump2v can edit."""

    def __init__(self, path, labels, sources, note=None, app=False):
        self.path, self.labels, self.sources, self.note, self.app = path, labels, sources, note, app

    def as_dict(self):
        return {"path": self.path, "labels": self.labels, "files": [s.path for s in self.sources],
                "note": self.note}


def listed_files(root="."):
    """The files git tracks or would track (not ignored), relative to root; without git,
    a walk that leaves out hidden, vendored and build folders."""
    try:
        git = subprocess.run(["git", "-C", root, "ls-files", "-z", "--cached", "--others",
                              "--exclude-standard"], capture_output=True)
    except OSError:
        git = None
    if git is not None and git.returncode == 0:
        return sorted({p for p in git.stdout.decode("utf-8", "replace").split("\0") if p and not p.endswith("/")})
    found = []
    for folder, dirs, files in os.walk(root):
        depth = os.path.relpath(folder, root).count(os.sep)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _VENDORED and depth < 6]
        rel = os.path.relpath(folder, root)
        found += [f if rel == "." else f"{rel}/{f}".replace(os.sep, "/") for f in files]
    return sorted(found)


def _not_the_product(path):
    """Why a file isn't the product's own version, from where it is, or None."""
    for folder in path.split("/")[:-1]:
        if folder.startswith("."):
            return "in a hidden folder"
        if folder in _VENDORED:
            return "vendored or generated code"
        if folder.lower().strip("_") in _NOT_THE_PRODUCT:
            return f"in a {folder} folder, not the product's own version"
    return None


def _json_file(path):
    try:
        data = json.loads(_read(path))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _toml_file(path):
    try:
        return tomllib.loads(_read(path))
    except (OSError, ValueError):
        return {}


def _dig(data, *keys):
    """data[k1][k2]..., or {} where a level is missing or isn't a table."""
    for key in keys:
        data = data.get(key, {}) if isinstance(data, dict) else {}
    return data if isinstance(data, (dict, list, str)) else {}


def _python_dependencies(folder, names):
    deps = []
    if "pyproject.toml" in names:
        data = _toml_file(os.path.join(folder, "pyproject.toml"))
        project = _dig(data, "project", "dependencies")
        deps += [d for d in project if isinstance(d, str)] if isinstance(project, list) else []
        poetry = _dig(data, "tool", "poetry", "dependencies")
        deps += list(poetry) if isinstance(poetry, dict) else []
    for name in sorted(names):
        if name.startswith("requirements") and name.endswith(".txt"):
            try:
                deps += _read(os.path.join(folder, name)).splitlines()
            except (OSError, ValueError):
                pass
    return {m.group(0).lower().replace("_", "-") for d in deps if (m := re.match(r"[A-Za-z0-9_.\-]+", d.strip()))}


def _labels(folder, names):
    """What a folder is, for people: ("React + TypeScript", is an app people see)."""
    labels, app = [], False
    if "package.json" in names:
        data = _json_file(os.path.join(folder, "package.json"))
        deps = {}
        for key in ("devDependencies", "dependencies"):
            if isinstance(data.get(key), dict):
                deps.update(data[key])
        typescript = "typescript" in deps or "tsconfig.json" in names
        frame = next((label for dep, label in _JS_APPS if dep in deps), None)
        app = frame is not None
        frame = frame or next((label for dep, label in _JS_SERVERS if dep in deps), None)
        if frame:
            labels.append(frame + (" + TypeScript" if typescript else ""))
        else:
            labels.append("TypeScript" if typescript else "Node.js")
    if names & {"pyproject.toml", "setup.py"} or any(n.startswith("requirements") and n.endswith(".txt") for n in names):
        deps = _python_dependencies(folder, names)
        labels.append(next((label for dep, label in _PY_FRAMEWORKS if dep in deps), "Python"))
    if "Cargo.toml" in names:
        data = _toml_file(os.path.join(folder, "Cargo.toml"))
        deps = {d for table in (_dig(data, "dependencies"), _dig(data, "workspace", "dependencies"))
                if isinstance(table, dict) for d in table}
        labels.append(next((label for dep, label in _RUST_FRAMEWORKS if dep in deps), "Rust"))
    if "pubspec.yaml" in names:
        try:
            labels.append("Flutter" if re.search(r"^\s+flutter:", _read(os.path.join(folder, "pubspec.yaml")), re.M) else "Dart")
        except (OSError, ValueError):
            labels.append("Dart")
    if "Chart.yaml" in names:
        labels.append("Helm chart")
    for name, label in (("go.mod", "Go"), ("pom.xml", "Java (Maven)"), ("build.gradle", "Gradle"),
                        ("build.gradle.kts", "Gradle"), ("composer.json", "PHP"), ("Gemfile", "Ruby")):
        if name in names:
            labels.append(label)
    if any(n.endswith(".csproj") for n in names):
        labels.append(".NET")
    return labels, app


def _workspaces(root, listed):
    """Folders that a declared workspace lists, by kind (js, rust, python): only those
    count in that kind. A kind with no workspace isn't limited."""
    members = {}
    package = _json_file(os.path.join(root, "package.json"))
    js = package.get("workspaces")
    if isinstance(js, dict):
        js = js.get("packages")
    patterns = [p for p in js if isinstance(p, str)] if isinstance(js, list) else []
    pnpm = os.path.join(root, "pnpm-workspace.yaml")
    if os.path.isfile(pnpm):
        try:
            patterns += re.findall(r"""^\s*-\s*["']?([^"'#\s]+)""", _read(pnpm), re.MULTILINE)
        except (OSError, ValueError):
            pass
    if patterns:
        members["js"] = patterns
    cargo = _dig(_toml_file(os.path.join(root, "Cargo.toml")), "workspace", "members")
    if isinstance(cargo, list):
        members["rust"] = [m for m in cargo if isinstance(m, str)]
    uv = _dig(_toml_file(os.path.join(root, "pyproject.toml")), "tool", "uv", "workspace", "members")
    if isinstance(uv, list):
        members["python"] = [m for m in uv if isinstance(m, str)]
    return members


def _member(folder, patterns):
    import fnmatch
    included = [p for p in patterns if not p.startswith("!")]
    excluded = [p[1:] for p in patterns if p.startswith("!")]
    def hits(pattern):
        pattern = pattern.rstrip("/").removeprefix("./")
        return fnmatch.fnmatch(folder, pattern) or (pattern.endswith("/**") and folder.startswith(pattern[:-3]))
    return any(hits(p) for p in included) and not any(hits(p) for p in excluded)


_OWNERS = [(".changeset/config.json", "changesets"), ("lerna.json", "Lerna"),
           ("release-please-config.json", "release-please"), (".release-please-manifest.json", "release-please"),
           (".releaserc", "semantic-release"), (".releaserc.json", "semantic-release"),
           (".releaserc.yaml", "semantic-release"), (".releaserc.yml", "semantic-release"),
           (".releaserc.js", "semantic-release"), (".releaserc.cjs", "semantic-release"),
           ("release.config.js", "semantic-release"), ("release.config.cjs", "semantic-release"),
           ("release.config.mjs", "semantic-release"), (".cz.toml", "Commitizen"), (".cz.json", "Commitizen"),
           (".cz.yaml", "Commitizen"), ("cz.json", "Commitizen")]


def owners(root="."):
    """Other tools that set versions in this repo: [{"tool", "file"}]."""
    found = [{"tool": tool, "file": name} for name, tool in _OWNERS if os.path.isfile(os.path.join(root, name))]
    if "release" in _json_file(os.path.join(root, "package.json")):
        found.append({"tool": "semantic-release", "file": "package.json"})
    if _dig(_toml_file(os.path.join(root, "pyproject.toml")), "tool", "commitizen"):
        found.append({"tool": "Commitizen", "file": "pyproject.toml"})
    seen, unique = set(), []
    for entry in found:
        if entry["tool"] not in seen:
            seen.add(entry["tool"])
            unique.append(entry)
    return unique


def scan(root="."):
    """Every project folder in the repository and the version sources in it.

    Returns (parts, excluded): the root part first (exactly what detect() finds there),
    then each folder with a manifest, its sources found by the same detectors; excluded
    lists the manifests left out, with why ({"path", "reason"}).
    """
    listed = listed_files(root)
    in_git = set(listed)
    folders = {}
    for path in listed:
        folder, _, name = path.rpartition("/")
        if name in _MANIFESTS or name.endswith(".csproj"):
            folders.setdefault(folder or ".", set())
    for path in listed:
        folder, _, name = path.rpartition("/")
        if (folder or ".") in folders:
            folders[folder or "."].add(name)
    workspaces = _workspaces(root, listed)
    kinds = {"package.json": "js", "Cargo.toml": "rust", "pyproject.toml": "python"}

    parts, excluded, taken = [], [], set()
    for folder in sorted(folders, key=lambda f: (f != ".", f.count("/"), f)):
        names = folders[folder]
        if folder != ".":
            reason = _not_the_product(folder + "/x")
            if reason:
                excluded += [{"path": f"{folder}/{n}", "reason": reason} for n in sorted(names & _MANIFESTS)]
                continue
            kind = next((kinds[n] for n in ("package.json", "Cargo.toml", "pyproject.toml") if n in names), None)
            if kind in workspaces and not _member(folder, workspaces[kind]):
                excluded += [{"path": f"{folder}/{n}", "reason": "not a member of the declared workspace"}
                             for n in sorted(names & set(kinds))]
                continue
        sources = []
        # detect() changes into the folder, so it gets an absolute path.
        for source in detect(os.path.abspath(os.path.join(root, folder)) if folder != "." else root):
            path = source.path if folder == "." else f"{folder}/{source.path}"
            if path in taken:
                continue
            # Where a folder is decides whether it's a part; the files its detectors find stay
            # (a package named build/ or docs/ is still the project's own), unless git ignores them.
            if folder != "." and listed and path not in in_git:
                continue
            source.path = path
            taken.add(path)
            sources.append(source)
        labels, app = _labels(os.path.join(root, folder), names)
        note = None
        if not any(s.version for s in sources):
            unsupported = [msg for key, msg in _UNSUPPORTED.items()
                           if key in names or (key == ".csproj" and any(n.endswith(".csproj") for n in names))]
            note = unsupported[0] if unsupported else (
                "no version file, so nothing to bump there" if labels else None)
        if sources or labels:
            parts.append(Part(folder, labels, sources, note, app))
    return parts, excluded


_LOCKFILES = {"package-lock.json": "npm ci accepts the old version there; npm install refreshes it",
              "npm-shrinkwrap.json": "npm install refreshes it",
              "Cargo.lock": "the next cargo build refreshes it; a --locked build fails until then"}


def lockfiles(sources, root="."):
    """Lockfiles that also record the version of a manifest in the config, as (path, what
    to do): beside it, or for Cargo at the workspace root too. bump2v doesn't edit them yet."""
    locks = {"package.json": ["package-lock.json", "npm-shrinkwrap.json"], "Cargo.toml": ["Cargo.lock"]}
    found = []
    for source in sources:
        folder, _, name = source.path.rpartition("/")
        for lock in locks.get(name, []):
            for where in [folder, ""] if lock == "Cargo.lock" else [folder]:
                path = f"{where}/{lock}" if where else lock
                if os.path.isfile(os.path.join(root, path)) and path not in [p for p, _ in found]:
                    found.append((path, _LOCKFILES[lock]))
    return found


def version_key(version):
    """A sortable key for MAJOR.MINOR.PATCH-like versions (prereleases sort first), or None."""
    match = re.match(r"^v?(\d+(?:\.\d+)*)(.*)$", version or "")
    if not match:
        return None
    numbers = tuple(int(n) for n in match.group(1).split("."))
    numbers += (0,) * (3 - len(numbers))
    return numbers, 0 if match.group(2) else 1


def newest_release_tag(root="."):
    """The highest v<version> tag on this branch, as (tag, version), or None."""
    try:
        git = subprocess.run(["git", "-C", root, "tag", "--list", "v*", "--merged", "HEAD"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    versions = [(t, t[1:]) for t in git.stdout.split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)] \
        if git.returncode == 0 else []
    return max(versions, key=lambda tv: version_key(tv[1]), default=None)


def _root_decides(parts):
    """The root's version is the product's when it's all there is, or when the root has a
    version file of its own (not one its patterns found deeper, like app/core/appInfo.py)
    that isn't a placeholder 0.0.0 beside real versions in other parts."""
    others = [s.version for p in parts[1:] for s in p.sources if s.version]
    if not others:
        return True
    version = choose(parts[0].sources)[0]
    own = any("/" not in s.path for s in parts[0].sources if s.version)
    return own and (version not in _PLACEHOLDERS or all(v in _PLACEHOLDERS for v in others))


def pick_main(parts, wanted=None, others=None):
    """The source whose version the config takes: --main, else the root's (as before 1.14),
    else an app people see (React, Vue, ...), then the other manifests; placeholder
    versions (0.0.0) last, and among equals the version most parts share.
    Returns (main, version, sources that hold it)."""
    sources = [s for part in parts for s in part.sources if s.version]
    if wanted:
        wanted = wanted.replace(os.sep, "/").removeprefix("./")
        part = next((p for p in parts + list(others or []) if any(s.path == wanted for s in p.sources)), None)
        main = next((s for s in part.sources if s.path == wanted and s.version), None) if part else None
        if main is None:
            raise ValueError(wanted)
        if part not in parts:   # one package of a separately versioned group: that package alone
            return main, main.version, [s for s in part.sources if s.version == main.version]
    elif not sources:
        return None, None, []
    elif parts and parts[0].path == "." and any(s.version for s in parts[0].sources) and _root_decides(parts):
        version, used, _ = choose(parts[0].sources)
        main = used[0]
    else:
        apps = {id(s) for part in parts if part.app for s in part.sources}
        sharing = {}
        for part in parts:
            for version in {s.version for s in part.sources if s.version}:
                sharing[version] = sharing.get(version, 0) + 1
        order = {"package.json": 0, "pyproject.toml": 1, "Cargo.toml": 2, "app.json": 3,
                 "pubspec.yaml": 4, "Chart.yaml": 5}
        main = min(sources, key=lambda s: (s.version in _PLACEHOLDERS, id(s) not in apps, -sharing[s.version],
                                           order.get(s.path.rpartition("/")[2], 6), s.path.count("/"), s.path))
    return main, main.version, [s for s in sources if s.version == main.version]


def separately_versioned(parts, root="."):
    """Groups of packages that each keep a version of their own, which one product version
    doesn't fit: the members of a declared workspace (2 or more), or 3 or more sibling
    folders under one folder (servers/*, packages/*), with 3 or more versions among them,
    or each at a version no other member has. Two versions where several members share
    one (apps/a and apps/b at 2.3.0, apps/c at 0.1.0) is one product with a part behind:
    those stay parts, and --align can bring the one behind up.
    Returns [{"folder", "parts", "versions"}]; their parts are left out of the config."""
    def real(part):
        return {s.version for s in part.sources if s.version and s.version not in _PLACEHOLDERS}

    def versions(group):
        return sorted(set().union(*(real(p) for p in group)), key=lambda v: version_key(v) or ((0,), 0))

    def separate(group):
        found = versions(group)
        if len(found) >= 3:
            return True
        holders = [sum(v in real(p) for p in group) for v in found]
        return len(found) == 2 and max(holders) == 1
    groups, taken = [], set()
    workspaces = _workspaces(root, [])
    kinds = {"js": "package.json", "rust": "Cargo.toml", "python": "pyproject.toml"}
    for kind, patterns in workspaces.items():
        members = [p for p in parts if p.path != "." and _member(p.path, patterns)
                   and any(s.path.endswith("/" + kinds[kind]) for s in p.sources)]
        if len(members) >= 2 and separate(members):
            groups.append({"folder": ", ".join(patterns), "parts": [p.path for p in members],
                           "versions": versions(members)})
            taken.update(p.path for p in members)
    siblings = {}
    for part in parts:
        parent = part.path.rpartition("/")[0]
        if parent and part.path not in taken and any(s.version for s in part.sources):
            siblings.setdefault(parent, []).append(part)
    for parent, members in sorted(siblings.items()):
        if len(members) >= 3 and separate(members):
            groups.append({"folder": parent + "/*", "parts": [p.path for p in members],
                           "versions": versions(members)})
    return groups


def align_plan(sources, target):
    """What --align would do to bring sources to target: ([(source, from)], [(source, why
    it's left as it is)]). Checked before anything is written: the version is
    MAJOR.MINOR.PATCH, not above target, and its search text is in the file."""
    change, leave = [], []
    for source in sources:
        if not source.version:
            continue
        if not SEMVER.match(source.version):
            leave.append((source, f"has {source.version}, which isn't MAJOR.MINOR.PATCH"))
        elif version_key(source.version) > version_key(target):
            leave.append((source, f"has {source.version}, above {target}: release {source.version} first "
                                  f"(bump2v --new-version {source.version}), then run init --align again"))
        elif source.version == target:
            change.append((source, source.version))
        else:
            try:
                text = _read(source.path)
            except (OSError, ValueError):
                text = ""
            if source.search.replace("{current_version}", source.version) not in text:
                leave.append((source, "its version isn't where the search looks"))
            else:
                change.append((source, source.version))
    return change, leave


def align_file(source, version):
    """Rewrite the version a source holds to `version`, through its own search. Keeps the
    file's line endings and byte order mark. True when it changed the file."""
    with open(source.path, "rb") as f:
        raw = f.read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")
    old = source.search.replace("{current_version}", source.version)
    new = source.search.replace("{current_version}", version)
    if old not in text:
        return False
    text = text.replace(old, new) if source.replace_all else text.replace(old, new, 1)
    with open(source.path, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    source.version = version
    return True


_UNRELEASED = re.compile(r"^##[ \t]*\[?unreleased\]?[ \t]*$", re.IGNORECASE | re.MULTILINE)


def detect_changelog(root="."):
    """CHANGELOG.md if it follows Keep a Changelog (has a `## [Unreleased]` heading), else None."""
    # The name as it is on disk: on macOS and Windows "CHANGELOG.md" also opens
    # changelog.md, and a config naming the wrong case then fails on Linux.
    names = set(os.listdir(root))
    for name in ("CHANGELOG.md", "Changelog.md", "changelog.md"):
        path = os.path.join(root, name)
        if name in names and os.path.isfile(path):
            try:
                return name if _UNRELEASED.search(_read(path)) else None
            except (OSError, UnicodeDecodeError):
                return None
    return None


def file_section(source):
    """The [bumpversion:file:...] section for a source, as lines."""
    lines = [f"[bumpversion:file:{source.path}]"]
    if source.search != "{current_version}":
        lines.append(f"search = {source.search}")
        lines.append(f"replace = {source.search.replace('{current_version}', '{new_version}')}")
    if not source.replace_all:
        lines.append("replace_all = False")
    return lines


def toml_file_entry(source):
    """The [[tool.bumpversion.files]] entry for a source, as lines."""
    lines = ["[[tool.bumpversion.files]]", f"filename = {_toml_string(source.path)}"]
    if source.search != "{current_version}":
        lines.append(f"search = {_toml_string(source.search)}")
        lines.append(f"replace = {_toml_string(source.search.replace('{current_version}', '{new_version}'))}")
    if not source.replace_all:
        lines.append("replace_all = false")
    return lines


def _toml_string(text):
    if "'" not in text and "\n" not in text:
        return f"'{text}'"
    return json.dumps(text, ensure_ascii=False)


def render_config(version, sources, changelog=None):
    lines = [
        "[bumpversion]",
        f"current_version = {version}",
        "commit = True",
        "tag = True",
        "tag_name = v{new_version}",
        "message = Version Updated: {current_version} → {new_version}",
        # New configs only: a config written before 1.14 keeps the 1.13 behaviour.
        "repair = True",
        "",
    ]
    for source in sources:
        lines += file_section(source)
        lines.append("")
    if changelog:
        lines += [f"[bumpversion:file:{changelog}]", "changelog = keepachangelog", ""]
    return "\n".join(lines)


RELEASING = """\
## Releasing

Versions are managed by bump2v ({config}). Never edit version numbers by hand.

- Preview: `bump2v plan auto` (add `--json` for a machine-readable plan). Changes nothing.
- Release: `bump2v release auto` bumps every configured file, commits, tags and pushes.
  Add `--no-push` to keep it local. Commit your work first: a dirty tree is refused.
- Check: `bump2v check` fails with exit 4 when a file has drifted from the current version.
- Exit codes: 0 ok, 3 dirty tree, 4 version not found, 5 tag exists, 6 push failed,
  7 nothing to release.
"""


def agents_file(root="."):
    """CLAUDE.md if the repo has one (Claude Code reads it instead of AGENTS.md), else AGENTS.md."""
    return "CLAUDE.md" if os.path.isfile(os.path.join(root, "CLAUDE.md")) else "AGENTS.md"


def add_releasing_section(path, config_file):
    """Append the Releasing section unless the file already has one. Returns True if added."""
    existing = _read(path) if os.path.isfile(path) else ""
    if re.search(r"^#+\s*Releasing\b", existing, re.MULTILINE) and "bump2v" in existing:
        return False
    if not existing:
        separator = ""
    elif existing.endswith("\n"):
        separator = "\n"
    else:
        separator = "\n\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(separator + RELEASING.format(config=config_file))
    return True
