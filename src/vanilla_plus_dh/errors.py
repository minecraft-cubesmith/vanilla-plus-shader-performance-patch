"""Exceptions that the patcher reports to the user."""


class PatcherError(Exception):
    """Base class for every expected failure."""


class ArchiveError(PatcherError):
    """The input is not a safe, readable ZIP archive."""


class UnsupportedVersionError(PatcherError):
    """The archive is not a shader version that this tool knows."""


class AlreadyPatchedError(PatcherError):
    """The archive was produced by this tool."""


class EditError(PatcherError):
    """An edit did not match the source, or changed more than it should."""


class OutputError(PatcherError):
    """The output archive cannot be written."""
