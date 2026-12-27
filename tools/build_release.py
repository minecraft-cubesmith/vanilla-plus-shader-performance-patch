"""Build the release archive, which patches the shader without Python.

The edits are defined in Python. This tool writes them to plain files that ``patch.sh``
and ``patch.ps1`` can apply, and packs both. Players never need Python.

The table ``patch.tsv`` has one record per line. The first column is the type:

- ``version``: patcher, shader, SHA-256 of its archive, SHA-256 of its content
- ``optimization``: identifier, option, summary
- ``option``: name, and ``on`` or the recommended value
- ``create``: group, path, purpose, payload
- ``insert``: group, path, purpose, payload, identifier, position, comment, pattern of
  the anchor line, pattern of the line after it

A payload is the name of a file in the folder ``payload``. Empty columns contain ``-``.
"""

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from vanilla_plus_dh import __version__  # noqa: E402
from vanilla_plus_dh.archive import FIXED_TIMESTAMP  # noqa: E402
from vanilla_plus_dh.edits import Edit, NewFile, Position  # noqa: E402
from vanilla_plus_dh.patches import VERSION_PATCHES, VersionPatch  # noqa: E402
from vanilla_plus_dh.recommended import settings_file  # noqa: E402

FOLDER: str = "vanilla-plus-dh-patcher"
SCRIPTS: tuple[str, ...] = ("patch.sh", "patch.ps1", "patch.cmd")
POSITIONS: dict[Position, str] = {
    Position.BEFORE: "before",
    Position.AFTER: "after",
    Position.END: "end",
}
# The scripts replace these with the lines of the original, which must not be in here.
PLACEHOLDERS: str = "screen=@SCREEN@\nsliders=@SLIDERS@\n"
_ESCAPES: dict[str, str] = {r"\s": r"[ \t]", r"\t": r"\t", r"\b": "[^A-Za-z0-9_]"}


def portable_pattern(pattern: str) -> str:
    """Translate a pattern to what awk and .NET both understand.

    Args:
        pattern: Pattern for the ``re`` module.

    Returns:
        The same pattern without escapes that awk does not know.

    Raises:
        ValueError: If it contains another escape.
    """

    def translate(match: re.Match[str]) -> str:
        """Translate one escape."""
        escape: str = match.group()
        if escape in _ESCAPES:
            return _ESCAPES[escape]
        if escape[1].isalnum():
            raise ValueError(f"No portable form of {escape} in {pattern}")
        return f"[{escape[1]}]"

    return re.sub(pattern=r"\\.", repl=translate, string=pattern)


def patch_files(patch: VersionPatch) -> dict[str, str]:
    """Describe a patch in plain files.

    Args:
        patch: Patch to describe.

    Returns:
        Contents, keyed by path below the folder of the patch.
    """
    version = patch.version
    rows: list[tuple[str, ...]] = [
        (
            "version",
            __version__,
            version.name,
            version.archive_sha256,
            version.content_sha256,
        )
    ]
    rows += [
        ("optimization", item.identifier, item.option, item.summary)
        for item in patch.optimizations
    ]
    for option, value in patch.recommended.patch_options.items():
        if value is False:
            raise ValueError(f"The scripts cannot switch {option} off")
        rows.append(("option", option, "on" if value is True else str(value)))

    files: dict[str, str] = {"settings.txt": settings_file(settings=patch.recommended)}
    groups: tuple[tuple[str, tuple[Edit, ...]], ...] = (
        ("compatibility", patch.build_edits(properties=PLACEHOLDERS)),
        ("performance", patch.build_performance_edits(enabled=frozenset())),
    )
    for group, edits in groups:
        for edit in edits:
            name: str = f"{len(files):03}.txt"
            if isinstance(edit, NewFile):
                files[f"payload/{name}"] = edit.content
                rows.append(("create", group, edit.path, edit.purpose, name))
                continue
            files[f"payload/{name}"] = edit.payload.strip("\n") + "\n"
            anchor, _, following = edit.anchor.partition(r"\r?\n")
            rows.append(
                (
                    *("insert", group, edit.path, edit.purpose, name),
                    *(edit.identifier, POSITIONS[edit.position], edit.comment),
                    portable_pattern(pattern=anchor) or "-",
                    # The second pattern starts at the beginning of its line.
                    f"^{portable_pattern(pattern=following)}" if following else "-",
                )
            )
    for row in rows:
        if any(not cell or re.search(r"[\t\r\n]", cell) for cell in row):
            raise ValueError(f"Cannot write this record: {row}")
    files["patch.tsv"] = "".join("\t".join(row) + "\n" for row in rows)
    return files


def build(output: Path) -> None:
    """Write the release archive.

    Args:
        output: Archive to create or replace.
    """
    files: dict[str, bytes] = {
        name: (ROOT / name).read_text(encoding="utf-8").encode()
        for name in ("README.md", "LICENSE")
    }
    for name in SCRIPTS:
        # Reading as text makes the line endings independent of the checkout.
        text: str = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        files[name] = (
            text if name.endswith(".sh") else text.replace("\n", "\r\n")
        ).encode()
    # The scripts know one version of the shader: the newest one.
    for name, content in patch_files(patch=VERSION_PATCHES[-1]).items():
        files[f"patch/{name}"] = content.encode()

    with zipfile.ZipFile(file=output, mode="w") as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(f"{FOLDER}/{name}", date_time=FIXED_TIMESTAMP)
            entry.create_system = 3
            mode: int = 0o755 if name.endswith(".sh") else 0o644
            entry.external_attr = (0o100000 | mode) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(zinfo_or_arcname=entry, data=data)


def main() -> None:
    """Run the command-line interface."""
    parser = argparse.ArgumentParser(description="Build the release archive.")
    parser.add_argument("output", type=Path, help="ZIP archive to create")
    build(output=parser.parse_args().output)


if __name__ == "__main__":
    main()
