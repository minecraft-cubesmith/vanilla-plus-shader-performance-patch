"""Marked insertions that can be verified and undone.

Every change to an original file is an insertion between two markers. Original text is
never replaced or deleted, so removing the marked blocks must give back the original
file byte for byte. The patcher uses that property to verify its own work.
"""

import re
from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

from vanilla_plus_dh.errors import EditError

MARKER: str = "VPDH"


class Position(Enum):
    """Where a block goes, relative to the line that contains the anchor."""

    BEFORE = "before"
    AFTER = "after"
    END = "end of file"


@dataclass(frozen=True, kw_only=True)
class Insertion:
    r"""One block of text added to an original file.

    Attributes:
        identifier: Unique, stable name that is written into the markers.
        path: File to change, relative to the root of the archive.
        position: Where the block goes.
        payload: Text of the block, with ``\n`` line endings.
        purpose: One-line explanation for the summary.
        anchor: Pattern to search for. Unused for ``Position.END``.
        comment: Line comment syntax of the file.
    """

    identifier: str
    path: str
    position: Position
    payload: str
    purpose: str
    anchor: str = ""
    comment: str = "//"


@dataclass(frozen=True, kw_only=True)
class NewFile:
    r"""One file added to the shader pack.

    Attributes:
        path: File to create, relative to the root of the archive.
        content: Text of the file, with ``\n`` line endings.
        purpose: One-line explanation for the summary.
    """

    path: str
    content: str
    purpose: str


Edit: TypeAlias = Insertion | NewFile


def _newline_of(text: str) -> str:
    r"""Return the line ending that a text uses.

    Args:
        text: Text to inspect.

    Returns:
        ``\r\n`` or ``\n``.
    """
    return "\r\n" if "\r\n" in text else "\n"


def apply_insertion(text: str, edit: Insertion) -> str:
    """Insert a marked block into a text.

    Args:
        text: Current content of the file.
        edit: Block to insert.

    Returns:
        The new content.

    Raises:
        EditError: If the anchor does not match exactly once.
    """
    newline: str = _newline_of(text=text)
    kind: str = "END-OF-FILE" if edit.position is Position.END else "BEGIN"
    lines: list[str] = [
        f"{edit.comment} [{MARKER}:{kind} {edit.identifier}]",
        *edit.payload.strip("\n").split("\n"),
        f"{edit.comment} [{MARKER}:END {edit.identifier}]",
    ]
    block: str = newline.join(lines)

    if edit.position is Position.END:
        return f"{text}{newline}{block}"

    matches: list[re.Match[str]] = list(
        re.finditer(pattern=edit.anchor, string=text, flags=re.MULTILINE)
    )
    if len(matches) != 1:
        raise EditError(
            f"{edit.path}: edit '{edit.identifier}' expected 1 match, "
            f"found {len(matches)}"
        )

    index: int
    if edit.position is Position.BEFORE:
        index = text.rfind("\n", 0, matches[0].start()) + 1
    else:
        line_end: int = text.find("\n", matches[0].end())
        if line_end == -1:
            raise EditError(f"{edit.path}: no line after '{edit.identifier}'")
        index = line_end + 1
    return f"{text[:index]}{block}{newline}{text[index:]}"


def strip_insertions(text: str) -> str:
    """Remove every marked block from a text.

    Args:
        text: Patched content.

    Returns:
        The content without the blocks and their markers.
    """
    without_tail: str = re.sub(
        pattern=(
            rf"\r?\n[^\n]*\[{MARKER}:END-OF-FILE ([\w-]+)\]\r?\n"
            rf".*?\[{MARKER}:END \1\]"
        ),
        repl="",
        string=text,
        flags=re.DOTALL,
    )
    return re.sub(
        pattern=(
            rf"^[^\n]*\[{MARKER}:BEGIN ([\w-]+)\]\r?\n"
            rf".*?^[^\n]*\[{MARKER}:END \1\]\r?\n"
        ),
        repl="",
        string=without_tail,
        flags=re.DOTALL | re.MULTILINE,
    )
