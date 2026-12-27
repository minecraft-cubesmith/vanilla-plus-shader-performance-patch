"""Identification of shader versions and verification of patched files."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from vanilla_plus_dh.archive import list_files
from vanilla_plus_dh.edits import Edit, Insertion, NewFile, strip_insertions
from vanilla_plus_dh.errors import (
    AlreadyPatchedError,
    EditError,
    UnsupportedVersionError,
)

MANIFEST_NAME: str = "vpdh-manifest.json"
SHADER_PREFIX: str = "shaders/"
ENCODING: str = "utf-8"


@dataclass(frozen=True, kw_only=True)
class SupportedVersion:
    """Identity of a shader release that can be patched.

    Attributes:
        name: Version number.
        archive_sha256: Hash of the official archive.
        content_sha256: Hash of everything below ``shaders/``, which stays the same
            when a user repacks the archive.
    """

    name: str
    archive_sha256: str
    content_sha256: str


def file_sha256(path: Path) -> str:
    """Hash a file.

    Args:
        path: File to read.

    Returns:
        Hexadecimal SHA-256 digest.
    """
    with path.open(mode="rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def content_sha256(root: Path) -> str:
    """Hash the names and contents of all shader files.

    Args:
        root: Directory with the extracted archive.

    Returns:
        Hexadecimal SHA-256 digest.
    """
    digest: hashlib._Hash = hashlib.sha256()
    for name, path in list_files(root=root).items():
        if name.startswith(SHADER_PREFIX):
            digest.update(f"{name}\0{file_sha256(path=path)}\n".encode())
    return digest.hexdigest()


def check_not_patched(root: Path) -> None:
    """Refuse archives that this tool has already patched.

    Args:
        root: Directory with the extracted archive.

    Raises:
        AlreadyPatchedError: If the patch manifest or modules are present.
    """
    if (root / MANIFEST_NAME).exists() or (root / "shaders/lib/vpdh").exists():
        raise AlreadyPatchedError(
            "This archive is already patched. Use the original download as input."
        )


def identify_version(
    archive_hash: str,
    root: Path,
    supported: tuple[SupportedVersion, ...],
    try_unknown: bool = False,
) -> SupportedVersion:
    """Find out which supported release an archive contains.

    Args:
        archive_hash: SHA-256 digest of the input archive.
        root: Directory with the extracted archive.
        supported: Releases that can be patched.
        try_unknown: Return a new entry for unknown content instead of an error.

    Returns:
        The matching release.

    Raises:
        UnsupportedVersionError: If the content matches no supported release.
    """
    if not (root / "shaders/shaders.properties").is_file():
        raise UnsupportedVersionError(
            "No shaders/shaders.properties at the top level: not a shader pack, "
            "or it was zipped inside an extra folder."
        )

    content_hash: str = content_sha256(root=root)
    for version in supported:
        if version.content_sha256 == content_hash:
            return version

    if try_unknown:
        return SupportedVersion(
            name="unknown", archive_sha256=archive_hash, content_sha256=content_hash
        )

    names: str = ", ".join(version.name for version in supported)
    raise UnsupportedVersionError(
        "Unknown or modified shader. Supported Vanilla Plus versions: "
        f"{names}.\n  Archive SHA-256: {archive_hash}\n"
        f"  Content SHA-256: {content_hash}"
    )


def read_text(path: Path) -> str:
    """Read a text file without translating line endings.

    Args:
        path: File to read.

    Returns:
        The decoded content.
    """
    return path.read_bytes().decode(encoding=ENCODING)


def write_text(path: Path, text: str) -> None:
    """Write a text file without translating line endings.

    Args:
        path: File to write.
        text: Content to encode.
    """
    path.write_bytes(text.encode(encoding=ENCODING))


def verify_patch(original: Path, patched: Path, edits: tuple[Edit, ...]) -> None:
    """Prove that a patched tree contains the planned edits and nothing else.

    Args:
        original: Untouched extracted archive.
        patched: Patched copy of it, without the manifest.
        edits: Edits that were planned.

    Raises:
        EditError: If anything is missing, extra or different.
    """
    before: dict[str, Path] = list_files(root=original)
    after: dict[str, Path] = list_files(root=patched)
    created: dict[str, NewFile] = {
        edit.path: edit for edit in edits if isinstance(edit, NewFile)
    }
    changed: set[str] = {edit.path for edit in edits if isinstance(edit, Insertion)}

    if set(after) != set(before) | set(created):
        difference: list[str] = sorted(set(after) ^ (set(before) | set(created)))
        raise EditError(f"Unexpected or missing files: {', '.join(difference)}")

    for name, new_file in created.items():
        if read_text(path=after[name]) != new_file.content:
            raise EditError(f"{name}: created file differs from its source")

    for name, path in before.items():
        if name not in changed:
            if file_sha256(path=path) != file_sha256(path=after[name]):
                raise EditError(f"{name}: changed although no edit targets it")
        elif strip_insertions(text=read_text(path=after[name])) != read_text(path=path):
            raise EditError(f"{name}: differs from the original outside marked blocks")

    for edit in edits:
        if isinstance(edit, Insertion):
            text: str = read_text(path=after[edit.path])
            if text.count(f"END {edit.identifier}]") != 1:
                raise EditError(f"{edit.path}: '{edit.identifier}' was not applied")


def build_manifest(
    patcher_version: str,
    shader_version: str,
    source_sha256: str,
    optimizations: tuple[str, ...],
) -> str:
    """Describe a patched archive without anything that varies between runs.

    Args:
        patcher_version: Version of this tool.
        shader_version: Version of the shader that was patched.
        source_sha256: Content hash of the original shader files.
        optimizations: Identifiers of the enabled optimizations.

    Returns:
        JSON text.
    """
    manifest: dict[str, object] = {
        "notice": (
            "Private, locally modified copy of Vanilla Plus Shader by RRe36 "
            "(All Rights Reserved). Do not redistribute."
        ),
        "patcher": "vanilla-plus-dh-patcher",
        "patcher_version": patcher_version,
        "shader_version": shader_version,
        "source_content_sha256": source_sha256,
        "optimizations": list(optimizations),
    }
    return json.dumps(obj=manifest, indent=2) + "\n"
