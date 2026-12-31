from argparse import _AppendAction
from difflib import unified_diff
import logging
import os
import re

from .exceptions import VersionNotFoundException

logger = logging.getLogger(__name__)


class DiscardDefaultIfSpecifiedAppendAction(_AppendAction):

    """
    Fixes bug http://bugs.python.org/issue16399 for 'append' action
    """

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(self, "_discarded_default", None) is None:
            setattr(namespace, self.dest, [])
            self._discarded_default = True  # pylint: disable=attribute-defined-outside-init

        super().__call__(
            parser, namespace, values, option_string=None
        )


def keyvaluestring(d):
    return ", ".join("{}={}".format(k, v) for k, v in sorted(d.items()))


def prefixed_environ():
    return {"${}".format(key): value for key, value in os.environ.items()}


UTF8_BOM = b"\xef\xbb\xbf"
_NEWLINE = re.compile(r"\r\n|\r|\n")


def read_text_raw(path):
    """Read a UTF-8 file without newline translation.

    Returns (text, had_bom). Line endings are kept exactly as they are on disk, so
    a replacement can be spliced in without touching any other line.
    """
    with open(path, "rb") as f:
        data = f.read()
    had_bom = data.startswith(UTF8_BOM)
    if had_bom:
        data = data[len(UTF8_BOM):]
    return data.decode("utf-8"), had_bom


def write_text_raw(path, text, had_bom=False):
    """Write text exactly as given (no newline translation), restoring a BOM if there was one."""
    with open(path, "wb") as f:
        f.write((UTF8_BOM if had_bom else b"") + text.encode("utf-8"))


def _literal(text):
    """A regex for `text`, letting each newline in it match \\n, \\r\\n or \\r."""
    return r"(?:\r\n|\r|\n)".join(re.escape(part) for part in text.split("\n"))


def _search_regex(search):
    """Match `search` literally, letting each newline in it match \\n, \\r\\n or \\r.

    A search that starts or ends with a digit doesn't match inside a longer number
    (c4urself/bump2version#71): 1.2.3 is not found in 11.2.3, 1.2.34 or 0.1.2.3. A dot
    and digit after it are still allowed, so a four-part 1.2.3.0 (AssemblyVersion)
    keeps matching 1.2.3.
    """
    pattern = r"(?:\r\n|\r|\n)".join(re.escape(part) for part in search.split("\n"))
    if search[:1].isdigit():
        pattern = r"(?<!\d)(?<!\d\.)" + pattern
    if search[-1:].isdigit():
        pattern += r"(?!\d)"
    return re.compile(pattern)


class FileChange:
    """The new content for one file, computed before anything is written."""

    def __init__(self, path, before, after, had_bom=False, matches=0):
        self.path = path
        self.before = before
        self.after = after
        self.had_bom = had_bom
        self.matches = matches

    @property
    def changed(self):
        return self.before != self.after

    def log(self, dry_run):
        if self.changed:
            logger.info("%s file %s:", "Would change" if dry_run else "Changing", self.path)
            logger.info(
                "\n".join(
                    unified_diff(
                        self.before.splitlines(),
                        self.after.splitlines(),
                        lineterm="",
                        fromfile="a/" + self.path,
                        tofile="b/" + self.path,
                    )
                )
            )
        else:
            logger.info("%s file %s", "Would not change" if dry_run else "Not changing", self.path)

    def write(self):
        write_text_raw(self.path, self.after, self.had_bom)

    def restore(self):
        write_text_raw(self.path, self.before, self.had_bom)


def write_changes(changes, dry_run):
    """Log every change, then write them all unless this is a dry run."""
    for change in changes:
        change.log(dry_run)
    if not dry_run:
        write_all(changes)


def write_all(changes):
    """Write every changed file. If a write fails, put back what was already written."""
    written = []
    try:
        for change in changes:
            if change.changed:
                change.write()
                written.append(change)
    except Exception:
        for change in written:
            try:
                change.restore()
            except OSError:
                logger.error("Could not restore %s after a failed write", change.path)
        raise


class ConfiguredFile:

    def __init__(self, path, versionconfig, replace_all=True):
        self.path = path
        self._versionconfig = versionconfig
        # bump2version replaces every match of `search`. Kept as the 1.x default;
        # replace_all = False bumps only the first match.
        self.replace_all = replace_all

    def should_contain_version(self, version, context):
        """
        Raise VersionNotFound if the version number isn't present in this file.

        Return normally if the version number is in fact present.
        """
        context["current_version"] = self._versionconfig.serialize(version, context)
        search_expression = self._versionconfig.search.format(**context)

        if self.contains(search_expression):
            return

        # the `search` pattern did not match, but the original supplied
        # version number (representing the same version part values) might
        # match instead.

        # check whether `search` isn't customized, i.e. should match only
        # very specific parts of the file
        search_pattern_is_default = self._versionconfig.search == "{current_version}"

        if search_pattern_is_default and self.contains(version.original):
            # original version is present and we're not looking for something
            # more specific -> this is accepted as a match
            return

        # version not found
        found = self.found_instead(context)
        raise VersionNotFoundException(
            "Did not find '{}' in file: '{}'{}".format(
                search_expression, self.path,
                " (it has {} there)".format(found) if found else "",
            )
        )

    _VERSIONISH = r"v?\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.-]+)?"

    def found_instead(self, context):
        """The version the file has where `search` expects current_version, or None.

        For a custom search (`"version": "{current_version}"`) it is what stands in that
        place. For the default search, only a file with a single X.Y.Z in it says.
        """
        template = self._versionconfig.search
        if template.count("{current_version}") != 1 or not os.path.exists(self.path):
            return None
        head, tail = template.split("{current_version}")
        try:
            head, tail = head.format(**context), tail.format(**context)
        except (KeyError, IndexError, ValueError):
            return None
        text, _ = read_text_raw(self.path)
        if not head and not tail:
            found = set(re.findall(r"(?<![\w.])" + self._VERSIONISH + r"(?![\w.])", text))
            return found.pop() if len(found) == 1 else None
        match = re.search(_literal(head) + "(" + self._VERSIONISH + ")" + _literal(tail), text)
        return match.group(1) if match else None

    def contains(self, search):
        if not search:
            return False

        # The same regex as the replacement, so a file that passes this check is
        # one the bump actually changes.
        text, _ = read_text_raw(self.path)
        match = _search_regex(search).search(text)
        if not match:
            return False
        lineno = len(_NEWLINE.findall(text, 0, match.start()))
        logger.info(
            "Found '%s' in %s at line %s: %s",
            search,
            self.path,
            lineno,
            _NEWLINE.split(text)[lineno].rstrip(),
        )
        return True

    def compute_replacement(self, current_version, new_version, context, previous=None):
        """Work out this file's new content. Writes nothing; returns a FileChange.

        `previous` is an earlier FileChange for the same file (the file is listed
        twice with different searches); this edit then builds on its result.
        """
        if previous is not None:
            before, had_bom = previous.after, previous.had_bom
        else:
            before, had_bom = read_text_raw(self.path)

        context["current_version"] = self._versionconfig.serialize(
            current_version, context
        )
        context["new_version"] = self._versionconfig.serialize(new_version, context)

        search_for = self._versionconfig.search.format(**context)
        replace_with = self._versionconfig.replace.format(**context)

        after, matches = self._substitute(before, search_for, replace_with)

        # Fall back to the version exactly as written (e.g. "1.0" when it serializes
        # as "1.0.0"), but only when `search` is the bare default. A custom search
        # that doesn't match must never turn into "replace this number anywhere".
        if matches == 0 and self._versionconfig.search == "{current_version}":
            after, matches = self._substitute(before, current_version.original, replace_with)

        return FileChange(self.path, before, after, had_bom, matches)

    def _substitute(self, text, search_for, replace_with):
        if not search_for:
            return text, 0

        def replacement(match):
            newline = _NEWLINE.search(match.group(0))
            return replace_with.replace("\n", newline.group(0)) if newline else replace_with

        return _search_regex(search_for).subn(
            replacement, text, count=0 if self.replace_all else 1
        )

    def find_version(self, version, context):
        """(matches, found) for `bump2v check`: how often the search matches, and whether
        the file counts as having the version (the bare version as written also counts
        when the search is the default)."""
        context["current_version"] = self._versionconfig.serialize(version, context)
        matches = self.count_matches(self._versionconfig.search.format(**context))
        found = matches > 0 or (
            self._versionconfig.search == "{current_version}" and self.contains(version.original)
        )
        return matches, found

    def count_matches(self, search):
        """How many times `search` occurs in the file (line endings ignored)."""
        text, _ = read_text_raw(self.path)
        return len(_search_regex(search).findall(text)) if search else 0

    def replace(self, current_version, new_version, context, dry_run):
        change = self.compute_replacement(current_version, new_version, context)
        write_changes([change], dry_run)

    def __str__(self):
        return self.path

    def __repr__(self):
        return "<bumpversion.ConfiguredFile:{}>".format(self.path)


CHANGELOG_FORMATS = ("keepachangelog", "keep-a-changelog")


class KeepAChangelogFile(ConfiguredFile):
    """A CHANGELOG.md in the Keep a Changelog format (https://keepachangelog.com).

    A bump adds a `## [1.2.4] - 2026-12-29` heading under `## [Unreleased]`, so what was
    unreleased becomes the release, and updates the compare links at the bottom:
    `[Unreleased]: .../compare/v1.2.3...HEAD` becomes `.../compare/v1.2.4...HEAD` plus a
    `[1.2.4]: .../compare/v1.2.3...v1.2.4` line. search and replace aren't used.
    """

    _HEADING = re.compile(r"##[ \t]*(?P<open>\[?)unreleased(?P<close>\]?)[ \t]*", re.IGNORECASE)
    _LINK = re.compile(
        r"(?P<label>\[unreleased\]):[ \t]*(?P<base>\S*/compare/)(?P<prev>\S+?)\.\.\.(?P<head>\S+?)[ \t]*",
        re.IGNORECASE,
    )

    def _lines(self, text):
        lines = text.splitlines(keepends=True)
        return lines, [line.rstrip("\r\n") for line in lines]

    def _heading_index(self, text):
        _, contents = self._lines(text)
        return next((i for i, c in enumerate(contents) if self._HEADING.fullmatch(c)), None)

    def should_contain_version(self, version, context):
        text, _ = read_text_raw(self.path)
        if self._heading_index(text) is None:
            raise VersionNotFoundException(
                "Did not find a '## [Unreleased]' heading in file: '{}'".format(self.path)
            )

    def find_version(self, version, context):
        text, _ = read_text_raw(self.path)
        found = self._heading_index(text) is not None
        return (1 if found else 0), found

    def found_instead(self, context):
        return None  # a changelog holds every version; none of them is "the" version

    def compute_replacement(self, current_version, new_version, context, previous=None):
        if previous is not None:
            before, had_bom = previous.after, previous.had_bom
        else:
            before, had_bom = read_text_raw(self.path)
        current = self._versionconfig.serialize(current_version, context)
        new = self._versionconfig.serialize(new_version, context)
        lines, contents = self._lines(before)
        index = self._heading_index(before)
        released = re.compile(r"##[ \t]*\[?" + re.escape(new) + r"\]?(?:[ \t].*)?")
        if index is None or any(released.fullmatch(c) for c in contents):
            return FileChange(self.path, before, before, had_bom, 0)

        newline = next((line[len(c):] for line, c in zip(lines, contents) if line != c), "\n")
        match = self._HEADING.fullmatch(contents[index])
        date = context["now"].strftime("%Y-%m-%d") if "now" in context else ""
        heading = "## {}{}{}{}".format(
            match.group("open"), new, match.group("close"), " - " + date if date else "")
        lines[index] = contents[index] + newline + newline + heading + (
            lines[index][len(contents[index]):] or "")

        for i, content in enumerate(contents):
            link = self._LINK.fullmatch(content)
            if not link or current not in link.group("prev"):
                continue
            new_tag = link.group("prev").replace(current, new)
            end = lines[i][len(content):]
            lines[i] = "{}: {}{}...{}{}[{}]: {}{}...{}{}".format(
                link.group("label"), link.group("base"), new_tag, link.group("head"), newline,
                new, link.group("base"), link.group("prev"), new_tag, end)
            break
        return FileChange(self.path, before, "".join(lines), had_bom, 1)
