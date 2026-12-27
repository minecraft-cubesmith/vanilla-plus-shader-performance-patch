"""Patching workflow: extract, identify, edit, verify, pack."""

import difflib
import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from vanilla_plus_dh import __version__
from vanilla_plus_dh.archive import extract_archive, list_files, write_archive
from vanilla_plus_dh.edits import Edit, Insertion, apply_insertion
from vanilla_plus_dh.errors import ArchiveError, EditError, OutputError
from vanilla_plus_dh.optimizations import Optimization
from vanilla_plus_dh.patches import VERSION_PATCHES, VersionPatch
from vanilla_plus_dh.recommended import apply_defaults, settings_file
from vanilla_plus_dh.validation import (
    MANIFEST_NAME,
    SupportedVersion,
    build_manifest,
    check_not_patched,
    file_sha256,
    identify_version,
    read_text,
    verify_patch,
    write_text,
)

LOGGER: logging.Logger = logging.getLogger(name=__name__)


@dataclass(frozen=True, kw_only=True)
class PatchRequest:
    """What the user asked for.

    Attributes:
        source: Original shader archive.
        output: Archive to create.
        optimize: Whether optimizations start switched on.
        skipped_optimizations: Optimizations to leave out.
        dry_run: Whether to stop before writing the output.
        overwrite: Whether an existing output may be replaced.
        with_diff: Whether to compute a local diff.
        recommended: Whether to start with the recommended settings.
        try_unknown: Whether to try the newest patch on an unknown shader version.
    """

    source: Path
    output: Path
    optimize: bool = False
    skipped_optimizations: frozenset[str] = frozenset()
    dry_run: bool = False
    overwrite: bool = False
    with_diff: bool = False
    recommended: bool = False
    try_unknown: bool = False


@dataclass(frozen=True, kw_only=True)
class PatchResult:
    """What was done.

    Attributes:
        version: Shader version that was patched.
        official_archive: Whether the input is the official archive, byte for byte.
        compatibility_edits: Edits for DH compatibility.
        performance_edits: Edits that add the performance options.
        optimizations: Optimizations that start switched on.
        output_sha256: Hash of the output, or None after a dry run.
        diff: Unified diff, or an empty string if not requested.
        settings_path: Settings file that was written, or None.
    """

    version: str
    official_archive: bool
    compatibility_edits: tuple[Edit, ...]
    performance_edits: tuple[Edit, ...]
    optimizations: tuple[Optimization, ...]
    output_sha256: str | None
    diff: str
    settings_path: Path | None = None


def _check_paths(request: PatchRequest) -> None:
    """Fail early on unusable paths.

    Args:
        request: What the user asked for.

    Raises:
        ArchiveError: If the input is not a file.
        OutputError: If the output is the input, exists, or has no folder.
    """
    if not request.source.is_file():
        raise ArchiveError(f"Input file not found: {request.source}")
    if request.output.exists() and request.output.samefile(request.source):
        raise OutputError("Input and output are the same file")
    if request.output.is_dir():
        raise OutputError(f"Output is a folder: {request.output}")
    if request.dry_run:
        return
    if request.output.exists() and not request.overwrite:
        raise OutputError(f"Output already exists: {request.output} (use --overwrite)")
    if not request.output.parent.is_dir():
        raise OutputError(f"Output folder does not exist: {request.output.parent}")


def apply_edits(root: Path, edits: tuple[Edit, ...]) -> None:
    """Apply edits to an extracted shader pack.

    Args:
        root: Directory with the files to change.
        edits: Edits to apply, in order.

    Raises:
        EditError: If a file is missing, already exists, or does not match.
    """
    for edit in edits:
        path: Path = root / edit.path
        if isinstance(edit, Insertion):
            if not path.is_file():
                raise EditError(f"File to modify is missing: {edit.path}")
            write_text(
                path=path,
                text=apply_insertion(text=read_text(path=path), edit=edit),
            )
        else:
            if path.exists():
                raise EditError(f"File to create already exists: {edit.path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            write_text(path=path, text=edit.content)
        LOGGER.debug("Applied %s: %s", edit.path, edit.purpose)


def build_diff(original: Path, patched: Path) -> str:
    """Compare two shader trees.

    Args:
        original: Untouched extracted archive.
        patched: Patched copy of it.

    Returns:
        A unified diff. It quotes the original shader, so it must stay private.
    """
    before: dict[str, Path] = list_files(root=original)
    after: dict[str, Path] = list_files(root=patched)
    lines: list[str] = []
    for name, path in after.items():
        old: str = read_text(path=before[name]) if name in before else ""
        if name in before and before[name].read_bytes() == path.read_bytes():
            continue
        lines.extend(
            difflib.unified_diff(
                a=old.splitlines(),
                b=read_text(path=path).splitlines(),
                fromfile=f"original/{name}",
                tofile=f"patched/{name}",
                lineterm="",
            )
        )
    return "\n".join(lines)


def run(
    request: PatchRequest,
    version_patches: tuple[VersionPatch, ...] = VERSION_PATCHES,
) -> PatchResult:
    """Patch a shader archive.

    Args:
        request: What the user asked for.
        version_patches: Known releases. Tests replace it with synthetic ones.

    Returns:
        A description of what was done.

    Raises:
        PatcherError: If the input is unsuitable or any check fails.
    """
    _check_paths(request=request)
    source_hash: str = file_sha256(path=request.source)

    with tempfile.TemporaryDirectory(prefix="vpdh-") as workspace:
        original: Path = Path(workspace) / "original"
        patched: Path = Path(workspace) / "patched"
        original.mkdir()

        LOGGER.info("Extracting %s", request.source)
        extract_archive(source=request.source, target=original)
        check_not_patched(root=original)

        version: SupportedVersion = identify_version(
            archive_hash=source_hash,
            root=original,
            supported=tuple(patch.version for patch in version_patches),
            try_unknown=request.try_unknown,
        )
        LOGGER.info("Identified Vanilla Plus Shader %s", version.name)
        # An unknown version, if allowed, gets the patch of the newest known one.
        patch: VersionPatch = next(
            (patch for patch in version_patches if patch.version == version),
            version_patches[-1],
        )

        compatibility: tuple[Edit, ...] = patch.build_edits(
            properties=read_text(path=original / "shaders/shaders.properties")
        )
        optimizations: tuple[Optimization, ...] = tuple(
            optimization
            for optimization in patch.optimizations
            if request.optimize
            and optimization.identifier not in request.skipped_optimizations
        )
        performance: tuple[Edit, ...] = patch.build_performance_edits(
            enabled=frozenset(item.identifier for item in optimizations)
        )
        if request.recommended:
            performance = apply_defaults(edits=performance, settings=patch.recommended)
        edits: tuple[Edit, ...] = (*compatibility, *performance)

        shutil.copytree(src=original, dst=patched)
        apply_edits(root=patched, edits=edits)
        verify_patch(original=original, patched=patched, edits=edits)
        LOGGER.info("Verified %d edits", len(edits))

        diff: str = (
            build_diff(original=original, patched=patched) if request.with_diff else ""
        )
        write_text(
            path=patched / MANIFEST_NAME,
            text=build_manifest(
                patcher_version=__version__,
                shader_version=version.name,
                source_sha256=version.content_sha256,
                optimizations=tuple(item.identifier for item in optimizations),
            ),
        )

        output_hash: str | None = None
        settings_path: Path | None = None
        if not request.dry_run:
            write_archive(
                root=patched, output=request.output, overwrite=request.overwrite
            )
            output_hash = file_sha256(path=request.output)
            LOGGER.info("Wrote %s", request.output)
            # Iris keeps the choices of the player in this file, so never replace it.
            settings: Path = request.output.with_name(f"{request.output.name}.txt")
            if request.recommended and not settings.exists():
                write_text(
                    path=settings, text=settings_file(settings=patch.recommended)
                )
                settings_path = settings

    if file_sha256(path=request.source) != source_hash:
        raise ArchiveError("The input archive changed while it was being patched")

    return PatchResult(
        version=version.name,
        official_archive=source_hash == version.archive_sha256,
        compatibility_edits=compatibility,
        performance_edits=performance,
        optimizations=optimizations,
        output_sha256=output_hash,
        diff=diff,
        settings_path=settings_path,
    )
