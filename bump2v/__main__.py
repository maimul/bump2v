#!/usr/bin/env python3
"""bump2v command line.

The vendored bumpversion core (bump2v/bumpversion/) works out and applies a bump.
This module adds the subcommands (plan, release, show, check), Conventional-Commits
`auto`, the guards, the push, and the --json / exit-code contract (bump2v/output.py).
"""
import configparser
import os
import re
import subprocess
import sys
import time
import tomllib

from bump2v import __version__, summary
from bump2v.bumpversion import cli as core
from bump2v.bumpversion.exceptions import (
    CommitFailedException,
    NoCurrentVersionException,
    UsageException,
    VersionNotFoundException,
    WorkingDirectoryIsDirtyException,
)
from bump2v.bumpversion.vcs import Git
from bump2v.output import (
    EXIT_DIRTY,
    EXIT_ERROR,
    EXIT_NOTHING_TO_RELEASE,
    EXIT_PUSH_FAILED,
    EXIT_TAG_EXISTS,
    EXIT_USAGE,
    EXIT_VERSION_NOT_FOUND,
    Failure,
    Output,
)

thankyou = "Thank you! 👾"
okay = "Okhay lessgo! 🚀🚀🚀"

USAGE = """\
usage: bump2v <part|auto> [options]          bump, commit, tag and push
       bump2v plan <part|auto> [options]     show what a bump would do; changes nothing
       bump2v release <part|auto> [options]  same as `bump2v <part>`, named explicitly
       bump2v --new-version X.Y.Z [options]  set an exact version instead of bumping a part
       bump2v show [field ...]               print the current version and settings
       bump2v check [--compare-to REF ...]   check every configured file has the current version;
                                             --compare-to also fails if a branch that publishes
                                             the same versions is ahead (repeatable)
       bump2v --version                      print bump2v's own version
       bump2v init [--align] [--main PATH] [--agents]
                                             write a config for this project, every folder with a
                                             version in it; --align brings parts at other versions
                                             to the highest and adds them; --main names the file
                                             with the product's version; --agents also adds
                                             release instructions to CLAUDE.md or AGENTS.md

<part> is major, minor or patch (or a part from your config). `auto` picks it from
the Conventional Commits since the last release.

options:
  --json        print one JSON result on stdout (messages stay on stderr)
  --no-push     commit and tag, but don't push (also: push = False in the config)
  --push        push even if the config says push = False
  --sync        first fast-forward to the remote branch tip; stop (exit 7) if the
                tip is already a version commit. For CI, where runs overlap
  --retry N     if another run pushed first, drop this run's version commit and
                tag, sync and bump again, up to N more times (implies --sync)
  --github-output  write version, previous_version, tag, sha, bumped and pushed
                to $GITHUB_OUTPUT (also when there is nothing to release). With
                `show`: version, tag_name and next_<part> (next_major, ...)
  --pr          release through a pull request: commit the bump on
                bump2v/release-<branch> and open one; the run after it is merged
                tags it (also: pull_request = True in the config)
  --repair      fix a release that went wrong: tag a version commit whose tag
                never landed, bump from a release a merge took the config below,
                step past a taken tag (also: repair = True in the config)
  --summary     write a release card (the version and why, tag, commit, files, push; or
                why it stopped) to $GITHUB_STEP_SUMMARY. With release, bump and plan
  --dry-run     change nothing; same as `plan`
  bump2v <part> --help lists every bumpversion option (--config-file,
  --allow-dirty, --no-commit, --no-tag, --new-version, ...)

exit codes: 0 ok, 1 error, 2 usage, 3 dirty tree, 4 version not found (or drift),
            5 tag exists, 6 push failed, 7 nothing to release
"""

# Conventional Commits: type(scope)!: or type!: or type(scope): or type:
_CC_HEADER = re.compile(r'^(?P<type>[a-z]+)(?:\([^)]+\))?(?P<breaking>!)?\s*:')
_CC_BREAKING_FOOTER = re.compile(r'^BREAKING[ -]CHANGE\s*:', re.MULTILINE)
# GitHub and GitLab merge commits: the PR title is the first line of the body.
_MERGE_SUBJECT = re.compile(r'^Merge (pull request|branch|remote-tracking branch) ')
_MINOR_TYPES = frozenset({"feat"})

def _classify_commits(messages):
    """
    Pure function. Classify a list of full commit message strings by
    Conventional Commits spec.

    Returns (level, rows, found_conventional) where:
      level             -- 'major' | 'minor' | 'patch'
      rows              -- list of (first_line, detected_level_or_None)
      found_conventional -- True if at least one CC commit was found
    """
    level = "patch"
    rows = []
    found_conventional = False

    for msg in messages:
        msg = msg.strip()
        if not msg:
            continue
        lines = msg.splitlines()
        first_line = lines[0].strip()
        # A merge commit says nothing itself; the PR title in its body does
        # ("Merge pull request #12 from org/branch" + "feat: add exports").
        if _MERGE_SUBJECT.match(first_line):
            title = next((line.strip() for line in lines[1:] if line.strip()), None)
            if title:
                first_line = title

        # BREAKING CHANGE: in footer takes priority over header analysis
        if _CC_BREAKING_FOOTER.search(msg):
            found_conventional = True
            level = "major"
            rows.append((first_line, "major"))
            continue

        m = _CC_HEADER.match(first_line)
        if not m:
            rows.append((first_line, None))
            continue

        found_conventional = True
        is_breaking = m.group("breaking") == "!"
        commit_type = m.group("type")

        if is_breaking:
            detected = "major"
        elif commit_type in _MINOR_TYPES:
            detected = "minor"
        else:
            detected = "patch"

        rows.append((first_line, detected))

        if detected == "major":
            level = "major"
        elif detected == "minor" and level != "major":
            level = "minor"

    return level, rows, found_conventional



def _commit_subjects(message):
    """The subjects a commit is known by: its first line and, for a merge commit, the pull
    request title in its body."""
    lines = message.strip().splitlines()
    subjects = [lines[0].strip()] if lines else []
    if subjects and _MERGE_SUBJECT.match(subjects[0]):
        title = next((line.strip() for line in lines[1:] if line.strip()), None)
        if title:
            subjects.append(title)
    return subjects


def _ignore_patterns(config):
    """ignore_commits: regular expressions, one per line, for commits that `auto` leaves out,
    such as a pipeline's own record-keeping commits. Off unless the config sets it."""
    patterns = []
    for line in str(config.get("ignore_commits") or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            patterns.append(re.compile(line))
        except re.error as err:
            raise Failure(
                EXIT_USAGE, "usage",
                f"ignore_commits: {line!r} isn't a valid regular expression ({err}).",
                hint="Write one regular expression per line; each is searched for in a "
                     "commit's subject (and a merge commit's pull request title).",
            )
    return patterns


def _git(*args):
    # git writes commit messages as UTF-8; decoding with the Windows codepage would turn
    # "→" in a version commit subject into mojibake that no longer matches the template.
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


_PLACEHOLDER = re.compile(r"\{[^}]*\}")


def _template_glob(template):
    """tag_name -> a git glob for the tags it makes: baseline-v{new_version} -> baseline-v*."""
    return _PLACEHOLDER.sub("*", template)


# CI skip markers. A release pull request's commit leaves them out (a merge that carries one
# would start no pipeline to tag the release), so subjects are compared without them.
_SKIP_MARKER = re.compile(r"\s*\[(?:skip ci|ci skip|no ci|skip actions|actions skip)\]", re.IGNORECASE)
# GitHub's squash merge appends the pull request number: "Version Updated: 1.2 → 1.3 (#12)".
_PR_NUMBER = re.compile(r"\s+\(#\d+\)$")


def _template_regex(template, loose=False):
    """A commit message template -> a regex for the subjects it makes. loose (pull-request
    mode) leaves out the skip marker: match it against _normalize_subject(subject)."""
    if loose:
        template = _SKIP_MARKER.sub("", template).strip()
    parts = _PLACEHOLDER.split(template)
    return re.compile("^" + ".+?".join(re.escape(part) for part in parts) + "$")


def _normalize_subject(subject, loose=True):
    """A merged release pull request's subject without a skip marker or GitHub's squash
    suffix " (#12)". Only pull-request mode compares subjects this way."""
    return _PR_NUMBER.sub("", _SKIP_MARKER.sub("", subject).strip()) if loose else subject


def _last_release(config, loose=False):
    """Where the last release was: the newest tag that tag_name could have made, or
    else the last commit whose subject matches the version commit message (for
    configs with tag = False). Returns (ref, label) or (None, None)."""
    # With tag = False, tags that match tag_name are leftovers from before tagging was
    # turned off (or another tool's); counting from one of them reads thousands of
    # old commits. Only the version commits say where the last release was.
    tags_on = configparser.RawConfigParser.BOOLEAN_STATES.get(
        str(config.get("tag", "False")).strip().lower(), False)
    if tags_on:
        tag_glob = _template_glob(config.get("tag_name", "v{new_version}"))
        describe = _git("describe", "--tags", "--abbrev=0", "--match", tag_glob)
        if describe.returncode == 0:
            tag = describe.stdout.strip()
            return tag, tag

    message = config.get("message", "Bump version: {current_version} → {new_version}")
    subject = _template_regex(message.strip().splitlines()[0], loose)
    for line in _git("log", "--format=%H%x00%s").stdout.splitlines():
        sha, _, commit_subject = line.partition("\x00")
        if subject.match(_normalize_subject(commit_subject, loose)):
            return sha, f"the last version commit ({sha[:7]})"
    return None, None


def _default_remote():
    """The remote the checked-out branch tracks, else origin, else the only remote."""
    branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    remote = _git("config", f"branch.{branch}.remote").stdout.strip() if branch else ""
    remotes = _git("remote").stdout.split()
    if remote and remote != ".":
        return remote
    return "origin" if "origin" in remotes else (remotes[0] if len(remotes) == 1 else None)


def _unshallow(out, why):
    """Fetch the rest of a shallow clone's history and its tags. True when it did."""
    if _git("rev-parse", "--is-shallow-repository").stdout.strip() != "true":
        return False
    remote = _default_remote()
    if not remote or _git("fetch", "--quiet", "--unshallow", "--tags", remote).returncode != 0:
        return False
    if out:
        out.say(f"This clone was shallow, so bump2v fetched the full history from {remote} {why}.")
    return True


def _detect_bump_level(args=(), out=None, since_commit=None, loose=False):
    """
    Analyze git commits since the last release using Conventional Commits.

    Returns a dict: level ('major' | 'minor' | 'patch'), since (the tag or commit,
    or None), commits (list of {subject, level}), conventional (whether any
    commit followed the spec) and ignored (the subjects ignore_commits left out).
    Raises Failure when there is nothing new to release, or when a shallow clone
    hides the last release.
    """
    config = _light_config(list(args))
    if since_commit:  # a merged release pull request that isn't tagged yet
        since, label = since_commit, f"the merged release ({since_commit[:7]})"
    else:
        since, label = _last_release(config, loose)
    if since is None and _unshallow(out, "to find the last release"):
        since, label = _last_release(config, loose)
    if since is None:
        if _git("rev-parse", "--is-shallow-repository").stdout.strip() == "true":
            raise Failure(
                EXIT_ERROR, "shallow_clone",
                "This is a shallow clone, so the last release can't be found and `auto` "
                "can't tell which commits are new.",
                hint="bump2v couldn't fetch the rest itself. Fetch the full history: "
                     "actions/checkout with fetch-depth: 0, or git fetch --unshallow --tags.",
            )
        return {"level": "patch", "since": None, "commits": [], "conventional": False,
                "ignored": []}

    log = _git("log", f"{since}..HEAD", "--format=%B%x00")
    if log.returncode != 0:
        raise Failure(
            EXIT_ERROR, "git_failed",
            f"git log {since}..HEAD failed, so `auto` can't tell which commits are new: "
            f"{log.stderr.strip()}",
            hint="Pass the part instead (bump2v patch), or fix what git reported.",
        )

    messages = [m.strip() for m in log.stdout.split("\x00") if m.strip()]
    if not messages:
        raise Failure(
            EXIT_NOTHING_TO_RELEASE, "nothing_to_release",
            f"No commits since {label}. Nothing to bump.",
        )

    patterns = _ignore_patterns(config)
    ignored = []
    if patterns:
        kept = []
        for message in messages:
            subjects = _commit_subjects(message)
            # GitHub's squash merge appends " (#12)"; a pattern ending in $ still matches.
            candidates = subjects + [_PR_NUMBER.sub("", subject) for subject in subjects]
            if any(p.search(subject) for p in patterns for subject in candidates):
                ignored.append(subjects[-1])
            else:
                kept.append(message)
        messages = kept
    if not messages:
        if out is not None:   # the report never runs, so say here what was left out
            for subject in ignored:
                out.say(f"  {subject}  ignored")
        raise Failure(
            EXIT_NOTHING_TO_RELEASE, "nothing_to_release",
            f"Only commits that ignore_commits leaves out since {label} ({len(ignored)}). "
            "Nothing to bump.",
            details={"ignored": ignored},
        )

    level, rows, found_conventional = _classify_commits(messages)
    return {
        "level": level,
        "since": since,
        "commits": [{"subject": subject, "level": detected} for subject, detected in rows],
        "conventional": found_conventional,
        "ignored": ignored,
    }


def _report_auto(out, auto):
    labels = {"major": "MAJOR", "minor": "minor", "patch": "patch", None: "-"}
    if auto["since"] is None:
        out.say("No tags found -- defaulting to patch.")
        return
    since = auto["since"]
    shown = since if not re.fullmatch(r"[0-9a-f]{40}", since) else f"the last version commit ({since[:7]})"
    out.say(f"Analyzing commits since {shown}...\n")
    for commit in auto["commits"]:
        summary = commit["subject"]
        short = (summary[:62] + "...") if len(summary) > 65 else summary
        out.say(f"  {short:<65}  {labels[commit['level']]}")
    for subject in auto.get("ignored", []):
        short = (subject[:62] + "...") if len(subject) > 65 else subject
        out.say(f"  {short:<65}  ignored")
    if not auto["conventional"]:
        out.say("\nNo conventional commits found -- defaulting to patch.")
    out.say(f"\nAuto-detected: {auto['level']}\n")


def _git_state():
    """HEAD sha and the set of tags, to tell whether the bump created anything to push."""
    head = _git("rev-parse", "HEAD").stdout.strip()
    tags = set(_git("tag", "--list").stdout.split())
    return head, tags


# --- argument handling -------------------------------------------------------

_OWN_FLAGS = {
    "--json": ("json", True),
    "--push": ("push", True),
    "--no-push": ("push", False),
    "--sync": ("sync", True),
    "--github-output": ("github_output", True),
    "--pr": ("pr", True),
    "--repair": ("repair", True),
    "--summary": ("summary", True),
}


def _own_flags(argv):
    """Take bump2v's own flags out of argv; the rest goes to the bumpversion core."""
    opts = {"json": False, "push": None, "sync": False, "github_output": False, "retry": 0,
            "compare_to": [], "pr": False, "repair": False, "summary": False}
    rest = []
    argv = list(argv)
    while argv:
        arg = argv.pop(0)
        if arg in _OWN_FLAGS:
            key, value = _OWN_FLAGS[arg]
            opts[key] = value
        elif arg == "--retry" or arg.startswith("--retry="):
            value = arg.partition("=")[2] if "=" in arg else (argv.pop(0) if argv else "")
            if not value.isdigit():
                raise Failure(EXIT_USAGE, "usage", f"--retry needs a number, got {value!r}",
                              hint="For example: --retry 3")
            opts["retry"] = int(value)
        elif arg == "--compare-to" or arg.startswith("--compare-to="):
            value = arg.partition("=")[2] if "=" in arg else (argv.pop(0) if argv else "")
            if not value or value.startswith("-"):
                raise Failure(EXIT_USAGE, "usage", "--compare-to needs a branch or commit",
                              hint="For example: bump2v check --compare-to origin/main")
            opts["compare_to"].append(value)
        else:
            rest.append(arg)
    if opts["json"]:
        rest = [arg for arg in rest if arg != "--list"]  # --list would print on stdout
    return opts, rest


def _positional_indexes(args):
    """Indexes of the positional arguments, skipping the values of options that take one."""
    indexes = []
    for i, arg in enumerate(args):
        previous = args[i - 1] if i > 0 else None
        if not arg.startswith("-") and previous not in core.OPTIONAL_ARGUMENTS_THAT_TAKE_VALUES:
            indexes.append(i)
    return indexes


def _light_config(args):
    """The [bumpversion] options as strings, read without the full core (which needs
    the part to bump). Empty if there is no readable config."""
    explicit = None
    if "--config-file" in args and args.index("--config-file") + 1 < len(args):
        explicit = args[args.index("--config-file") + 1]
    for arg in args:
        if arg.startswith("--config-file="):
            explicit = arg.partition("=")[2]
    try:
        config_file = core._determine_config_file(explicit)
        if config_file.endswith(".toml"):
            table = core._toml_table(config_file) or {}
            return {key: core._toml_value(value) for key, value in table.items()
                    if key not in ("files", "parts") and not isinstance(value, dict)}
        config = configparser.RawConfigParser()
        config.read(config_file, encoding="utf-8-sig")
        return dict(config.items("bumpversion")) if config.has_section("bumpversion") else {}
    except (configparser.Error, OSError, ValueError):
        return {}


def _part_names(args):
    """The version part names the config's `parse` regex defines (major, minor, patch, ...)."""
    parse = _light_config(args).get("parse", r"(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)")
    try:
        return set(re.compile(parse, re.VERBOSE).groupindex)
    except re.error:
        return {"major", "minor", "patch"}


def _select_command(args):
    """Split off the subcommand. `release` is a subcommand only when a part or `auto`
    follows it; on its own it is still the bump2version part named `release`."""
    if args and args[0] == "bump":
        return "bump", args[1:]
    if args and args[0] in ("plan", "show", "check", "init"):
        return args[0], args[1:]
    if args and args[0] == "release":
        rest = args[1:]
        positionals = [rest[i] for i in _positional_indexes(rest)]
        if positionals and (positionals[0] == "auto" or positionals[0] in _part_names(rest)):
            return "release", rest
        if not positionals and core._gives_new_version(rest):
            return "release", rest
    return "bump", args


# --- shared steps ------------------------------------------------------------

def _resolve_auto(args, out, since_commit=None, loose=False):
    """Replace a positional `auto` with the level Conventional Commits point to."""
    for i in _positional_indexes(args):
        if args[i] == "auto":
            auto = _detect_bump_level(args, out, since_commit, loose)
            _report_auto(out, auto)
            return args[:i] + [auto["level"]] + args[i + 1:], auto
        break
    return args, None


def _core_call(function, *args):
    """Call into the bumpversion core, turning its exceptions into Failures."""
    try:
        return function(*args)
    except WorkingDirectoryIsDirtyException as e:
        raise Failure(
            EXIT_DIRTY, "dirty_tree",
            "Working directory is not clean. Please commit or discard changes before bumping the version.",
            hint="Commit or stash the changes listed above, or pass --allow-dirty.",
        ) from e
    except VersionNotFoundException as e:
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "version_not_found", str(e),
            hint="Run `bump2v check` to see which files don't match current_version.",
        ) from e
    except UsageException as e:
        raise Failure(EXIT_USAGE, e.code, e.message, hint=e.hint) from e
    except NoCurrentVersionException as e:
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "no_current_version", e.message,
            hint="Run bump2v from the repository (it looks for the config here and in "
                 "the folders above), or write one with `bump2v init`.",
        ) from e
    except CommitFailedException as e:
        raise Failure(
            EXIT_ERROR, "commit_failed", e.message,
            hint="A git hook (pre-commit, commit-msg) or commit signing usually does this; "
                 "git's message is above. Fix that and run bump2v again. If the hook "
                 "shouldn't run on version commits, set commit_args = --no-verify.",
        ) from e
    except subprocess.CalledProcessError as e:
        raise Failure(
            EXIT_ERROR, "git_failed",
            "{} failed with exit code {}".format(" ".join(map(str, e.cmd)), e.returncode),
        ) from e
    except SystemExit as e:
        if e.code in (0, None):
            raise
        raise Failure(
            EXIT_USAGE if e.code == 2 else EXIT_ERROR, "usage" if e.code == 2 else "error",
            "Invalid arguments or config; see the message above.",
            hint="Run `bump2v --help`, or `bump2v <part> --help` for every option.",
        ) from e


def _first_positional(args):
    indexes = _positional_indexes(args)
    return args[indexes[0]] if indexes else None


def _ensure_ci_identity():
    """In CI, commit as the CI's bot when git has no identity, instead of failing
    with 'Please tell me who you are'."""
    if not os.environ.get("CI") or _git("config", "user.email").stdout.strip():
        return
    if os.environ.get("GITHUB_ACTIONS"):
        name, email = "github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com"
    else:
        name, email = "bump2v", "bump2v@users.noreply.github.com"
    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        os.environ.setdefault(key, name)
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        os.environ.setdefault(key, email)


def _version_commit_regex(args):
    message = _light_config(args).get("message", "Bump version: {current_version} → {new_version}")
    return _template_regex(message.strip().splitlines()[0])


def _sync(out, args, allow_released=False):
    """Fast-forward the checked-out branch to its remote tip before bumping.

    In CI the checkout is the commit that triggered the run; when runs overlap, the
    branch has often moved on (another run's version commit), and a bump made on the
    old commit can't be pushed. Fast-forward only: nothing local is ever discarded.
    """
    branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if not branch:
        raise Failure(EXIT_PUSH_FAILED, "detached_head",
                      "--sync needs a branch checked out, but HEAD is detached.",
                      hint="Check out the branch to release (in GitHub Actions, run on push "
                           "events, not pull_request).")
    # Read the upstream from the branch config, not @{u}: @{u} fails when the upstream's
    # remote-tracking ref hasn't been fetched yet (a fresh CI checkout), and then
    # `rev-parse --abbrev-ref` prints "@{u}" itself.
    remote = _git("config", f"branch.{branch}.remote").stdout.strip() or "origin"
    merge = _git("config", f"branch.{branch}.merge").stdout.strip()
    remote_branch = merge.removeprefix("refs/heads/") if merge.startswith("refs/heads/") else branch
    tip = f"{remote}/{remote_branch}"
    for attempt in range(1, _PUSH_TRIES + 1):
        fetch = _git("fetch", "--quiet", "--tags", remote,
                     f"+refs/heads/{remote_branch}:refs/remotes/{tip}")
        if fetch.returncode == 0 or _push_error(fetch.stderr)[0] != "unreachable" \
                or attempt == _PUSH_TRIES:
            break
        out.say(f"Couldn't reach {remote}; trying again ({attempt}/{_PUSH_TRIES - 1}).")
        time.sleep(3 * attempt)
    if fetch.returncode != 0:
        raise Failure(EXIT_ERROR, "fetch_failed",
                      f"git fetch {remote} {remote_branch} failed: {fetch.stderr.strip()}",
                      retryable=True)

    head = _git("rev-parse", "HEAD").stdout.strip()
    tip_sha = _git("rev-parse", tip).stdout.strip()
    if head != tip_sha:
        if _git("merge-base", "--is-ancestor", "HEAD", tip).returncode == 0:
            if _git("merge", "--ff-only", "--quiet", tip).returncode != 0:
                raise Failure(EXIT_ERROR, "sync_failed", f"Could not fast-forward {branch} to {tip}.")
            out.say(f"Synced {branch} to {tip} ({tip_sha[:7]}).")
        elif _git("merge-base", "--is-ancestor", tip, "HEAD").returncode != 0:
            raise Failure(EXIT_ERROR, "diverged", f"{branch} and {tip} have diverged.",
                          hint="Rebase onto the remote first: git pull --rebase.")
        # else: local commits the remote doesn't have yet; they go out with this release.

    if not allow_released:
        _check_released_tip(out, args, branch, remote)


def _check_released_tip(out, args, branch, remote):
    """Stop (exit 7) when the branch tip is already a version commit."""
    subject = _git("log", "-1", "--format=%s").stdout.strip()
    if _version_commit_regex(args).match(subject):
        missing = _missing_release_tag(args, remote)
        if missing:
            name, version, local = missing
            fix = (f"push it: git push {remote} refs/tags/{name}" if local
                   else "tag it: bump2v --tag-only") + " (repair = True does this for you)"
            out.say(f"warning: {branch} is at the version commit for {version}, but its tag "
                    f"{name} isn't on {remote}. A push that landed the commit but not the tag "
                    f"leaves this; {fix}")
        raise Failure(EXIT_NOTHING_TO_RELEASE, "already_released",
                      f"{branch} is already at a version commit ({subject}). Nothing to release.")


def _missing_release_tag(args, remote):
    """(tag, version, in this clone) when tagging is on and `remote` hasn't got the tag for
    current_version."""
    config = _light_config(args)
    tags_on = configparser.RawConfigParser.BOOLEAN_STATES.get(
        str(config.get("tag", "False")).strip().lower(), False)
    template = config.get("tag_name", "v{new_version}")
    current = config.get("current_version")
    if not tags_on or not current or _PLACEHOLDER.findall(template) != ["{new_version}"]:
        return None
    name = template.replace("{new_version}", str(current))
    listed = _git("ls-remote", "--tags", remote, f"refs/tags/{name}")
    if listed.returncode != 0 or listed.stdout.strip():
        return None
    local = _git("rev-parse", "-q", "--verify", f"refs/tags/{name}").returncode == 0
    return name, str(current), local


def _undo_local_release(before, after):
    """Drop the version commit and tag this run just made, before trying again.

    Only ever removes what this run created: the tags that weren't there before,
    and HEAD only when its parent is the commit we started from.
    """
    for tag in sorted(after[1] - before[1]):
        _git("tag", "-d", tag)
    if after[0] != before[0]:
        if _git("rev-parse", after[0] + "^").stdout.strip() != before[0]:
            raise Failure(EXIT_PUSH_FAILED, "push_rejected",
                          "The push was rejected and HEAD has moved unexpectedly, so the "
                          "version commit can't be undone safely for a retry.")
        _git("reset", "--keep", before[0])


def _write_github_output(out, values):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        out.say("warning: --github-output: GITHUB_OUTPUT is not set, so no outputs were written.")
        return
    with open(path, "a", encoding="utf-8") as f:
        for key, value in values.items():
            if isinstance(value, bool):
                value = "true" if value else "false"
            f.write(f"{key}={'' if value is None else value}\n")


def _push_enabled(plan, opts):
    if opts["push"] is not None:
        return opts["push"]
    return bool(plan.defaults.get("push", True))


def _check_tag_is_free(plan):
    if plan.vcs is Git and plan.args.tag:
        name = plan.tag_name()
        taken = _tag_commit(name)
        if taken:
            if _git("merge-base", "--is-ancestor", taken, "HEAD").returncode != 0:
                raise Failure(
                    EXIT_TAG_EXISTS, "tag_exists",
                    f"Tag {name} already exists, on a commit that isn't on this branch "
                    f"({taken[:7]}): a release whose push failed can leave one. Nothing was changed.",
                    hint="repair = True in the config (or --repair) releases the next free "
                         "version instead and leaves the tag alone. Don't delete a tag that "
                         "may have published.",
                )
            raise Failure(
                EXIT_TAG_EXISTS, "tag_exists", f"Tag {name} already exists.",
                hint="current_version in the config may be behind the latest release: "
                     "compare it with `git tag --list`, or delete the tag if it was made by mistake.",
            )


def _payload(plan, part, auto, push_enabled, before=None, after=None, pushed=False):
    args = plan.args
    commit_enabled = bool(plan.vcs) and bool(args.commit)
    tag_enabled = bool(plan.vcs) and bool(args.tag)
    tag_name = plan.tag_name() if tag_enabled else None
    committed = before is not None and after is not None and after[0] != before[0]
    return {
        "dry_run": bool(args.dry_run),
        "current_version": args.current_version,
        "new_version": args.new_version,
        "part": part,
        "auto": auto,
        "files": [
            {"path": c.path, "changed": c.changed, "matches": c.matches}
            for c in plan.changes
        ],
        "config_file": plan.config_file if plan.config_file_exists else None,
        "commit": {
            "enabled": commit_enabled,
            "message": plan.commit_message() if commit_enabled else None,
            "sha": after[0] if committed else None,
        },
        "tag": {
            "enabled": tag_enabled,
            "name": tag_name,
            "created": bool(after and before and tag_name in after[1] - before[1]),
        },
        "push": {"enabled": push_enabled, "pushed": pushed},
    }


_UNREACHABLE = ("could not resolve host", "couldn't resolve host", "connection refused",
                "connection timed out", "operation timed out", "network is unreachable",
                "no route to host", "failed to connect", "connection reset",
                "the remote end hung up unexpectedly", "rpc failed", "early eof",
                "unexpected disconnect", "returned error: 500", "returned error: 502",
                "returned error: 503", "returned error: 504", "internal server error",
                "bad gateway", "service unavailable", "gateway time-out", "gateway timeout",
                "tls connection", "ssl_read", "gnutls")
_REFUSED = ("permission", "denied", "403", "401", "authentication", "could not read username",
            "terminal prompts disabled", "host key verification failed")
# Branch rules, by host: GitHub's classic protection (GH006) and rulesets (GH013), GitLab's
# protected branches, Bitbucket's branch restrictions, and Azure DevOps branch policies.
_PROTECTED = ("gh006", "gh013", "protected branch", "repository rule violations",
              "changes must be made through a pull request", "required status check",
              "not allowed to push code to protected branches", "branch restriction",
              "tf402455", "pushes to this branch are not permitted", "cannot update this protected ref")
_UNSIGNED = ("must have verified signatures", "must have valid signatures", "unsigned commit",
             "commits must be signed", "signature verification")


def _push_error(stderr, stdout=""):
    """Why a push failed, from what git printed: (reason, the line that says so).

    reason is remote_ahead, tag_exists, unsigned_commits, protected_branch, no_upstream,
    no_remote, permission_denied, unreachable or None (anything else).
    """
    text = f"{stdout}\n{stderr}"
    lines = [line.strip() for line in text.splitlines()
             if line.strip() and not line.startswith("To ") and line.strip() not in ("remote:", "Done")]
    lowered = text.lower()

    def said(markers):
        for line in lines:
            if any(marker in line.lower() for marker in markers):
                return line.removeprefix("remote: ").strip()
        return lines[0] if lines else "no reason given"

    if "[rejected]" in text and "(already exists)" in text:
        return "tag_exists", said(("already exists",))
    if any(marker in lowered for marker in _UNSIGNED):
        return "unsigned_commits", said(_UNSIGNED)
    if any(marker in lowered for marker in _PROTECTED):
        return "protected_branch", said(_PROTECTED)
    if "[rejected]" in text and ("fetch first" in text or "non-fast-forward" in text):
        return "remote_ahead", said(("fetch first", "non-fast-forward"))
    if "has no upstream branch" in lowered:
        return "no_upstream", said(("no upstream",))
    if "no configured push destination" in lowered or "does not appear to be a git repository" in lowered:
        return "no_remote", said(("push destination", "not appear"))
    if any(marker in lowered for marker in _REFUSED):
        return "permission_denied", said(_REFUSED)
    if any(marker in lowered for marker in _UNREACHABLE):
        return "unreachable", said(_UNREACHABLE)
    return None, lines[0] if lines else "no reason given"


def _push_preflight():
    """Would the push go through? A dry run of the same `git push` bump2v makes: the
    remote checks that this identity may push and that the branch hasn't moved on.
    Branch protection rules are checked only by a real push, so they can't show here.

    Returns {"ok", "code", "message"}; changes nothing (no hooks, no prompts).
    """
    branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if not branch:
        return {"ok": False, "code": "detached_head",
                "message": "HEAD is detached, so there is no branch to push."}
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if not any(env.get(name) for name in ("GIT_SSH_COMMAND", "GIT_SSH")) \
            and not _git("config", "core.sshCommand").stdout.strip():
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    try:
        push = subprocess.run(["git", "push", "--dry-run", "--no-verify", "--porcelain"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, timeout=30)
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": "remote_unreachable",
                "message": "The remote didn't answer within 30 seconds, so the push wasn't tested."}
    if push.returncode == 0:
        return {"ok": True, "code": None, "message": None}
    reason, said = _push_error(push.stderr, push.stdout)
    if reason == "remote_ahead":
        return {"ok": False, "code": "remote_ahead",
                "message": f"The remote branch has commits that {branch} doesn't, so the push "
                           "would be rejected. Bump with --sync (or --retry 3 in CI) to start "
                           "from the remote tip."}
    if reason == "no_upstream":
        return {"ok": False, "code": "no_upstream",
                "message": f"{branch} has no upstream branch, so the push would fail. Set one "
                           f"(git branch --set-upstream-to origin/{branch}), or pass --no-push."}
    if reason == "no_remote":
        return {"ok": False, "code": "no_remote",
                "message": "There is no remote to push to. Add one, or pass --no-push."}
    if reason in ("permission_denied", "protected_branch", "unsigned_commits"):
        return {"ok": False, "code": "push_refused",
                "message": f"The remote refused a test push ({said}). Check that this identity "
                           "may push (in GitHub Actions: permissions: contents: write)."}
    if reason == "unreachable":
        return {"ok": False, "code": "remote_unreachable",
                "message": f"Couldn't reach the remote ({said}), so the push wasn't tested."}
    return {"ok": False, "code": "push_check_failed",
            "message": f"A test push failed ({said})."}


def _warn_multiple_matches(plan, out):
    for change in plan.changes:
        if change.matches > 1:
            out.say(
                f"warning: {change.path}: the search matches {change.matches} places and "
                "all of them are replaced. Set replace_all = False in its section to "
                "bump only the first."
            )


# --- commands ----------------------------------------------------------------

def _guard_tag_only(args):
    """--tag-only tags HEAD as current_version: refuse when that tag exists, and allow a
    [skip ci] version commit at HEAD (the guard below) when it is the one without its tag."""
    config = _light_config(args)
    template = config.get("tag_name", "v{new_version}")
    current = config.get("current_version")
    name = (template.replace("{new_version}", str(current))
            if current and _PLACEHOLDER.findall(template) == ["{new_version}"] else None)
    if name and _git("rev-parse", "-q", "--verify", f"refs/tags/{name}").returncode == 0:
        raise Failure(
            EXIT_TAG_EXISTS, "tag_exists", f"Tag {name} already exists.",
            hint=f"If it isn't on the remote yet, push it: git push {_default_remote() or 'origin'} "
                 f"refs/tags/{name}",
        )
    if not name:
        _guard_version_commit()


def _guard_version_commit():
    latest = _git("log", "-1", "--pretty=%B").stdout.strip()
    if (
        latest.startswith("Version Updated:") or latest.startswith("Bump version:")
    ) and "[skip ci]" in latest:
        raise Failure(
            EXIT_NOTHING_TO_RELEASE, "nothing_to_release",
            "Bump version rejected. 😿 There are no changes to the code.",
            hint="HEAD is already a version commit; make a change first.",
        )


# --- repair (repair = True, --repair) -----------------------------------------
#
# Off by default: each repair releases a version, or pushes a tag, that the same run
# without it wouldn't. Off, these cases keep their 1.13 results, with a warning or a
# hint that names the fix.

_SKIP_TRIES = 10


def _repair_on(args, opts):
    return bool(opts.get("repair")) or _config_bool(_light_config(args), "repair")


def _flags(args):
    positions = set(_positional_indexes(args))
    return [a for i, a in enumerate(args) if i not in positions]


def _tag_commit(name):
    shown = _git("rev-parse", "-q", "--verify", f"refs/tags/{name}^{{commit}}")
    return shown.stdout.strip() if shown.returncode == 0 else None


def _repair_target(args, out, repair):
    """The version this release should get when the next one would be wrong:

    - current_version is behind a release tagged on this branch (a merge took an old
      config back), so the release would sort below it: bump from that release instead.
      Only a tag whose commit has that version in this config counts.
    - the next version's tag is taken by a commit that isn't on this branch (a release
      whose push failed, another branch): step past it with the same part, never past
      a major, and never deleting or moving the tag, which may have published.

    Returns (args, repaired): args gains --new-version when repair changes the version.
    With repair off it only warns, and args stay as they are.
    """
    part = _first_positional(args)
    if part is None or "--new-version" in args or any(a.startswith("--new-version=") for a in args) \
            or not Git.is_usable():
        return args, []
    # The release reads the config again, so its warnings (unsupported options, ...) are
    # printed once, there.
    quiet = core.logger.disabled, core.logger_list.disabled
    core.logger.disabled = core.logger_list.disabled = True
    try:
        settings = _settings(_flags(args))
    except Failure:
        return args, []
    finally:
        core.logger.disabled, core.logger_list.disabled = quiet
    version, current = settings.current_version, settings.known_args.current_version
    order = list(settings.version_config.order())
    if version is None or part not in order or not settings.defaults.get("tag"):
        return args, []

    def serialize(v):
        return settings.version_config.serialize(v, _base_context())

    def bumped(v):
        try:
            return v.bump(part, order)
        except Exception:  # a values part at its last value
            return None

    repaired, base = [], version
    ahead, _ = _newer_tags(settings, version)
    if ahead and _version_or_none(ahead["name"], _config_path(args)) == ahead["version"]:
        target = bumped(settings.version_config.parse(ahead["version"]))
        if target is None:
            return args, []
        if repair:
            base = settings.version_config.parse(ahead["version"])
            repaired.append({"action": "realigned", "tag": ahead["name"], "from": current,
                             "to": serialize(target)})
            out.say(f"Repair: {ahead['name']} is on this branch, above current_version {current} "
                    f"(a merge may have taken an older config back); releasing {serialize(target)} "
                    "from it.")
        else:
            out.say(f"warning: {ahead['name']} is on this branch, above current_version {current}, "
                    f"so this release sorts below it. To release from {ahead['version']}: "
                    f"bump2v release --new-version {serialize(target)} (or repair = True).")
    target = bumped(base)
    if target is None:
        return args, []
    first = serialize(target)
    name = _render_tag(settings, first, target)
    head = _git("rev-parse", "HEAD").stdout.strip()
    taken = _tag_commit(name) if name else None
    if repair and taken and "--no-tag" not in args \
            and _git("merge-base", "--is-ancestor", taken, head).returncode != 0 and part != order[0]:
        for _ in range(_SKIP_TRIES):
            target = bumped(target)
            if target is None:
                break
            candidate = _render_tag(settings, serialize(target), target)
            if not _tag_commit(candidate):
                repaired.append({"action": "skipped", "tag": name, "to": serialize(target)})
                out.say(f"Repair: {name} is taken by a commit that isn't on this branch ({taken[:7]}, "
                        f"a release whose push failed leaves one); releasing {serialize(target)} "
                        "instead. The tag stays as it is.")
                break
    if not repaired:
        return args, []
    return [*args, "--new-version", repaired[-1]["to"]], repaired


def _finish_release(out, args, opts, part):
    """repair: the branch tip is the version commit for current_version, but its tag never
    reached the remote. Tag it (or use the tag this clone has) and push the branch and the
    tag together, as the release would have, so the tag never lands without its commit."""
    config = _light_config(args)
    push = opts["push"] if opts["push"] is not None else _config_bool(config, "push", True)
    if not push or "--dry-run" in args or "--no-tag" in args or not Git.is_usable():
        return None
    found = _merged_release(args)
    head = _git("rev-parse", "HEAD").stdout.strip()
    if not found or not found["recognized"] or found["sha"] != head:
        return None
    _attach_ci_branch(out)
    target = _require_push_target(True)
    name, version = found["tag"], found["version"]
    out.say(f"Repair: {version} is committed, but its tag {name} never reached {target.remote}; "
            "finishing that release.")
    created = _make_release_tag(args, found)
    status, reason, said = _push_branch_and_tags(out, target, [name])
    if status != "ok":
        if created and status != "tags_failed":
            _git("tag", "-d", name)
        if status == "rejected":
            raise Failure(EXIT_PUSH_FAILED, "push_rejected",
                          f"Couldn't finish {version}: {target.remote}/{target.branch} has commits "
                          "this checkout doesn't, so the version commit can't be pushed with its tag.",
                          hint="Run again with --sync (in CI, --retry 3).", retryable=True,
                          reason="remote_ahead")
        raise Failure(EXIT_PUSH_FAILED, "push_failed",
                      f"Couldn't finish {version}: the push of {target.branch} and {name} failed ({said}).",
                      hint=f"Fix what git reported, then run again, or push them: {target.command([name])}",
                      retryable=reason == "unreachable", reason=reason)
    out.say(f"Released {version}: pushed its version commit ({head[:7]}) with the tag {name}.")
    payload = {
        "dry_run": False, "current_version": found["previous_version"],
        "new_version": version, "part": part, "auto": None, "files": [],
        "config_file": None,
        "commit": {"enabled": True, "message": None, "sha": head},
        "tag": {"enabled": True, "name": name, "created": created},
        "push": {"enabled": True, "pushed": True},
        "repaired": [{"action": "tagged", "tag": name, "to": version}],
    }
    if opts["github_output"]:
        _write_github_output(out, {
            "version": version, "previous_version": found["previous_version"],
            "tag": name, "sha": head, "bumped": True, "pushed": True})
    return payload


def cmd_plan(args, opts, out):
    pr_mode = _pr_mode(args, opts)
    if pr_mode:
        _require_pr_tags(args)
    found = _merged_release(args) if pr_mode and Git.is_usable() else None
    merged = found if found and found["recognized"] else None
    released = {k: merged[k] for k in ("tag", "version", "previous_version", "sha")} if merged else None
    if merged:
        out.data(f"release: {merged['version']} is merged; the next release run tags "
                 f"{merged['sha'][:7]} as {merged['tag']}")
    elif found:
        _warn_untagged(out, found, _default_remote() or "origin")
    try:
        args, auto = _resolve_auto(args, out, merged["sha"] if merged else None, loose=pr_mode)
    except Failure as failure:
        if not merged or failure.exit_code != EXIT_NOTHING_TO_RELEASE:
            raise
        out.data("pull request: none; nothing new since the merged release")
        return {"dry_run": True, "mode": "pull_request", "pull_request": None, "released": released}
    args, repaired = _repair_target(args, out, _repair_on(args, opts))
    plan = _core_call(core.compute_plan, [*args, "--no-tag"] if pr_mode else args)
    _check_tag_is_free(plan)
    push = _push_enabled(plan, opts)
    payload = _payload(plan, _first_positional(args), auto, push)
    payload["dry_run"] = True
    if repaired:
        payload["repaired"] = repaired
    if pr_mode:
        from bump2v.pullrequest import RELEASE_BRANCH
        branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
        target = _push_target(branch) if branch else None
        base = target.branch if isinstance(target, _Target) else branch or None
        tag_name = _render_tag(plan, plan.args.new_version, None) \
            if _config_bool(_light_config(args), "tag") else None
        payload["mode"] = "pull_request"
        payload["pull_request"] = {"branch": RELEASE_BRANCH.format(base=base) if base else None,
                                   "base": base}
        payload["released"] = released
        payload["tag"] = {"enabled": bool(tag_name), "name": tag_name, "created": False}

    part = payload["part"] or "--new-version"
    out.data(f"{payload['current_version']} → {payload['new_version']}  ({part})")
    for f in payload["files"]:
        note = f"{f['matches']} match" + ("es" if f["matches"] != 1 else "")
        out.data(f"  {f['path']:<40} {note}")
    if payload["config_file"]:
        out.data(f"  {payload['config_file']:<40} current_version")
    commit, tag = payload["commit"], payload["tag"]
    preflight = None
    if push and commit["enabled"] and plan.vcs is Git and not pr_mode:
        preflight = _push_preflight()
    payload["push"]["preflight"] = preflight
    out.data(f"commit: {commit['message'] if commit['enabled'] else 'no'}")
    if pr_mode:
        pull = payload["pull_request"]
        out.data(f"tag:    {tag['name'] + ' (once the pull request is merged)' if tag['enabled'] else 'no'}")
        out.data(f"push:   {pull['branch']}, in a pull request into {pull['base']}"
                 + (" (checked)" if preflight and preflight["ok"] else ""))
    else:
        out.data(f"tag:    {tag['name'] if tag['enabled'] else 'no'}")
        out.data(f"push:   {'yes' if push and commit['enabled'] else 'no'}"
                 + (" (checked)" if preflight and preflight["ok"] else ""))
    if preflight and not preflight["ok"]:
        out.say(f"warning: push: {preflight['message']}")
    _warn_multiple_matches(plan, out)
    return payload


def cmd_bump(args, opts, out):
    if "--tag-only" not in args and (opts["pr"] or (opts["push"] is not False and _pr_mode(args, opts))):
        try:
            return _release_pull_request(args, opts, out)
        except Failure as failure:
            if opts["github_output"] and failure.exit_code == EXIT_NOTHING_TO_RELEASE:
                _pull_request_outputs(out, opts, None, None, args)
            raise
    if "--tag-only" in args:
        push = opts["push"] is not False
        _guard_tag_only(args)
        if push and Git.is_usable():
            _attach_ci_branch(out)
        target = _require_push_target(push) if Git.is_usable() else None
        before = _git_state()
        _core_call(core.main, args)
        after = _git_state()
        pushed = _push_if_needed(out, push, False, before, after, target)
        return {"tag": {"created": sorted(after[1] - before[1])}, "push": {"pushed": pushed}}

    attempts = 1 + opts["retry"]
    sync = opts["sync"] or opts["retry"] > 0
    repair = _repair_on(args, opts)
    try:
        if not repair:
            _guard_version_commit()
        if sync:
            _attach_ci_branch(out)  # --sync needs the branch, whatever else this run does
        for attempt in range(1, attempts + 1):
            try:
                return _bump_once(args, opts, out, sync, attempt, attempt == attempts, repair)
            except _Retry as retry:
                if attempt == attempts:
                    raise retry.failure
                out.say(f"Another change reached the remote first; retrying "
                        f"({attempt}/{attempts - 1}).")
                time.sleep(2 * attempt)
    except Failure as failure:
        if opts["github_output"] and failure.exit_code == EXIT_NOTHING_TO_RELEASE:
            config = _light_config(args)
            _write_github_output(out, {
                "version": config.get("current_version"),
                "previous_version": config.get("current_version"),
                "tag": "", "sha": _git("rev-parse", "HEAD").stdout.strip(),
                "bumped": False, "pushed": False,
            })
        raise


class _Retry(Exception):
    def __init__(self, failure):
        super().__init__(failure.message)
        self.failure = failure


def _bump_once(args, opts, out, sync, attempt, last=True, repair=False):
    if sync:
        _sync(out, args, allow_released=repair)
    if repair:
        # The checks the plain run makes first, here at the synced tip, after a release
        # whose tag never landed is finished.
        finished = _finish_release(out, args, opts, _first_positional(args))
        if finished:
            finished["attempts"] = attempt
            return finished
        if sync:
            branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
            _check_released_tip(out, args, branch, _default_remote() or "origin")
        _guard_version_commit()
    args, auto = _resolve_auto(args, out)
    args, repaired = _repair_target(args, out, repair)
    plan = _core_call(core.compute_plan, args)
    _check_tag_is_free(plan)
    push = _push_enabled(plan, opts)
    target = None
    if push and plan.vcs is Git and not plan.args.dry_run and (plan.args.commit or plan.args.tag):
        if not sync:
            _attach_ci_branch(out)
        target = _require_push_target(push)

    out.say(f"Bumping to version: {plan.args.new_version}",
            f"📦 Bumping to version: {plan.args.new_version}")
    _ensure_ci_identity()
    before = _git_state()
    _core_call(core.apply_plan, plan)
    after = _git_state()
    if plan.args.dry_run:
        out.say(f"Would bump {plan.args.current_version} → {plan.args.new_version}.")
    else:
        out.say(f"Bumped {plan.args.current_version} → {plan.args.new_version}.",
                f"Yay! 😺🎉 Bump version accepted. {okay}")

    try:
        pushed = _push_if_needed(out, push, plan.args.dry_run, before, after, target)
    except Failure as failure:
        if sync and not last and (failure.code == "push_rejected" or failure.reason == "unreachable"):
            _undo_local_release(before, after)
            raise _Retry(failure) from failure
        raise

    payload = _payload(plan, _first_positional(args), auto, push, before, after, pushed)
    payload["attempts"] = attempt
    if repaired:
        payload["repaired"] = repaired
    if opts["github_output"] and not plan.args.dry_run:
        _write_github_output(out, {
            "version": payload["new_version"],
            "previous_version": payload["current_version"],
            "tag": payload["tag"]["name"] if payload["tag"]["created"] else "",
            "sha": after[0],
            "bumped": after != before,
            "pushed": pushed,
        })
    return payload


class _Target:
    """Where a release is pushed: the remote, the branch there, and whether to set it as
    the upstream (push.autoSetupRemote)."""

    def __init__(self, remote, branch, set_upstream=False):
        self.remote, self.branch, self.set_upstream = remote, branch, set_upstream

    def refspecs(self, tags):
        return [f"HEAD:refs/heads/{self.branch}", *(f"refs/tags/{tag}" for tag in tags)]

    def command(self, tags):
        return " ".join(["git push --atomic", self.remote, *self.refspecs(tags)])


def _push_target(branch):
    """Where `git push` would send `branch`: a _Target, None when it has nowhere to go, or
    "remote/branch" when it tracks a branch of another name that git wouldn't push to.

    The push names its refs (HEAD:refs/heads/<branch> and the new tag), so it doesn't
    depend on push.default or --follow-tags, which skips lightweight tags (tag_message
    left empty) and would push other annotated tags lying around.
    """
    remote = _git("config", f"branch.{branch}.remote").stdout.strip()
    merge = _git("config", f"branch.{branch}.merge").stdout.strip()
    push_remote = (_git("config", f"branch.{branch}.pushRemote").stdout.strip()
                   or _git("config", "remote.pushDefault").stdout.strip())
    push_default = _git("config", "push.default").stdout.strip()
    if remote and remote != "." and merge.startswith("refs/heads/"):
        upstream = merge.removeprefix("refs/heads/")
        if push_remote and push_remote != remote:
            return _Target(push_remote, branch)  # a fork setup: same-named branch there
        if push_default in ("current", "matching"):
            return _Target(remote, branch)
        if upstream == branch or push_default in ("upstream", "tracking"):
            return _Target(remote, upstream)
        # git's default (simple) won't push a branch to one of another name: `git checkout
        # -b feature origin/main` tracks main, and pushing there would publish the feature.
        return f"{remote}/{upstream}"
    remotes = _git("remote").stdout.split()
    fallback = push_remote or ("origin" if "origin" in remotes
                               else remotes[0] if len(remotes) == 1 else None)
    auto_setup = _git("config", "--bool", "push.autoSetupRemote").stdout.strip() == "true"
    if fallback and (auto_setup or push_default == "current"):
        return _Target(fallback, branch, set_upstream=auto_setup)
    if fallback and push_default == "matching" and _git(
            "rev-parse", "-q", "--verify", f"refs/remotes/{fallback}/{branch}").returncode == 0:
        return _Target(fallback, branch)
    return None


# Pull and merge request runs check out a merge commit, never the branch to release.
_CI_PULL_REQUEST = (
    ("GITHUB_HEAD_REF", None), ("CI_MERGE_REQUEST_IID", None), ("BITBUCKET_PR_ID", None),
    ("CHANGE_ID", None), ("SYSTEM_PULLREQUEST_PULLREQUESTID", None), ("CIRCLE_PR_NUMBER", None),
    ("BUILDKITE_PULL_REQUEST", "false"), ("TRAVIS_PULL_REQUEST", "false"),
    ("DRONE_PULL_REQUEST", None), ("CI_COMMIT_PULL_REQUEST", None),
)


_CI_TAG = ("CI_COMMIT_TAG", "BITBUCKET_TAG", "TAG_NAME", "CIRCLE_TAG", "BUILDKITE_TAG",
           "TRAVIS_TAG", "DRONE_TAG")


def _ci_branch():
    """(branch, variable) for the branch this CI run is for, when the CI says so; else
    (None, None). BUMP2V_BRANCH names it on any CI. (None, "pull_request") on a pull or
    merge request run."""
    env = os.environ
    if env.get("BUMP2V_BRANCH"):
        return env["BUMP2V_BRANCH"].removeprefix("refs/heads/"), "BUMP2V_BRANCH"
    if not any(env.get(name) for name in ("CI", "JENKINS_URL", "TF_BUILD", "BUILDKITE")):
        return None, None
    for name, not_set in _CI_PULL_REQUEST:
        value = env.get(name, "")
        if value and value != not_set:
            return None, "pull_request"
    if any(env.get(name) for name in _CI_TAG):
        return None, None  # a tag build: there is no branch to release
    if env.get("GITHUB_ACTIONS"):
        if env.get("GITHUB_REF_TYPE") == "branch" and env.get("GITHUB_REF_NAME"):
            return env["GITHUB_REF_NAME"], "GITHUB_REF_NAME"
        return None, None
    if env.get("BUILD_SOURCEBRANCH", "").startswith("refs/heads/"):  # Azure Pipelines
        return env["BUILD_SOURCEBRANCH"].removeprefix("refs/heads/"), "BUILD_SOURCEBRANCH"
    for name in ("CI_COMMIT_BRANCH", "BITBUCKET_BRANCH", "BRANCH_NAME", "CIRCLE_BRANCH",
                 "BUILDKITE_BRANCH", "TRAVIS_BRANCH", "DRONE_BRANCH"):
        if env.get(name):
            return env[name], name
    if env.get("GIT_BRANCH"):  # Jenkins without a multibranch job: origin/main
        branch = env["GIT_BRANCH"].removeprefix("refs/heads/")
        remotes = _git("remote").stdout.split()
        first, _, rest = branch.partition("/")
        return (rest if rest and (first in remotes or first == "origin") else branch), "GIT_BRANCH"
    return None, None


def _attach_ci_branch(out):
    """Most CI systems check out the commit of a run with a detached HEAD. Put the branch
    the CI names back on it (tracking origin/<branch>), so the release can be pushed."""
    if _git("symbolic-ref", "-q", "HEAD").returncode == 0:
        return
    branch, source = _ci_branch()
    if source == "pull_request":
        raise Failure(
            EXIT_PUSH_FAILED, "detached_head",
            "This is a pull request run: the CI checked out a merge commit, which isn't a "
            "branch a release can be pushed to. Nothing was changed.",
            hint="Release when the pull request is merged (on push to the branch), and run "
                 "`bump2v check` or `bump2v plan auto` on pull requests instead.",
        )
    if not branch:
        return
    if _git("check-ref-format", "--branch", branch).returncode != 0:
        return
    head = _git("rev-parse", "HEAD").stdout.strip()
    existing = _git("rev-parse", "-q", "--verify", f"refs/heads/{branch}")
    if existing.returncode == 0 and existing.stdout.strip() != head:
        raise Failure(
            EXIT_PUSH_FAILED, "detached_head",
            f"HEAD is detached, and the local branch {branch} ({source}) points at another "
            "commit, so bump2v won't move it. Nothing was changed.",
            hint=f"Check out {branch} before bumping (git checkout {branch}).",
        )
    remotes = _git("remote").stdout.split()
    remote = "origin" if "origin" in remotes else (remotes[0] if len(remotes) == 1 else None)
    if not remote:
        return
    # The variable names the branch of the run, not of the commit checked out (a job can
    # check out any commit), so the commit must be on that branch.
    fetched = _git("fetch", "--quiet", remote, f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}")
    if fetched.returncode != 0 or _git("merge-base", "--is-ancestor", "HEAD",
                                       f"refs/remotes/{remote}/{branch}").returncode != 0:
        out.say(f"HEAD ({head[:7]}) isn't on {remote}/{branch}, the branch {source} names, so "
                "bump2v won't release it as that branch.")
        return
    if _git("checkout", "-q", "-B", branch).returncode != 0:
        return
    if not _git("config", f"branch.{branch}.merge").stdout.strip():
        _git("config", f"branch.{branch}.remote", remote)
        _git("config", f"branch.{branch}.merge", f"refs/heads/{branch}")
    out.say(f"HEAD was detached at {head[:7]}; releasing {branch} (from {source}).")


def _require_push_target(push):
    """Before anything is written: where the release will be pushed, or a Failure that
    says what to fix. None when it won't be pushed."""
    if not push:
        return None
    branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if not branch:
        raise Failure(
            EXIT_PUSH_FAILED, "detached_head",
            "HEAD is detached, so there is no branch to push a release to. Nothing was changed.",
            hint="Check out the branch to release. On a CI that checks out a detached commit, "
                 "set BUMP2V_BRANCH to the branch name. In GitHub Actions, release on push "
                 "events, not pull_request. Or pass --no-push.",
        )
    target = _push_target(branch)
    if isinstance(target, str):
        upstream = target.partition("/")[2]
        raise Failure(
            EXIT_PUSH_FAILED, "upstream_mismatch",
            f"{branch} tracks {target}, a branch with another name, and git pushes a branch "
            "only to one of the same name. Nothing was changed.",
            hint=f"Release from {upstream} itself (git checkout {upstream}), or give {branch} its "
                 f"own remote branch (git push -u {target.partition('/')[0]} {branch}). To release "
                 f"{branch} onto {upstream} on purpose, set push.default = upstream.",
        )
    if target is None:
        if not _git("remote").stdout.split():
            raise Failure(EXIT_PUSH_FAILED, "no_remote",
                          "There is no remote to push the release to. Nothing was changed.",
                          hint="Add one (git remote add origin <url>), or pass --no-push.")
        raise Failure(
            EXIT_PUSH_FAILED, "no_upstream",
            f"{branch} has no upstream branch, so bump2v doesn't know where to push the "
            "release. Nothing was changed.",
            hint=f"Push the branch once with git push -u origin {branch} (or set it: git branch "
                 f"--set-upstream-to origin/{branch}), or pass --no-push.",
        )
    return target


def _later_target(target):
    """Where a push that was left for later goes, for the command bump2v prints: it names
    the branch and the tags, as the release's own push does (--follow-tags would skip a
    lightweight tag)."""
    if target is not None:
        return target
    branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    found = _push_target(branch) if branch else None
    if isinstance(found, _Target):
        return found
    return _Target(_default_remote() or "origin", branch or "<branch>")


def _push_if_needed(out, push, dry_run, before, after, target=None):
    # Push only what this run created: a dry run, `commit = False` or `--no-commit`
    # leaves HEAD and the tags unchanged, and pushing then would publish unrelated
    # local commits.
    if dry_run:
        out.say("Dry run: nothing committed, nothing pushed.")
        return False
    if after == before:
        out.say("Nothing was committed or tagged, so nothing to push.")
        return False
    tags = sorted(after[1] - before[1])
    if not push:
        out.say("Not pushing (push is off). Push later with: " + _later_target(target).command(tags))
        return False
    target = target or _require_push_target(push)
    status, reason, said = _push_branch_and_tags(out, target, tags)
    if status == "ok":
        out.say("Pushed.", f"Yay! 😺🎉 Push successful. {okay}")
        return True
    if status == "rejected":
        raise Failure(
            EXIT_PUSH_FAILED, "push_rejected",
            "The remote branch moved on (another run or person pushed first), so the push "
            "was rejected. The version commit and tag are local only.",
            hint="Run again with --sync (or --retry 3 in CI), which bumps from the remote tip.",
            retryable=True, reason="remote_ahead",
        )
    where = f"{target.remote}/{target.branch}"
    if status == "tags_failed":
        raise Failure(
            EXIT_PUSH_FAILED, "push_failed",
            f"The version commit is on {where}, but its tag didn't get there ({said}).",
            hint="Push the tag: git push " + " ".join([target.remote, *target.refspecs(tags)[1:]]),
            retryable=True, reason="tag_not_pushed",
        )
    undo = " && ".join([f"git tag -d {' '.join(tags)}"] * bool(tags)
                       + ["git reset --keep HEAD~1"] * (after[0] != before[0]))
    local = (f"Nothing reached {target.remote}; the version commit and tag are local. Push "
             f"them once that's fixed ({target.command(tags)}), or undo them ({undo}).")
    if reason == "protected_branch":
        message, hint = (
            f"A branch rule on {where} doesn't let this identity push ({said}).",
            "Add the identity that releases to the rule's bypass list (GitHub: the ruleset's "
            "bypass list, or a GitHub App or deploy key on it; GitLab: Settings > Repository > "
            "Protected branches; Bitbucket: the branch restriction's exempt users). "
            + local)
    elif reason == "unsigned_commits":
        message, hint = (
            f"{where} accepts only signed commits, and the version commit isn't signed ({said}).",
            "Give the identity that releases a signing key the host knows (git config "
            "commit.gpgsign true; for tags, sign_tags = True), or add it to the rule's bypass "
            "list. " + local)
    elif reason == "permission_denied":
        message, hint = (
            f"{target.remote} refused the push: this identity may not push ({said}).",
            "In GitHub Actions, give the job permissions: contents: write. On GitLab, push with "
            "a token that has write_repository. Elsewhere, check the credentials git uses. "
            + local)
    elif reason == "tag_exists":
        message, hint = (
            f"The tag is already on {target.remote} ({said}), though not in this clone.",
            "current_version is behind the last release: fetch the tags (git fetch --tags) and "
            "run `bump2v check`. " + local)
    elif reason == "unreachable":
        message, hint = (f"Couldn't reach {target.remote} after 3 tries ({said}).", local)
    else:
        message, hint = (f"The push to {where} failed ({said}).",
                         "Fix what git reported above. " + local)
    raise Failure(EXIT_PUSH_FAILED, "push_failed", message, hint=hint,
                  retryable=reason == "unreachable", reason=reason)


_PUSH_TRIES = 3


_OPEN_ONE_YOURSELF = re.compile(r"^remote:\s*(Create a pull request|To create a merge request|"
                                r"Create pull request) for ")


def _without_open_hints(text):
    """Git's output without the host's "Create a pull request for ... by visiting <url>"
    lines, for a push whose pull request bump2v opens itself (they'd say to do it by hand)."""
    lines = text.splitlines(keepends=True)
    kept, dropped, url_next = [], False, False
    for line in lines:
        if _OPEN_ONE_YOURSELF.match(line):
            dropped = url_next = True
            continue
        if url_next and line.startswith("remote:") and "://" in line:
            url_next = False
            continue
        url_next = False
        kept.append(line)
    if dropped:   # the blank "remote:" lines around the hint
        kept = [line for line in kept if line.strip() != "remote:"]
    return "".join(kept)


def _run_push(out, command, opens_pull_request=False):
    """Run a push, trying again (up to 3 tries) when the network or the host failed."""
    for attempt in range(1, _PUSH_TRIES + 1):
        push = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="replace")
        shown = push.stdout + push.stderr
        sys.stderr.write(_without_open_hints(shown) if opens_pull_request else shown)
        if push.returncode == 0:
            return push, None, None
        reason, said = _push_error(push.stderr, push.stdout)
        if reason != "unreachable" or attempt == _PUSH_TRIES:
            return push, reason, said
        out.say(f"Couldn't reach the remote ({said}); trying again ({attempt}/{_PUSH_TRIES - 1}).")
        time.sleep(3 * attempt)
    return push, reason, said  # pragma: no cover


def _push_branch_and_tags(out, target, tags):
    """Push the branch and its new tag together, or neither.

    A plain `git push --follow-tags` sends the tag even when the branch is rejected
    (another run pushed first, a branch rule), leaving a tag on the remote for a
    commit that isn't on any branch; the next bump to that version then fails.

    Returns (status, reason, said): status is ok, rejected (the remote branch moved on),
    tags_failed (the branch landed, its tag didn't) or failed.
    """
    base = ["git", "push"] + (["--set-upstream"] if target.set_upstream else [])
    refspecs = target.refspecs(tags)
    push, reason, said = _run_push(out, [*base, "--atomic", target.remote, *refspecs])
    if push.returncode == 0:
        return "ok", None, None
    if "does not support --atomic" not in push.stderr:
        return ("rejected" if reason == "remote_ahead" else "failed"), reason, said
    # The remote can't do atomic pushes: push the branch first, the tags only once it landed.
    push, reason, said = _run_push(out, [*base, target.remote, refspecs[0]])
    if push.returncode != 0:
        return ("rejected" if reason == "remote_ahead" else "failed"), reason, said
    if len(refspecs) > 1:
        push, reason, said = _run_push(out, ["git", "push", target.remote, *refspecs[1:]])
        if push.returncode != 0:
            return "tags_failed", reason, said
    return "ok", None, None


def _settings(args):
    return _core_call(core.load_settings, args)


def _base_context():
    return dict(
        list(core.time_context.items())
        + list(core.prefixed_environ().items())
        + list(core.special_char_context.items())
    )


def _render_tag(settings, version_string, version):
    template = settings.defaults.get("tag_name", "v{new_version}")
    context = _base_context()
    context.update({"current_version": version_string, "new_version": version_string})
    if version is not None:
        context.update({"current_" + p: version[p].value for p in version})
        context.update({"new_" + p: version[p].value for p in version})
    try:
        return template.format(**context)
    except (KeyError, IndexError, ValueError):
        return None


def cmd_show(args, opts, out):
    positions = _positional_indexes(args)
    fields = [args[i] for i in positions]
    flags = [a for i, a in enumerate(args) if i not in positions]
    settings = _settings(flags)
    version = settings.current_version
    defaults = settings.defaults

    nxt = {}
    if version is not None:
        order = list(settings.version_config.order())
        for part in order:
            try:
                nxt[part] = settings.version_config.serialize(
                    version.bump(part, order), _base_context()
                )
            except Exception:  # a values-part at its last value, an incomplete format...
                continue

    info = {
        "current_version": settings.known_args.current_version,
        "config_file": settings.config_file if settings.config_file_exists else None,
        "files": [f.path for f in settings.files],
        "commit": bool(defaults.get("commit", False)),
        "tag": bool(defaults.get("tag", False)),
        "tag_name": _render_tag(settings, settings.known_args.current_version, version),
        "push": bool(defaults.get("push", True)),
        "next": nxt,
    }

    if opts["github_output"]:
        if info["current_version"] is None:
            raise Failure(
                EXIT_VERSION_NOT_FOUND, "no_current_version",
                "No current_version, so there is no version to write to $GITHUB_OUTPUT.",
                hint="Is there a .bumpversion.cfg (or [tool.bumpversion]) with "
                     "current_version on this branch?",
            )
        _write_github_output(out, {
            "version": info["current_version"],
            "tag_name": info["tag_name"] or "",
            **{f"next_{part}": value for part, value in nxt.items()},
        })

    if fields:
        for field in fields:
            value = info
            for key in field.split("."):
                if not isinstance(value, dict) or key not in value:
                    raise Failure(
                        EXIT_USAGE, "unknown_field", f"Unknown field: {field}",
                        hint="Fields: " + ", ".join(
                            sorted(list(info) + [f"next.{p}" for p in nxt])
                        ),
                    )
                value = value[key]
            if value is None:
                raise Failure(
                    EXIT_VERSION_NOT_FOUND, "missing_value", f"{field} is not set.",
                    hint="Is there a .bumpversion.cfg (or [tool.bumpversion]) with "
                         "current_version on this branch?",
                )
            out.data(" ".join(value) if isinstance(value, list) else str(value))
    else:
        for key, value in info.items():
            if key == "next":
                for part, v in value.items():
                    out.data(f"next.{part}: {v}")
            else:
                out.data(f"{key}: {' '.join(value) if isinstance(value, list) else value}")
    return info


def _version_key(version, order):
    """A sortable key for a parsed version: numeric parts as numbers, values parts by
    their place in `values` (dev < rc < final). None if a part can't be compared."""
    key = []
    for part in order:
        if part not in version:
            continue
        value = version[part].value
        values = getattr(version[part].config.function, "_values", None)
        if values is not None:
            if value not in values:
                return None
            key.append(values.index(value))
        else:
            digits = re.search(r"\d+", value or "")
            if not digits:
                return None
            key.append(int(digits.group()))
    return tuple(key)


def _newer_tags(settings, version):
    """Tags that tag_name made for versions above current_version.

    Returns (ahead, orphans). ahead is the newest such tag on this branch (reachable
    from HEAD), as {"name", "version"}, or None: the config fell behind a release.
    orphans are the ones on no branch at all, local or remote, as a push that failed
    after tagging leaves them; the next bump to that version stops on it. Newer tags on
    other branches are neither: a maintenance branch at 1.5.3 is fine while main is
    tagged v2.0.0. Only a tag_name with {new_version} as its one placeholder is read.
    """
    template = settings.defaults.get("tag_name", "v{new_version}")
    order = list(settings.version_config.order())
    current = _version_key(version, order)
    if _PLACEHOLDER.findall(template) != ["{new_version}"] or current is None:
        return None, []
    prefix, suffix = template.split("{new_version}")
    name_regex = re.compile(re.escape(prefix) + r"(?P<version>.+)" + re.escape(suffix))
    glob_pattern = _template_glob(template)
    listed = _git("tag", "--list", glob_pattern)
    if listed.returncode != 0:
        return None, []
    newer = {}
    for name in listed.stdout.split():
        match = name_regex.fullmatch(name)
        # The whole name must be a version: the moving v1 tag or v1.2.4-beta under the
        # default parse don't count.
        if not match or not settings.version_config.parse_regex.fullmatch(match.group("version")):
            continue
        key = _version_key(settings.version_config.parse(match.group("version")), order)
        if key is not None and key > current:
            newer[name] = (key, match.group("version"))
    if not newer:
        return None, []

    merged = set(_git("tag", "--list", glob_pattern, "--merged", "HEAD").stdout.split())
    on_branch = [name for name in newer if name in merged]
    ahead = None
    if on_branch:
        name = max(on_branch, key=lambda n: newer[n][0])
        ahead = {"name": name, "version": newer[name][1]}

    elsewhere = sorted((n for n in newer if n not in merged), key=lambda n: newer[n][0])
    orphans = []
    if elsewhere:
        commits = _git("rev-parse", *[f"{n}^{{commit}}" for n in elsewhere]).stdout.split()
        unreachable = set(_git("rev-list", *commits, "--not", "--branches", "--remotes").stdout.split())
        orphans = [{"name": n, "version": newer[n][1]}
                   for n, sha in zip(elsewhere, commits) if sha in unreachable]
    return ahead, orphans


def _version_at(ref, config_file):
    """current_version as the config says on `ref` (a branch, tag or commit)."""
    if _git("rev-parse", "-q", "--verify", f"{ref}^{{commit}}").returncode != 0:
        raise Failure(
            EXIT_ERROR, "unknown_ref", f"--compare-to {ref}: no such branch or commit in this clone.",
            hint=f"Fetch it first (for a branch: git fetch origin {ref.split('/')[-1]}). In "
                 "GitHub Actions, actions/checkout with fetch-depth: 0 fetches every branch.",
        )
    try:
        path = os.path.relpath(config_file)
    except ValueError:  # another drive on Windows
        path = config_file
    path = path.replace(os.sep, "/")
    shown = _git("show", f"{ref}:./{path}")
    version = None
    if shown.returncode == 0:
        text = shown.stdout.lstrip("\ufeff")
        try:
            if path.endswith(".toml"):
                table = tomllib.loads(text).get("tool", {}).get("bumpversion") or {}
                version = table.get("current_version")
            else:
                parser = configparser.RawConfigParser()
                parser.read_string(text)
                version = parser.get("bumpversion", "current_version", fallback=None)
        except (tomllib.TOMLDecodeError, configparser.Error):
            version = None
    if not version:
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "no_current_version",
            f"--compare-to {ref}: {path} there has no current_version.",
            hint=f"Compare only to branches that keep their version in {path}.",
        )
    return str(version)


def _compare_to(refs, settings, version):
    """[{"ref", "version"}] per ref, and the one furthest ahead of `version` (or None)."""
    if not Git.is_usable():
        raise Failure(EXIT_USAGE, "usage", "--compare-to needs a git repository.")
    order = list(settings.version_config.order())
    current = _version_key(version, order)
    compared, behind, behind_key = [], None, None
    for ref in refs:
        entry = {"ref": ref, "version": _version_at(ref, settings.config_file)}
        compared.append(entry)
        parsed = settings.version_config.parse(entry["version"])
        key = _version_key(parsed, order) if parsed is not None else None
        if key is None or current is None:
            raise Failure(
                EXIT_VERSION_NOT_FOUND, "unparsable_version",
                f"--compare-to {ref}: can't compare {entry['version']} with "
                f"{settings.known_args.current_version}.",
                hint="The two branches must use the same version format (parse).",
            )
        if key > current and (behind_key is None or key > behind_key):
            behind, behind_key = entry, key
    return compared, behind


def cmd_check(args, opts, out):
    settings = _settings(args)
    version = settings.current_version
    if version is None:
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "no_current_version",
            "No current_version: set it in the config or pass --current-version.",
        )
    ignore_missing = bool(settings.defaults.get("ignore_missing_version", False))

    files = []
    for f in settings.files:
        entry = {"path": f.path, "found": False, "matches": 0}
        if not os.path.exists(f.path):
            entry["error"] = "file not found"
        else:
            entry["matches"], entry["found"] = f.find_version(version, _base_context())
            if not entry["found"] and hasattr(f, "found_instead"):
                entry["has"] = f.found_instead(_base_context())
        entry["ignored"] = not entry["found"] and ignore_missing and "error" not in entry
        files.append(entry)

    tag = None
    tag_ahead = None
    orphan_tags = []
    shallow = None
    if Git.is_usable():
        shallow = _git("rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    compared, version_behind = [], None
    if opts["compare_to"]:
        compared, version_behind = _compare_to(opts["compare_to"], settings, version)
    if settings.defaults.get("tag") and Git.is_usable():
        name = _render_tag(settings, settings.known_args.current_version, version)
        if name:
            exists = _git("rev-parse", "-q", "--verify", "refs/tags/" + name).returncode == 0
            tag = {"name": name, "exists": exists}
        tag_ahead, orphan_tags = _newer_tags(settings, version)
        nxt = {}
        order = list(settings.version_config.order())
        for part in order:
            try:
                bumped = version.bump(part, order)
                nxt[_render_tag(settings, settings.version_config.serialize(bumped, _base_context()),
                                bumped)] = part
            except Exception:  # a values part at its last value
                continue
        for orphan in orphan_tags:
            orphan["blocks"] = nxt.get(orphan["name"])

    for entry in files:
        if entry["found"]:
            out.data(f"ok       {entry['path']}  ({entry['matches']} match"
                     f"{'es' if entry['matches'] != 1 else ''})")
        elif entry["ignored"]:
            out.data(f"skipped  {entry['path']}  (no {settings.known_args.current_version}; "
                     "ignore_missing_version)")
        else:
            note = entry.get("error") or (f"has {entry['has']}, not {settings.known_args.current_version}"
                                          if entry.get("has") else
                                          f"no {settings.known_args.current_version}")
            out.data(f"MISSING  {entry['path']}  ({note})")
    if shallow and settings.defaults.get("tag"):
        out.say("warning: this is a shallow clone, so the tag checks see only the history and "
                "tags it fetched. Fetch all of it: fetch-depth: 0 in actions/checkout, "
                "GIT_DEPTH: 0 in GitLab CI, or git fetch --unshallow.")
    if tag and not tag["exists"]:
        out.say(f"warning: tag {tag['name']} for the current version does not exist.")
    # Only the ones in the way of a bump: a CI clone often has just one branch, so a
    # tag from another branch can look like it's on none.
    for orphan in (o for o in orphan_tags if o["blocks"]):
        out.say(f"warning: tag {orphan['name']} is newer than current_version and on no branch "
                f"this clone has, so `bump2v {orphan['blocks']}` would stop on it with exit "
                f"code 5. A release whose push failed leaves such a tag; if that's what it is, "
                f"delete it (git tag -d {orphan['name']}, and on the remote if it's there).")

    result = {
        "current_version": settings.known_args.current_version,
        "config_file": settings.config_file if settings.config_file_exists else None,
        "files": files,
        "tag": tag,
        "tag_ahead": tag_ahead,
        "orphan_tags": orphan_tags,
        "shallow": shallow,
        "compared_to": compared,
        "version_behind": version_behind,
    }
    missing = [e["path"] for e in files if not e["found"] and not e["ignored"]]
    if missing:
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "version_drift",
            "{} doesn't contain {}: {}".format(
                "One file" if len(missing) == 1 else f"{len(missing)} files",
                settings.known_args.current_version, ", ".join(missing),
            ),
            hint="Someone edited a version by hand, or current_version is out of date. "
                 "Put the files back in line with current_version (or fix it), then bump.",
            details=result,
        )
    if tag_ahead:
        current = settings.known_args.current_version
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "tag_ahead",
            f"Tag {tag_ahead['name']} on this branch is newer than current_version {current}.",
            hint=f"current_version is behind the last release, so the next bump can collide "
                 f"with a tag that exists. Set current_version and the files to "
                 f"{tag_ahead['version']}, or delete the tag if it was made by mistake.",
            details=result,
        )
    if version_behind:
        ref, other = version_behind["ref"], version_behind["version"]
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "version_behind",
            f"{ref} is at {other}, ahead of current_version "
            f"{settings.known_args.current_version}.",
            hint=f"Builds from here sort below {ref}'s, so a deploy that takes the highest "
                 f"version (Argo CD Image Updater, Kargo, Flux) skips them. Merge {ref} in "
                 f"first, or publish this branch's builds under a name of their own.",
            details=result,
        )
    return result


def _config_in(directory):
    """The name of the config bump2v reads in `directory`, or None. A setup.cfg counts
    only with a [bumpversion] section."""
    for name in (".bumpversion.cfg", ".bumpversion.toml"):
        if os.path.isfile(os.path.join(directory, name)):
            return name
    pyproject = os.path.join(directory, "pyproject.toml")
    if os.path.isfile(pyproject):
        try:
            if core._toml_table(pyproject) is not None:
                return "pyproject.toml"
        except (tomllib.TOMLDecodeError, OSError):
            pass
    setup_cfg = os.path.join(directory, "setup.cfg")
    if os.path.isfile(setup_cfg):
        parser = configparser.RawConfigParser()
        try:
            parser.read(setup_cfg, encoding="utf-8-sig")
        except configparser.Error:
            return None
        if parser.has_section("bumpversion"):
            return "setup.cfg"
    return None


def _enter_config_folder(args, out):
    """Started in a subfolder: move to the nearest folder above it, up to the
    repository root, that holds a config (c4urself/bump2version#225, #233). Paths in
    a config are relative to its folder, and so are the git commands."""
    if os.environ.get("BUMP2V_CONFIG") or any(
            a == "--config-file" or a.startswith("--config-file=") for a in args):
        return
    here = os.path.realpath(os.getcwd())
    if _config_in(here):
        return
    top = _git("rev-parse", "--show-toplevel")
    if top.returncode != 0 or not top.stdout.strip():
        return
    root = os.path.realpath(top.stdout.strip())
    try:
        if os.path.normcase(os.path.commonpath([here, root])) != os.path.normcase(root):
            return
    except ValueError:  # different drives on Windows
        return
    directory = here
    while os.path.normcase(directory) != os.path.normcase(root):
        parent = os.path.dirname(directory)
        if parent == directory:
            return
        directory = parent
        name = _config_in(directory)
        if name:
            os.chdir(directory)
            out.say(f"Using {os.path.join(os.path.relpath(directory, here), name)}, "
                    "running from its folder.")
            return


def _has_config():
    config_file = core._determine_config_file(None)
    if not os.path.exists(config_file):
        return None
    if config_file == "setup.cfg":
        parser = configparser.RawConfigParser()
        parser.read(config_file, encoding="utf-8-sig")
        if not parser.has_section("bumpversion"):
            return None
    return config_file


def _init_arguments(args):
    rest, main = [], None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--main" and i + 1 < len(args):
            main, i = args[i + 1], i + 2
            continue
        if arg.startswith("--main="):
            main = arg.partition("=")[2]
        elif arg not in ("--agents", "--align"):
            rest.append(arg)
        i += 1
    if rest:
        raise Failure(EXIT_USAGE, "usage", "Unknown argument for init: " + " ".join(rest),
                      hint="Usage: bump2v init [--agents] [--align] [--main PATH]")
    return "--agents" in args, "--align" in args, main


def _describe_parts(parts):
    """What init found, for people: one entry per part, and one per folder of 3 or more."""
    by_parent = {}
    for part in parts:
        if part.labels and part.path != ".":
            by_parent.setdefault(part.path.rpartition("/")[0], []).append(part)
    shown, grouped = [], set()
    for part in parts:
        if not part.labels:
            continue
        parent = part.path.rpartition("/")[0]
        siblings = by_parent.get(parent, []) if part.path != "." and parent else []
        if len(siblings) >= 3:
            if parent not in grouped:
                grouped.add(parent)
                labels = sorted({" / ".join(p.labels) for p in siblings})
                shown.append(f"{', '.join(labels)} ({parent}/*: {len(siblings)} folders)")
            continue
        shown.append(" / ".join(part.labels) + ("" if part.path == "." else f" ({part.path})"))
    return ", ".join(shown)


def _refuse_align(owners):
    """--align sets one version everywhere; not where another tool owns the versions."""
    if owners:
        tools = ", ".join(f"{o['tool']} ({o['file']})" for o in owners)
        raise Failure(
            EXIT_USAGE, "align_refused",
            f"{tools} already sets versions in this repository, so --align changes nothing: two "
            "tools setting the same versions fight. Nothing was changed.",
            hint="Let that tool own the versions, or remove its config first.")


def _config_with_files(config_file, sources):
    """The bytes of an existing config with file entries added in its own format (INI
    sections or TOML [[tool.bumpversion.files]]), its line endings and byte order mark
    kept; None when it can't take them (its files are an inline TOML array)."""
    from bump2v import init as setup

    with open(config_file, "rb") as f:
        raw = f.read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = (raw[3:] if bom else raw).decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    toml = config_file.endswith(".toml")
    blocks = [setup.toml_file_entry(s) if toml else setup.file_section(s) for s in sources]
    body = (newline + newline).join(newline.join(lines) for lines in blocks)
    updated = text.rstrip("\r\n") + newline + newline + body + newline
    if toml:
        try:
            before = setup._dig(tomllib.loads(text), "tool", "bumpversion", "files")
            after = setup._dig(tomllib.loads(updated), "tool", "bumpversion", "files")
        except tomllib.TOMLDecodeError:
            return None
        if not isinstance(after, list) or len(after) != (len(before) if isinstance(before, list) else 0) + len(sources):
            return None
    return (b"\xef\xbb\xbf" if bom else b"") + updated.encode("utf-8")


def _show_align_plan(out, rows, target, why, leave):
    """What --align would do, before anyone runs it."""
    if rows:
        out.say(f"bump2v init --align would set {target} in every part{why}:")
        for path, before in rows:
            out.say(f"  {path:<30} {before} → {target}")
    for source, reason in leave:
        out.say(f"  --align leaves {source.path} as it is: {reason}")


def _init_existing(setup, existing, parts, align, out, result):
    """A config is already there: report the version files it doesn't list; --align adds
    them at its current_version (never raising it), those below brought up first."""
    try:
        settings = _settings([])
    except Failure:
        out.say(f"{existing} already exists; leaving it as it is.")
        return
    listed = {f.path.replace(os.sep, "/").removeprefix("./") for f in settings.files}
    current = settings.known_args.current_version
    missing = [s for part in parts for s in part.sources
               if s.version and s.path not in listed and s.path != existing]
    result["current_version"] = current
    result["missing"] = [{**s.as_dict(), "section": "\n".join(setup.file_section(s))} for s in missing]
    if not missing:
        out.say(f"{existing} already exists and lists every version file found; leaving it as it is.")
        return
    change, leave = setup.align_plan(missing, current)
    rows = [(s.path, before) for s, before in change if before != current]
    result["align_plan"] = [{"path": path, "from": before, "to": current} for path, before in rows]
    if not align:
        out.say(f"{existing} already exists; leaving it as it is. Version files it doesn't list:")
        for s in missing:
            out.say(f"  {s.path:<30} has {s.version}")
        if change:
            out.say(f"bump2v init --align adds {len(change)} of them to {existing} at {current}"
                    + (":" if rows else "."))
            for path, before in rows:
                out.say(f"  {path:<30} {before} → {current}")
        for source, reason in leave:
            out.say(f"  --align leaves {source.path} as it is: {reason}")
        return
    updated = _config_with_files(existing, [s for s, _ in change]) if change else None
    if change and updated is None:
        raise Failure(EXIT_ERROR, "config_not_updated",
                      f"{existing} lists its files in an inline array, so bump2v can't add to it. "
                      "Nothing was changed.",
                      hint="Add the files by hand; --json gives each one's section in missing.")
    for source, before in change:
        if before != current:
            setup.align_file(source, current)
            result["aligned"].append({"path": source.path, "from": before, "to": current})
            out.say(f"Aligned {source.path} from {before} to {current}.")
    if updated is not None:
        with open(existing, "wb") as f:
            f.write(updated)
    result["added"] = [s.as_dict() for s, _ in change]
    for source, _ in change:
        out.data(f"  {source.path:<30} {source.search}  (added)")
    for source, reason in leave:
        out.say(f"skipped {source.path}: {reason}")
    if change:
        out.say(f"{existing} now lists {len(change)} more files at {current}; check it with: bump2v check")


def _init_new(setup, parts, separate, groups, excluded, wanted, align, out, result):
    """No config yet: write one for the product's version."""
    try:
        main, version, used = setup.pick_main(parts, wanted, separate)
    except ValueError:
        raise Failure(EXIT_USAGE, "usage", f"--main {wanted}: no version found in that file.",
                      hint="Pick one of: " + ", ".join(s.path for p in parts + separate
                                                       for s in p.sources if s.version))
    root_version = any("/" not in s.path and s.version for p in parts if p.path == "." for s in p.sources)
    if groups and not wanted and not root_version:
        folders = ", ".join(f"{g['folder']} ({g['versions'][0]} to {g['versions'][-1]})" for g in groups)
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "separately_versioned",
            f"This repository holds packages that each keep a version of their own ({folders}) "
            "and has no version at its root, so bump2v can't tell which is the product's "
            "version. Nothing was written.",
            hint="Name the file that holds it: bump2v init --main <path> (packages with versions "
                 "of their own stay out). Per-package versions come with monorepo support.",
            details=result,
        )
    if version is None:
        result["skipped"] = [{"path": e["path"], "version": None, "note": e["reason"]} for e in excluded]
        raise Failure(
            EXIT_VERSION_NOT_FOUND, "nothing_detected",
            "Found no version to manage (looked in every project folder for package.json, "
            "pyproject.toml, Cargo.toml, Chart.yaml, pubspec.yaml, app.json, __version__ files "
            "and VERSION).",
            hint="Write .bumpversion.cfg by hand; see 'Setup by project type' in the README.",
            details=result,
        )
    used = [main] + [s for s in used if s is not main]
    others = [s for p in parts for s in p.sources if s not in used and s.version]

    # What --align would do: every part at the highest version found (the main one, a part's,
    # or the newest v* release tag on this branch), worked out and checked before any write.
    semver = bool(setup.SEMVER.match(version))
    tag = setup.newest_release_tag()
    candidates = [version] + [s.version for s in others if setup.SEMVER.match(s.version)] + (
        [tag[1]] if tag else [])
    target = max(candidates, key=setup.version_key) if semver else version
    change, leave = setup.align_plan(used + others, target) if semver else (
        [], [(s, f"{version} isn't MAJOR.MINOR.PATCH, so versions can't be compared") for s in others])
    rows = [(s.path, before) for s, before in change if before != target]
    result["align_plan"] = [{"path": path, "from": before, "to": target} for path, before in rows]
    if tag and tag[1] == target and target != version:
        why = f" ({tag[0]} is tagged on this branch)"
    else:
        why = next((f" ({s.path} has it)" for s in others if s.version == target and target != version), "")
    if align:
        if not semver:
            raise Failure(EXIT_USAGE, "align_refused",
                          f"{main.path} has {version}, which isn't MAJOR.MINOR.PATCH, so --align can't "
                          "compare versions. Nothing was written.",
                          hint="Run bump2v init without --align, then set parse and serialize.")
        for source, before in change:
            if before != target:
                setup.align_file(source, target)
                result["aligned"].append({"path": source.path, "from": before, "to": target})
        main_kept = main if main in [s for s, _ in change] else None
        used = ([main_kept] if main_kept else []) + [s for s, _ in change if s is not main]
        version = target

    sources = [s for part in parts for s in part.sources]
    result["skipped"] = [{"path": s.path, "version": s.version, "note": "each package keeps a version of its own"}
                         for p in separate for s in p.sources if s not in used]
    reasons = {id(s): why_left for s, why_left in leave} if align else {}
    result["skipped"] += [
        {"path": s.path, "version": s.version,
         "note": reasons.get(id(s)) or s.note or f"has {s.version}, not {version}"}
        for s in sources if s not in used
    ] + [{"path": e["path"], "version": None, "note": e["reason"]} for e in excluded]

    changelog = setup.detect_changelog()
    with open(".bumpversion.cfg", "w", encoding="utf-8") as f:
        f.write(setup.render_config(version, used, changelog))
    result.update(config_file=".bumpversion.cfg", created=True, current_version=version,
                  files=[s.as_dict() for s in used], changelog=changelog, main=used[0].path)
    for row in result["aligned"]:
        out.say(f"Aligned {row['path']} from {row['from']} to {row['to']}.")
    several = any(p.path != "." and p.sources for p in parts)
    out.data(f"Wrote .bumpversion.cfg for version {version}"
             + (f" (main: {used[0].path}):" if several else ":"))
    for s in used:
        out.data(f"  {s.path:<30} {s.search}")
    if changelog:
        out.data(f"  {changelog:<30} Keep a Changelog: a release heading and compare links")
    for s in result["skipped"]:
        if s["note"] != "each package keeps a version of its own":
            out.say(f"skipped {s['path']}: {s['note']}")
    if not semver:
        out.say(f"warning: {version} isn't MAJOR.MINOR.PATCH; set parse and serialize in "
                ".bumpversion.cfg before bumping (see the bump2version docs).")
    if not align:
        key = setup.version_key(version)
        for s in others:
            if key and setup.version_key(s.version) and setup.version_key(s.version) > key:
                out.say(f"warning: {s.path} has {s.version}, above {version}.")
        if tag and key and setup.version_key(tag[1]) > key:
            out.say(f"warning: {tag[0]} is tagged on this branch, above {version}.")
    locks = setup.lockfiles(used)
    result["lockfiles"] = [path for path, _ in locks]
    if len(locks) > 3:
        out.say(f"note: {len(locks)} lockfiles also record the version ({', '.join(p for p, _ in locks[:3])}, ...); "
                f"bump2v doesn't edit lockfiles yet ({locks[0][1]}).")
    for path, hint in locks if len(locks) <= 3 else []:
        out.say(f"note: {path} also records the version; bump2v doesn't edit lockfiles yet ({hint}).")
    if not align:
        _show_align_plan(out, rows, target, why, [(s, r) for s, r in leave])
    out.say("Review it, commit it, then preview a release with: bump2v plan patch")


def cmd_init(args, opts, out):
    from bump2v import init as setup

    agents, align, wanted = _init_arguments(args)
    result = {"config_file": None, "created": False, "current_version": None,
              "files": [], "skipped": [], "changelog": None, "agents": None,
              "parts": [], "main": None, "owners": [], "separately_versioned": [], "lockfiles": [],
              "missing": [], "align_plan": [], "aligned": [], "added": []}
    parts, excluded = setup.scan()
    owners = setup.owners()
    result["parts"] = [p.as_dict() for p in parts]
    result["owners"] = owners
    found = _describe_parts(parts)
    if found:
        out.say(f"Found: {found}")
    for part in parts:
        if part.note:
            out.say(f"  {part.path if part.path != '.' else 'the root'}: {part.note}")
    if owners:
        tools = ", ".join(f"{o['tool']} ({o['file']})" for o in owners)
        out.say(f"warning: {tools} also sets versions here; bump2v and it would both change them.")
    if align:
        _refuse_align(owners)
    groups = setup.separately_versioned(parts)
    result["separately_versioned"] = groups
    grouped = [path for g in groups for path in g["parts"]]

    def inside(path):
        return any(path == g or path.startswith(g + "/") for g in grouped)

    for g in groups:
        out.say(f"skipped {g['folder']} ({len(g['parts'])} folders): each keeps a version of its own "
                f"({g['versions'][0]} to {g['versions'][-1]}), so one product version doesn't fit them")
    separate = [p for p in parts if inside(p.path)]
    parts = [p for p in parts if not inside(p.path)]
    if parts and parts[0].path == ".":   # a file the root's patterns found inside one of them
        parts[0].sources = [s for s in parts[0].sources if not inside(s.path.rpartition("/")[0])]

    existing = _has_config()
    if existing:
        result["config_file"] = existing
        _init_existing(setup, existing, parts, align, out, result)
    else:
        _init_new(setup, parts, separate, groups, excluded, wanted, align, out, result)

    if agents:
        target = setup.agents_file()
        added = setup.add_releasing_section(target, result["config_file"])
        result["agents"] = {"file": target, "added": added}
        out.say(f"Added a Releasing section to {target}." if added
                else f"{target} already has a Releasing section; left as it is.")
    return result


# --- releasing through a pull request (--pr, pull_request = True) ---------------
#
# For branches nobody may push to. A run on the base branch commits the bump on
# bump2v/release-<base> (replacing that branch's one commit, with a lease, when more changes
# land) and opens or updates a pull request; merging it is the release, and the next run
# tags the merged version. bump2v never pushes to the base branch in this mode.

_DEFAULT_MESSAGE = "Bump version: {current_version} → {new_version}"
_RELEASE_PREFIX = "bump2v/release-"


def _config_bool(config, name, default=False):
    value = config.get(name)
    if value is None:
        return default
    return configparser.RawConfigParser.BOOLEAN_STATES.get(str(value).strip().lower(), default)


def _pr_mode(args, opts):
    return bool(opts["pr"]) or _config_bool(_light_config(args), "pull_request")


def _config_path(args):
    explicit = None
    for i, arg in enumerate(args):
        if arg == "--config-file" and i + 1 < len(args):
            explicit = args[i + 1]
        elif arg.startswith("--config-file="):
            explicit = arg.partition("=")[2]
    return core._determine_config_file(explicit)


def _git_path(path):
    """A path for git, relative to here, with forward slashes."""
    try:
        path = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        pass
    return path.replace(os.sep, "/")


def _version_or_none(ref, config_file):
    try:
        return _version_at(ref, config_file)
    except Failure:
        return None


def _release_subject(args, previous, current):
    """A regex for the subject of the commit that released `current` after `previous`: the
    version commit, without a skip marker or a squash suffix (match _normalize_subject)."""
    message = str(_light_config(args).get("message", _DEFAULT_MESSAGE)).strip().splitlines()[0]
    template = _SKIP_MARKER.sub("", message).strip()
    pattern, last = "", 0
    for match in _PLACEHOLDER.finditer(template):
        pattern += re.escape(template[last:match.start()])
        name = match.group(0)[1:-1].split(":")[0].split("!")[0]
        pattern += {"current_version": re.escape(previous),
                    "new_version": re.escape(current)}.get(name, ".+?")
        last = match.end()
    return re.compile("^" + pattern + re.escape(template[last:]) + "$")


def _subject(sha):
    return _normalize_subject(_git("log", "-1", "--format=%s", sha).stdout.strip())


def _merged_release(args):
    """The release whose tag isn't on the remote yet, or None: {"tag", "version",
    "previous_version", "sha", "recognized"}. Merging a release pull request leaves one
    (as a squash, a merge or a rebase), and so does a push that landed the version commit
    but not its tag. sha is the commit on this branch's first-parent history that set
    current_version to what it is now; recognized says whether it is a version commit (or
    a merge of one). Only a recognized one is tagged: a version set by hand stays
    untagged, with a warning."""
    config = _light_config(args)
    current = config.get("current_version")
    template = str(config.get("tag_name", "v{new_version}"))
    if not _config_bool(config, "tag") or not current or _PLACEHOLDER.findall(template) != ["{new_version}"]:
        return None
    current = str(current)
    name = template.replace("{new_version}", current)
    remote = _default_remote()
    listed = _git("ls-remote", "--tags", remote, f"refs/tags/{name}") if remote else None
    if listed is not None and listed.returncode == 0:
        if listed.stdout.strip():
            return None
    elif _git("rev-parse", "-q", "--verify", f"refs/tags/{name}").returncode == 0:
        return None  # the remote can't be asked; this clone has the tag
    config_file = _config_path(args)
    for sha in _git("rev-list", "--first-parent", "--max-count=500", "HEAD", "--",
                    _git_path(config_file)).stdout.split():
        if _version_or_none(sha, config_file) != current:
            return None
        parents = _git("rev-list", "--parents", "-n", "1", sha).stdout.split()[1:]
        previous = _version_or_none(parents[0], config_file) if parents else None
        if previous == current:
            continue
        if not previous:
            return None
        regex = _release_subject(args, previous, current)
        recognized = bool(regex.match(_subject(sha))) or (
            len(parents) > 1 and bool(regex.match(_subject(parents[1]))))
        return {"tag": name, "version": current, "previous_version": previous, "sha": sha,
                "recognized": recognized}
    return None


def _warn_untagged(out, found, remote):
    subject = _git("log", "-1", "--format=%s", found["sha"]).stdout.strip()
    out.say(f"warning: {found['version']} isn't tagged, and the commit that set it, "
            f"{found['sha'][:7]} ({subject}), isn't a version commit, so bump2v leaves it. If "
            f"that commit is the {found['version']} release, tag it: git tag {found['tag']} "
            f"{found['sha']} && git push {remote} refs/tags/{found['tag']}")


def _make_release_tag(args, found):
    """Create the release's tag on its commit in this clone, as the version commit's own
    tag would have been. True when this call made it."""
    name, version, previous, sha = found["tag"], found["version"], found["previous_version"], found["sha"]
    config = _light_config(args)
    existing = _git("rev-parse", "-q", "--verify", f"refs/tags/{name}^{{commit}}")
    if existing.returncode == 0:
        if existing.stdout.strip() != sha:
            raise Failure(EXIT_TAG_EXISTS, "tag_exists",
                          f"Tag {name} is in this clone, but on another commit than the release "
                          f"({sha[:7]}).",
                          hint=f"Look at it (git show {name}) and delete it if it's a leftover: "
                               f"git tag -d {name}")
        return False
    _ensure_ci_identity()
    template = config.get("tag_message", _DEFAULT_MESSAGE)
    try:
        message = str(template).format(**{**_base_context(), "current_version": previous,
                                          "new_version": version})
    except (KeyError, IndexError, ValueError):
        message = name
    command = ["tag"] + (["--sign"] if _config_bool(config, "sign_tags") else [])
    command += (["--message", message] if message else []) + [name, sha]
    tagged = _git(*command)
    if tagged.returncode != 0:
        raise Failure(EXIT_ERROR, "git_failed", f"git tag {name} failed: {tagged.stderr.strip()}")
    return True


def _on_remote_branch(sha, target):
    """Whether `sha` is on the remote branch (fetched now): a tag is only pushed for a
    commit that is, so it never lands alone."""
    fetched = _git("fetch", "-q", target.remote,
                   f"+refs/heads/{target.branch}:refs/remotes/{target.remote}/{target.branch}")
    return fetched.returncode == 0 and _git(
        "merge-base", "--is-ancestor", sha, f"refs/remotes/{target.remote}/{target.branch}").returncode == 0


def _tag_merged_release(out, args, found, target):
    """Pull-request mode: tag the merged release and push the tag. The merge is on the
    remote base branch already; a commit that isn't is left untagged, with a warning."""
    name, version, previous, sha = found["tag"], found["version"], found["previous_version"], found["sha"]
    remote = target.remote
    if not _on_remote_branch(sha, target):
        out.say(f"warning: {version} is committed ({sha[:7]}) but isn't on {remote}/{target.branch} "
                "yet, so it isn't tagged; it is tagged once the branch has it.")
        return None
    created = _make_release_tag(args, found)
    push, reason, said = _run_push(out, ["git", "push", remote, f"refs/tags/{name}"])
    if push.returncode != 0:
        if created:
            _git("tag", "-d", name)
        raise Failure(EXIT_PUSH_FAILED, "push_failed",
                      f"The release {version} is merged, but its tag {name} couldn't be pushed ({said}).",
                      hint=f"Fix what git reported (a tag rule, permissions), then run bump2v again, "
                           f"or push it: git tag {name} {sha} && git push {remote} refs/tags/{name}",
                      retryable=reason == "unreachable", reason=reason)
    out.say(f"Released {version}: tagged the merged release ({sha[:7]}) as {name} and pushed it.")
    return {"version": version, "previous_version": previous, "tag": name, "sha": sha}


def _pr_body(auto, plan, base, tag_name):
    lines = [f"This pull request releases **{plan.args.new_version}** "
             f"(from {plan.args.current_version}). Merging it is the release: the next bump2v run "
             f"on `{base}` tags it" + (f" `{tag_name}`." if tag_name else "."), ""]
    if auto and auto.get("commits"):
        since = auto["since"]
        shown = since if since and not re.fullmatch(r"[0-9a-f]{40}", since) else "the last release"
        lines += [f"Changes since {shown}:", ""]
        lines += [f"- {c['subject']}" + (f" ({c['level']})" if c["level"] else "") for c in auto["commits"]]
        lines.append("")
    lines.append(f"bump2v updates this pull request when more changes land on `{base}`, so "
                 "changes pushed to its branch are replaced.")
    return "\n".join(lines)


def _check_new_tag_is_free(plan, config, remote):
    if not _config_bool(config, "tag"):
        return None
    name = _render_tag(plan, plan.args.new_version, None)
    here = _git("rev-parse", "-q", "--verify", f"refs/tags/{name}").returncode == 0
    listed = _git("ls-remote", "--tags", remote, f"refs/tags/{name}")
    if here or (listed.returncode == 0 and listed.stdout.strip()):
        raise Failure(
            EXIT_TAG_EXISTS, "tag_exists",
            f"Tag {name} already exists, so a pull request for {plan.args.new_version} could "
            "never be released. Nothing was changed.",
            hint="current_version in the config may be behind the latest release: compare it "
                 "with `git tag --list`, or delete the tag if it was made by mistake.")
    return name


def _same_commit(a, b):
    """Whether two commits have the same parent, tree and message (a re-run's commit)."""
    first = _git("rev-parse", f"{a}^", f"{a}^{{tree}}").stdout.split()
    second = _git("rev-parse", f"{b}^", f"{b}^{{tree}}").stdout.split()
    return len(first) == 2 and first == second and \
        _git("log", "-1", "--format=%B", a).stdout == _git("log", "-1", "--format=%B", b).stdout


def _release_branch_push_failure(reason, said, release_branch, remote):
    if reason == "remote_ahead":
        return Failure(EXIT_PUSH_FAILED, "push_rejected", f"Another run updated {release_branch} first.",
                       hint="Run again with --sync (or --retry 3 in CI).", retryable=True,
                       reason="remote_ahead")
    if reason == "protected_branch":
        return Failure(
            EXIT_PUSH_FAILED, "push_failed",
            f"A branch rule on {remote} stops bump2v from updating {release_branch} ({said}).",
            hint=f"bump2v replaces the one version commit on {_RELEASE_PREFIX}* branches when "
                 "more changes land (a push with a lease, never to other branches). Leave "
                 f"{_RELEASE_PREFIX}* out of the rule or ruleset that blocks force pushes.",
            reason=reason)
    if reason == "permission_denied":
        return Failure(
            EXIT_PUSH_FAILED, "push_failed", f"The token can't push {release_branch} ({said}).",
            hint="In GitHub Actions: permissions: contents: write (and pull-requests: write). "
                 "Elsewhere, the bot needs push rights for new branches.", reason=reason)
    return Failure(EXIT_PUSH_FAILED, "push_failed",
                   f"Couldn't push {release_branch} to {remote} ({said}).",
                   hint="Fix what git reported, then run bump2v again.",
                   retryable=reason == "unreachable", reason=reason)


def _propose_release(out, args, auto, base, branch, target, repair=False):
    """Commit the bump on bump2v/release-<base>, push it, and open or update the pull
    request. The checkout stays on `branch`, unchanged, whatever happens."""
    from bump2v import pullrequest

    if _git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise Failure(EXIT_DIRTY, "dirty",
                      "--pr needs a clean working tree: the version commit is made on a branch "
                      "of its own. Nothing was changed.",
                      hint="Commit or stash your changes first (git stash).")
    release_branch = pullrequest.RELEASE_BRANCH.format(base=base)
    config = _light_config(args)
    message = _SKIP_MARKER.sub("", str(config.get("message", _DEFAULT_MESSAGE))).strip()
    args, repaired = _repair_target(args, out, _repair_on(args, {"repair": repair}))
    plan = _core_call(core.compute_plan, [*args, "--no-tag", "--message", message])
    if plan.vcs is not Git or not plan.args.commit:
        raise Failure(EXIT_USAGE, "usage", "--pr needs git and commit = True: the pull request "
                      "carries the version commit.")
    tag_name = _check_new_tag_is_free(plan, config, target.remote)
    title = plan.commit_message().strip().splitlines()[0]
    remote_url = _git("remote", "get-url", target.remote).stdout.strip()
    host = pullrequest.host(remote_url)

    listed = _git("ls-remote", "--heads", target.remote, f"refs/heads/{release_branch}")
    if listed.returncode != 0:
        reason, said = _push_error(listed.stderr)
        raise _release_branch_push_failure(reason, said, release_branch, target.remote)
    expected = listed.stdout.split()[0] if listed.stdout.strip() else ""
    if expected:
        _git("fetch", "-q", target.remote, f"+refs/heads/{release_branch}:refs/remotes/"
             f"{target.remote}/{release_branch}")
    _ensure_ci_identity()
    if _git("checkout", "-q", "--detach").returncode != 0:
        raise Failure(EXIT_ERROR, "git_failed", "Couldn't detach HEAD to make the version commit.")
    pushed = False
    try:
        _core_call(core.apply_plan, plan)
        sha = _git("rev-parse", "HEAD").stdout.strip()
        same = bool(expected) and _same_commit(expected, "HEAD")
        if same:
            sha = expected
            out.say(f"{release_branch} already proposes {plan.args.new_version}; left as it is.")
        else:
            options = pullrequest.gitlab_push_options(base, title) if host == "gitlab" else []
            push, reason, said = _run_push(out, [
                "git", "push", f"--force-with-lease=refs/heads/{release_branch}:{expected}",
                *options, target.remote, f"HEAD:refs/heads/{release_branch}"],
                opens_pull_request=host in ("github", "gitlab"))
            if push.returncode != 0:
                if "stale info" in push.stderr:
                    reason = "remote_ahead"
                raise _release_branch_push_failure(reason, said, release_branch, target.remote)
            pushed = True
            out.say(f"Pushed {release_branch} with the version commit for {plan.args.new_version}.")
    finally:
        _git("checkout", "-q", "-f", branch)
    pull = {"branch": release_branch, "base": base, "version": plan.args.new_version,
            "sha": sha, "pushed": pushed, "url": None, "number": None, "created": False,
            "host": host, "repaired": repaired}
    if host == "github":
        try:
            pull.update(pullrequest.open_github(remote_url, release_branch, base, title,
                                                _pr_body(auto, plan, base, tag_name)))
        except pullrequest.HostError as e:
            raise Failure(EXIT_ERROR, "pull_request_failed", e.message, hint=e.hint) from e
        out.say(("Opened" if pull["created"] else "Updated" if pull.get("updated") else "Kept")
                + f" the release pull request: {pull['url']}")
    elif host == "gitlab":
        if pushed:
            out.say(f"GitLab opens (or keeps) the merge request from {release_branch} into {base}.")
    else:
        out.say(f"Open a pull request from {release_branch} into {base}; merging it is the release.")
    return plan, pull


def _require_pr_tags(args):
    """Pull-request mode knows a merged release by its missing tag, so it needs tags."""
    config = _light_config(args)
    template = str(config.get("tag_name", "v{new_version}"))
    if not _config_bool(config, "tag") or _PLACEHOLDER.findall(template) != ["{new_version}"]:
        raise Failure(
            EXIT_USAGE, "usage",
            "Releasing through a pull request needs tag = True, and a tag_name whose only "
            "placeholder is {new_version}: the missing tag is how bump2v knows a merged "
            "release pull request still has to be released. Nothing was changed.",
            hint="Set tag = True in the config (tag_name = v{new_version} is the default).")


def _release_pull_request(args, opts, out):
    """`release <part> --pr`: tag a release pull request that was merged, then propose the
    next release in a pull request of its own. Never pushes to the base branch."""
    _require_pr_tags(args)
    if "--dry-run" in args:
        return cmd_plan([a for a in args if a != "--dry-run"], {**opts, "pr": True}, out)
    if opts["push"] is False:
        raise Failure(EXIT_USAGE, "usage", "--pr pushes a release branch, so it can't go with --no-push.")
    here = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip() or (_ci_branch()[0] or "")
    if here.startswith(_RELEASE_PREFIX):
        raise Failure(EXIT_NOTHING_TO_RELEASE, "nothing_to_release",
                      f"{here} is bump2v's release branch: merging its pull request is the "
                      "release, so there is nothing to do on it.")
    sync = opts["sync"] or opts["retry"] > 0
    _attach_ci_branch(out)
    target = _require_push_target(True)
    branch = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    attempts = 1 + opts["retry"]
    done = {"released": None}  # a release tagged by an earlier attempt of this run
    for attempt in range(1, attempts + 1):
        try:
            return _pull_request_once(args, opts, out, sync, branch, target, attempt, done,
                                      attempt == attempts)
        except Failure as failure:
            if not sync or attempt == attempts or not (
                    failure.code == "push_rejected" or failure.reason == "unreachable"):
                raise
            out.say(f"Another change reached the remote first; retrying ({attempt}/{attempts - 1}).")
            time.sleep(2 * attempt)


def _pull_request_once(args, opts, out, sync, branch, target, attempt, done, last=True):
    if sync:
        _sync(out, args, allow_released=True)
    _unshallow(out, "to find the last release")
    found = _merged_release(args)
    if found and found["recognized"]:
        done["released"] = _tag_merged_release(out, args, found, target) or done["released"]
    elif found:
        _warn_untagged(out, found, target.remote)
    released = done["released"]
    try:
        return _propose_next(args, opts, out, branch, target, attempt, released)
    except Failure as failure:
        retrying = sync and not last and (failure.code == "push_rejected" or failure.reason == "unreachable")
        if not released or retrying or failure.exit_code == EXIT_NOTHING_TO_RELEASE:
            raise
        # The release is tagged and pushed: report it, so the jobs after this step build
        # it. The next run proposes the next release again.
        out.say(f"warning: released {released['version']}, but the next release couldn't be "
                f"proposed: {failure.message}" + (f" {failure.hint}" if failure.hint else ""))
        _pull_request_outputs(out, opts, released, None, args)
        return {"dry_run": False, "mode": "pull_request", "released": released,
                "pull_request": None, "current_version": released["version"],
                "new_version": None, "attempts": attempt,
                "warning": {"code": failure.code, "message": failure.message, "hint": failure.hint}}


def _propose_next(args, opts, out, branch, target, attempt, released):
    nothing = None
    try:
        auto = _detect_bump_level(args, out, loose=True)
    except Failure as failure:
        if failure.exit_code != EXIT_NOTHING_TO_RELEASE:
            raise
        auto, nothing = None, failure
    part = _first_positional(args)
    if auto is None:
        if not released:
            raise Failure(EXIT_NOTHING_TO_RELEASE, "nothing_to_release",
                          "No commits since the last release, so there is nothing to propose.",
                          details=nothing.details if nothing else None)
        payload = {"dry_run": False, "mode": "pull_request", "released": released,
                   "pull_request": None, "current_version": released["version"],
                   "new_version": None, "attempts": attempt}
        _pull_request_outputs(out, opts, released, None, args)
        return payload
    if part == "auto":
        _report_auto(out, auto)
        args = [auto["level"] if a == "auto" else a for a in args]
    plan, pull = _propose_release(out, args, auto if part == "auto" else None, target.branch,
                                  branch, target, _repair_on(args, opts))
    repaired = pull.pop("repaired")
    payload = _payload(plan, _first_positional(args), auto if part == "auto" else None, True)
    payload.update(mode="pull_request", released=released, pull_request=pull, attempts=attempt)
    if repaired:
        payload["repaired"] = repaired
    payload["commit"]["sha"] = pull["sha"]
    payload["tag"]["name"] = _render_tag(plan, plan.args.new_version, None)
    payload["tag"]["enabled"] = True
    _pull_request_outputs(out, opts, released, pull, args)
    return payload


def _pull_request_outputs(out, opts, released, pull, args):
    if not opts["github_output"]:
        return
    current = str(_light_config(args).get("current_version") or "")
    head = _git("rev-parse", "HEAD").stdout.strip()
    _write_github_output(out, {
        "version": released["version"] if released else current,
        "previous_version": released["previous_version"] if released else current,
        "tag": released["tag"] if released else "",
        "sha": released["sha"] if released else head,
        "bumped": bool(released), "pushed": bool(released),
        "pull_request": (pull or {}).get("url") or "",
        "proposed_version": (pull or {}).get("version") or "",
    })


def _release_card(opts, out, command, payload=None, failure=None):
    """--summary: the run's release card, in the job summary. Only for the commands that release."""
    if not opts["summary"] or command not in ("bump", "release", "plan"):
        return
    try:
        text = summary.card(command, payload, failure)
    except Exception as e:  # the card must never fail a release that already happened
        out.say(f"warning: --summary: couldn't make the release card ({type(e).__name__}: {e})")
        return
    summary.write(out, text)


COMMANDS = {
    "bump": cmd_bump,
    "release": cmd_bump,
    "plan": cmd_plan,
    "show": cmd_show,
    "check": cmd_check,
    "init": cmd_init,
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    out = Output(json_mode="--json" in argv)
    try:
        opts, args = _own_flags(argv)
    except Failure as failure:
        out.failure("bump2v", failure)
        sys.exit(failure.exit_code)

    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE, file=sys.stdout if args else sys.stderr)
        sys.exit(0 if args else EXIT_USAGE)
    if args[0] in ("--version", "-V"):
        out.data(f"bump2v {__version__}")
        out.result("version", {"version": __version__})
        sys.exit(0)

    command, args = _select_command(args)
    try:
        if opts["compare_to"] and command != "check":
            raise Failure(EXIT_USAGE, "usage", "--compare-to works only with `bump2v check`.",
                          hint="For example: bump2v check --compare-to origin/main")
        if command != "init":  # init writes a config here, for this folder's project
            _enter_config_folder(args, out)
        payload = COMMANDS[command](args, opts, out)
    except Failure as failure:
        out.failure(command, failure)
        _release_card(opts, out, command, failure=failure)
        sys.exit(failure.exit_code)
    except Exception as e:  # unexpected: report it in the same shape
        failure = Failure(
            EXIT_ERROR, "error", f"{type(e).__name__}: {e}",
            hint="Re-run with --verbose for details.",
        )
        out.failure(command, failure)
        if not opts["json"]:
            out.say("Failed to bump the version. Please check your bump2v configuration. "
                    f"{thankyou}")
        _release_card(opts, out, command, failure=failure)
        sys.exit(EXIT_ERROR)
    _release_card(opts, out, command, payload)
    out.result(command, payload)


if __name__ == "__main__":
    main()
