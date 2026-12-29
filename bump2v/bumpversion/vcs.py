import errno
import logging
import os
import subprocess
from tempfile import NamedTemporaryFile

from .exceptions import (
    WorkingDirectoryIsDirtyException,
    MercurialDoesNotSupportSignedTagsException,
)


logger = logging.getLogger(__name__)


class BaseVCS:

    _TEST_USABLE_COMMAND = None
    _COMMIT_COMMAND = None

    @classmethod
    def commit(cls, message, context, extra_args=None):
        extra_args = extra_args or []
        with NamedTemporaryFile("wb", delete=False) as f:
            f.write(message.encode("utf-8"))
        env = os.environ.copy()
        env["HGENCODING"] = "utf-8"
        for key in ("current_version", "new_version"):
            env[str("BUMPVERSION_" + key.upper())] = str(context[key])
        try:
            subprocess.check_output(
                cls._COMMIT_COMMAND + [f.name] + extra_args, env=env
            )
        except subprocess.CalledProcessError as exc:
            # Show what git said (a hook's output goes to stderr on its own), not a
            # traceback; the caller puts the files back and explains (#124).
            output = (exc.output or b"").decode("utf-8", errors="replace").strip()
            if output:
                logger.error(output)
            raise
        finally:
            os.unlink(f.name)

    @classmethod
    def is_usable(cls):
        try:
            return (
                subprocess.call(
                    cls._TEST_USABLE_COMMAND,
                    stderr=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                )
                == 0
            )
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.EACCES):
                return False
            raise

    @classmethod
    def add_extra_path(cls, path):
        pass

    @classmethod
    def snapshot_index(cls):
        return None

    @classmethod
    def restore_index(cls, tree, paths):
        pass


class Git(BaseVCS):

    _TEST_USABLE_COMMAND = ["git", "rev-parse", "--git-dir"]
    _COMMIT_COMMAND = ["git", "commit", "-F"]

    @classmethod
    def assert_nondirty(cls, allowed_paths=None):
        allowed_set = set(allowed_paths or [])
        raw_lines = subprocess.check_output(["git", "status", "--porcelain"]).splitlines()

        dirty_lines = []
        for raw in raw_lines:
            stripped = raw.strip()
            if stripped.startswith(b"??"):
                continue  # untracked — always ignore
            if allowed_set:
                # Status line format: "XY path" — path starts at byte 3
                path = raw[3:].decode("utf-8", errors="replace").strip()
                # Handle renames: "old -> new"
                if " -> " in path:
                    path = path.split(" -> ")[-1]
                if path in allowed_set:
                    continue  # this file is explicitly allowed to be dirty
            dirty_lines.append(stripped)

        if dirty_lines:
            raise WorkingDirectoryIsDirtyException(
                "Git working directory is not clean:\n{}".format(
                    b"\n".join(dirty_lines).decode()
                )
            )

    @classmethod
    def latest_tag_info(cls):
        try:
            # git-describe doesn't update the git-index, so we do that
            subprocess.check_output(["git", "update-index", "--refresh"])

            # get info about the latest tag in git
            describe_out = (
                subprocess.check_output(
                    [
                        "git",
                        "describe",
                        "--dirty",
                        "--tags",
                        "--long",
                        "--abbrev=40",
                        "--match=v*",
                    ],
                    stderr=subprocess.STDOUT,
                )
                .decode()
                .split("-")
            )
        except subprocess.CalledProcessError:
            logger.debug("Error when running git describe")
            return {}

        info = {}

        if describe_out[-1].strip() == "dirty":
            info["dirty"] = True
            describe_out.pop()

        info["commit_sha"] = describe_out.pop().lstrip("g")
        info["distance_to_latest_tag"] = int(describe_out.pop())
        info["current_version"] = "-".join(describe_out).lstrip("v")

        return info

    @classmethod
    def add_path(cls, path):
        subprocess.check_output(["git", "add", "--update", path])

    @classmethod
    def add_extra_path(cls, path):
        """Stage a file that may be untracked or modified (used for --extra-files)."""
        subprocess.check_output(["git", "add", path])

    @classmethod
    def snapshot_index(cls):
        """The index as a tree id, to put back if the version commit fails; None if
        it can't be saved (unmerged paths)."""
        result = subprocess.run(["git", "write-tree"], capture_output=True)
        return result.stdout.decode().strip() if result.returncode == 0 else None

    @classmethod
    def restore_index(cls, tree, paths):
        if tree:
            subprocess.run(["git", "read-tree", tree], capture_output=True)
        else:
            subprocess.run(["git", "reset", "-q", "--", *paths], capture_output=True)

    @classmethod
    def tag(cls, sign, name, message):
        """
        Create a tag of the new_version in VCS.

        If only name is given, bumpversion uses a lightweight tag.
        Otherwise, it utilizes an annotated tag.
        """
        command = ["git", "tag", name]
        if sign:
            command += ["--sign"]
        if message:
            command += ["--message", message]
        subprocess.check_output(command)


class Mercurial(BaseVCS):

    _TEST_USABLE_COMMAND = ["hg", "root"]
    _COMMIT_COMMAND = ["hg", "commit", "--logfile"]

    @classmethod
    def latest_tag_info(cls):
        return {}

    @classmethod
    def assert_nondirty(cls):
        lines = [
            line.strip()
            for line in subprocess.check_output(["hg", "status", "-mard"]).splitlines()
            if not line.strip().startswith(b"??")
        ]

        if lines:
            raise WorkingDirectoryIsDirtyException(
                "Mercurial working directory is not clean:\n{}".format(
                    b"\n".join(lines).decode()
                )
            )

    @classmethod
    def add_path(cls, path):
        pass

    @classmethod
    def tag(cls, sign, name, message):
        command = ["hg", "tag", name]
        if sign:
            raise MercurialDoesNotSupportSignedTagsException(
                "Mercurial does not support signed tags."
            )
        if message:
            command += ["--message", message]
        subprocess.check_output(command)
