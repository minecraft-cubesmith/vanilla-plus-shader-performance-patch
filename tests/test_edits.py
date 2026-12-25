"""Tests for marked insertions."""

import unittest

from vanilla_plus_dh.edits import (
    Insertion,
    Position,
    apply_insertion,
    strip_insertions,
)
from vanilla_plus_dh.errors import EditError

SOURCE: str = "first\r\nvoid main() {\r\n}\r\nlast"


def insertion(position: Position, anchor: str = "", name: str = "one") -> Insertion:
    """Create an insertion for the tests.

    Args:
        position: Where the block goes.
        anchor: Pattern to search for.
        name: Identifier of the block.

    Returns:
        The insertion.
    """
    return Insertion(
        identifier=name,
        path="a.fsh",
        position=position,
        anchor=anchor,
        payload="x\ny",
        purpose="test",
    )


class InsertionTests(unittest.TestCase):
    """Blocks land in the right place and can be removed again."""

    def test_before_and_after(self) -> None:
        """Blocks surround the anchor line and use the file's line endings."""
        before: str = apply_insertion(
            text=SOURCE, edit=insertion(position=Position.BEFORE, anchor=r"^void main")
        )
        after: str = apply_insertion(
            text=SOURCE, edit=insertion(position=Position.AFTER, anchor=r"^void main")
        )
        block: str = "// [VPDH:BEGIN one]\r\nx\r\ny\r\n// [VPDH:END one]\r\n"
        self.assertEqual(first=before, second=SOURCE.replace("void", f"{block}void"))
        self.assertEqual(first=after, second=SOURCE.replace("{\r\n", f"{{\r\n{block}"))

    def test_removal_restores_the_original(self) -> None:
        """Several blocks, including two at the end, can be removed."""
        for source in (SOURCE, SOURCE + "\r\n", SOURCE.replace("\r\n", "\n")):
            text: str = source
            for edit in (
                insertion(position=Position.BEFORE, anchor="^void", name="a"),
                insertion(position=Position.AFTER, anchor="^void", name="b"),
                insertion(position=Position.END, name="c"),
                insertion(position=Position.END, name="d"),
            ):
                text = apply_insertion(text=text, edit=edit)
            with self.subTest(source=source):
                self.assertEqual(first=text.count("[VPDH:"), second=8)
                self.assertEqual(first=strip_insertions(text=text), second=source)

    def test_aborts_unless_there_is_exactly_one_match(self) -> None:
        """Missing and ambiguous anchors are errors."""
        for anchor, count in (("missing", 0), ("st", 2)):
            with (
                self.subTest(anchor=anchor),
                self.assertRaisesRegex(EditError, f"expected 1 match, found {count}"),
            ):
                apply_insertion(
                    text=SOURCE,
                    edit=insertion(position=Position.BEFORE, anchor=anchor),
                )


if __name__ == "__main__":
    unittest.main()
