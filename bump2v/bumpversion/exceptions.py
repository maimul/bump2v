class BumpVersionException(Exception):
    """Custom base class for all BumpVersion exception types."""


class IncompleteVersionRepresentationException(BumpVersionException):
    def __init__(self, message):
        self.message = message


class MissingValueForSerializationException(BumpVersionException):
    def __init__(self, message):
        self.message = message


class WorkingDirectoryIsDirtyException(BumpVersionException):
    def __init__(self, message):
        self.message = message


class MercurialDoesNotSupportSignedTagsException(BumpVersionException):
    def __init__(self, message):
        self.message = message


class VersionNotFoundException(BumpVersionException):
    """A version number was not found in a source file."""


class UsageException(BumpVersionException):
    """The arguments can't describe a bump (no part, an unknown part). `code` is stable."""

    def __init__(self, code, message, hint=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


class NoCurrentVersionException(BumpVersionException):
    """No config with current_version, no tag and no --current-version."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class CommitFailedException(BumpVersionException):
    """The version commit was refused (a hook, signing); the files were put back."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message
