"""The release card: a short Markdown summary of one run, for a CI job summary.

`--summary` writes it to $GITHUB_STEP_SUMMARY: the version and why, the tag, the commit, the
files and whether it was pushed; or why the run stopped, and what to do about it.
"""

import html
import os
import re

from bump2v.output import EXIT_NOTHING_TO_RELEASE

_MD_SPECIAL = re.compile(r"([\\`*_\[\]|#~])")


def _md(text):
    """Text as Markdown shows it: no links, emphasis, tables or HTML from a commit subject."""
    return _MD_SPECIAL.sub(r"\\\1", html.escape(str(text), quote=False))


def _code(text):
    """A short value (a version, tag or path) as inline code, safe inside a table cell."""
    text = str(text).replace("`", "'").replace("|", "\\|")
    return f"`{text}`"


def _table(rows):
    lines = ["| | |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in rows if value]
    return lines


def _why(payload):
    auto = payload.get("auto")
    part = payload.get("part")
    if not auto:
        return f"{_md(part)}, as asked" if part else None
    if auto.get("since") is None:
        return "patch: the first release, so there are no commits to read"
    since = auto["since"]
    since = _code(since if not re.fullmatch(r"[0-9a-f]{40}", since) else since[:7])
    counted = len(auto.get("commits", []))
    text = f"{_md(auto['level'])}, from {counted} commit{'s' * (counted != 1)} since {since}"
    if not auto.get("conventional"):
        text += " (none are Conventional Commits)"
    return text


def _commit_list(auto, ignored=()):
    commits = list((auto or {}).get("commits", []))
    ignored = list(ignored or (auto or {}).get("ignored", []))
    if not commits and not ignored:
        return []
    label = ", ".join(part for part in (
        commits and f"{len(commits)} commit{'s' * (len(commits) != 1)}",
        ignored and f"{len(ignored)} ignored") if part)
    items = [f"- {_md(c['subject'])} — {c['level'] or 'patch'}" for c in commits]
    items += [f"- {_md(subject)} — ignored (`ignore_commits`)" for subject in ignored]
    return ["", f"<details><summary>{label}</summary>", "", *items, "", "</details>"]


def _files(payload):
    changed = [f["path"] for f in payload.get("files", []) if f.get("changed", True)]
    return ", ".join(_code(path) for path in changed) if changed else None


def _push(payload):
    if payload.get("dry_run"):
        return "nothing written (dry run)"
    push = payload.get("push") or {}
    if push.get("pushed"):
        return "pushed"
    if push.get("enabled") is False:
        return "not pushed (push is off)"
    return "not pushed"


def _pull_request_card(payload):
    released, pull = payload.get("released"), payload.get("pull_request")
    parts = []
    if released:
        parts.append(f"tagged {released['tag'] or released['version']}")
    if pull:
        parts.append(f"proposed {pull['version']}")
    lines = [f"### bump2v: {', '.join(parts) or 'nothing to do'}", ""]
    rows = []
    if released:
        rows += [("Released", f"{_code(released['previous_version'])} → **{_code(released['version'])}**"
                              if released.get("previous_version") else f"**{_code(released['version'])}**"),
                 ("Tag", _code(released["tag"]) if released.get("tag") else None),
                 ("Commit", _code(released["sha"][:7]) if released.get("sha") else None)]
    if pull:
        link = f"[#{pull['number']}]({pull['url']})" if pull.get("url") and pull.get("number") else None
        rows += [("Proposed", f"**{_code(pull['version'])}** on {_code(pull['branch'])} into {_code(pull['base'])}"),
                 ("Why", _why(payload)),
                 ("Pull request", link or ("open one from " + _code(pull["branch"]) if pull.get("pushed") else None))]
    lines += _table(rows)
    warning = payload.get("warning")
    if warning:
        lines += ["", f"**Warning:** {_md(warning['message'])}"]
        if warning.get("hint"):
            lines += ["", f"**What to do:** {_md(warning['hint'])}"]
    return lines + _commit_list(payload.get("auto"))


def card(command, payload=None, failure=None):
    """The Markdown card for one run: from its result, or from the failure that stopped it."""
    if failure is not None:
        if failure.exit_code == EXIT_NOTHING_TO_RELEASE:
            lines = ["### bump2v: nothing to release", "", _md(failure.message)]
            lines += _commit_list(None, failure.details.get("ignored"))
        else:
            lines = [f"### bump2v: stopped ({_code(failure.code)}, exit code {failure.exit_code})",
                     "", _md(failure.message)]
            if failure.hint:
                lines += ["", f"**What to do:** {_md(failure.hint)}"]
        return "\n".join(lines) + "\n"
    if payload.get("mode") == "pull_request":
        return "\n".join(_pull_request_card(payload)) + "\n"
    new = payload.get("new_version")
    verb = "would release" if payload.get("dry_run") or command == "plan" else "released"
    tag = payload.get("tag") or {}
    commit = payload.get("commit") or {}
    rows = [
        ("Version", f"{_code(payload.get('current_version'))} → **{_code(new)}**"),
        ("Why", _why(payload)),
        ("Tag", _code(tag["name"]) if tag.get("name") else None),
        ("Commit", _code(commit["sha"][:7]) if commit.get("sha") else None),
        ("Files", _files(payload)),
        ("Push", _push(payload)),
    ]
    lines = [f"### bump2v: {verb} {new}", "", *_table(rows), *_commit_list(payload.get("auto"))]
    return "\n".join(lines) + "\n"


def write(out, text):
    """Append the card to $GITHUB_STEP_SUMMARY. A card that can't be written never fails the run."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        out.say("warning: --summary: GITHUB_STEP_SUMMARY is not set, so no summary was written.")
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError as err:
        out.say(f"warning: --summary: couldn't write {path}: {err}")
