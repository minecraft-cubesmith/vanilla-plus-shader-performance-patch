"""Safe extraction and reproducible creation of shader ZIP archives."""

import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from vanilla_plus_dh.errors import ArchiveError, OutputError

MAX_ENTRIES: int = 5_000
MAX_TOTAL_BYTES: int = 256 * 1024 * 1024
FIXED_TIMESTAMP: tuple[int, int, int, int, int, int] = (1980, 1, 1, 0, 0, 0)

_FORBIDDEN_CHARACTERS: re.Pattern[str] = re.compile(pattern=r'[\x00-\x1f<>:"|?*\\]')
_WINDOWS_DEVICE: re.Pattern[str] = re.compile(
    pattern=r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?",
    flags=re.IGNORECASE,
)


def check_entry_name(name: str) -> None:
    """Reject entry names that could escape the target directory.

    Args:
        name: Entry name exactly as stored in the archive.

    Raises:
        ArchiveError: If the name is unsafe on any supported platform.
    """
    parts: list[str] = name.removesuffix("/").split("/")
    unsafe: bool = (
        name.startswith("/")
        or _FORBIDDEN_CHARACTERS.search(string=name) is not None
        or any(part in ("", ".", "..") for part in parts)
        or any(part != part.rstrip(" .") for part in parts)
        or any(_WINDOWS_DEVICE.fullmatch(string=part) for part in parts)
    )
    if unsafe:
        raise ArchiveError(f"Unsafe path in archive: {name!r}")


def _check_entries(entries: list[zipfile.ZipInfo]) -> None:
    """Validate every entry before anything is written to disk.

    Args:
        entries: Entries of the archive.

    Raises:
        ArchiveError: If an entry is unsafe or the archive is too large.
    """
    if len(entries) > MAX_ENTRIES:
        raise ArchiveError(f"Archive has too many entries ({len(entries)})")
    if sum(entry.file_size for entry in entries) > MAX_TOTAL_BYTES:
        raise ArchiveError("Archive is too large when uncompressed")

    seen: set[str] = set()
    for entry in entries:
        # ZipInfo normalises separators, so the raw name has to be checked too.
        check_entry_name(name=entry.orig_filename)
        check_entry_name(name=entry.filename)

        key: str = entry.filename.removesuffix("/").casefold()
        if key in seen:
            raise ArchiveError(f"Duplicate path in archive: {entry.filename!r}")
        seen.add(key)

        if entry.flag_bits & 0x1:
            raise ArchiveError(f"Encrypted entry in archive: {entry.filename!r}")
        if stat.S_ISLNK(entry.external_attr >> 16):
            raise ArchiveError(f"Symbolic link in archive: {entry.filename!r}")


def extract_archive(source: Path, target: Path) -> None:
    """Extract an archive after checking that all of it is safe.

    Args:
        source: ZIP archive to read. It is never modified.
        target: Existing, empty directory to extract into.

    Raises:
        ArchiveError: If the archive is unreadable, corrupt or unsafe.
    """
    try:
        with zipfile.ZipFile(file=source, mode="r") as archive:
            entries: list[zipfile.ZipInfo] = archive.infolist()
            _check_entries(entries=entries)

            for entry in entries:
                if entry.is_dir():
                    continue
                destination: Path = target.joinpath(
                    *PurePosixPath(entry.filename).parts
                )
                destination.parent.mkdir(parents=True, exist_ok=True)
                # Reading an entry in full also verifies its CRC.
                destination.write_bytes(archive.read(name=entry))
    except (zipfile.BadZipFile, NotImplementedError, EOFError, OSError) as error:
        raise ArchiveError(f"Cannot read archive {source}: {error}") from error


def list_files(root: Path) -> dict[str, Path]:
    """Map archive-style names to the files below a directory.

    Args:
        root: Directory to walk.

    Returns:
        Files keyed by POSIX relative path, in sorted order.
    """
    files: dict[str, Path] = {
        path.relative_to(root).as_posix(): path
        for path in root.rglob(pattern="*")
        if path.is_file()
    }
    return dict(sorted(files.items()))


def write_archive(root: Path, output: Path, overwrite: bool) -> None:
    """Pack a directory into a byte-for-byte reproducible archive.

    Entries are sorted, carry a fixed timestamp and are stored uncompressed, because
    compressed bytes depend on the zlib build.

    Args:
        root: Directory with the files to pack.
        output: Archive to create.
        overwrite: Whether an existing file may be replaced.

    Raises:
        OutputError: If the output exists or cannot be written.
    """
    if output.exists() and not overwrite:
        raise OutputError(f"Output already exists: {output} (use --overwrite)")

    temporary: Path | None = None
    try:
        # A sibling file keeps the final rename atomic on every platform.
        descriptor: int
        name: str
        descriptor, name = tempfile.mkstemp(
            suffix=".tmp", prefix=".vpdh-", dir=output.parent
        )
        temporary = Path(name)
        with os.fdopen(descriptor, mode="wb") as stream:
            with zipfile.ZipFile(file=stream, mode="w") as archive:
                for entry_name, path in list_files(root=root).items():
                    entry: zipfile.ZipInfo = zipfile.ZipInfo(
                        filename=entry_name, date_time=FIXED_TIMESTAMP
                    )
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFREG | 0o644) << 16
                    entry.compress_type = zipfile.ZIP_STORED
                    archive.writestr(zinfo_or_arcname=entry, data=path.read_bytes())
        temporary.chmod(mode=0o644)
        if overwrite:
            temporary.replace(target=output)
        else:
            _publish_new_file(source=temporary, output=output)
    except OSError as error:
        raise OutputError(f"Cannot write {output}: {error}") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _publish_new_file(source: Path, output: Path) -> None:
    """Copy a finished file to a path that must not exist yet.

    Args:
        source: Finished temporary file.
        output: Final path, created exclusively.

    Raises:
        OutputError: If the output appeared in the meantime.
    """
    try:
        with output.open(mode="xb") as stream:
            stream.write(source.read_bytes())
    except FileExistsError as error:
        raise OutputError(
            f"Output already exists: {output} (use --overwrite)"
        ) from error
