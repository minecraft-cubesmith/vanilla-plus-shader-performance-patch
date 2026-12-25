"""Tests for safe extraction and reproducible archives."""

import io
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from vanilla_plus_dh import archive
from vanilla_plus_dh.errors import ArchiveError, OutputError


class ArchiveTestCase(unittest.TestCase):
    """Base class with a temporary folder."""

    def setUp(self) -> None:
        """Create the folder."""
        temporary: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder: Path = Path(temporary.name)
        self.target: Path = self.folder / "target"
        self.target.mkdir()

    def write_zip(self, entries: list[tuple[str | zipfile.ZipInfo, bytes]]) -> Path:
        """Write an archive with the given entries.

        Args:
            entries: Names or entry descriptions, with their content.

        Returns:
            Path of the archive.
        """
        path: Path = self.folder / "input.zip"
        with zipfile.ZipFile(file=path, mode="w") as stream:
            for name, data in entries:
                stream.writestr(zinfo_or_arcname=name, data=data)
        return path


class ExtractionTests(ArchiveTestCase):
    """Extraction accepts normal archives and nothing else."""

    def test_extracts_nested_files(self) -> None:
        """Regular files keep their content."""
        source: Path = self.write_zip(entries=[("shaders/world-1/a.fsh", b"x\r\n")])
        archive.extract_archive(source=source, target=self.target)
        content: bytes = (self.target / "shaders/world-1/a.fsh").read_bytes()
        self.assertEqual(first=content, second=b"x\r\n")

    def test_rejects_unsafe_names(self) -> None:
        """Names that escape the folder or break on Windows are refused."""
        names: tuple[str, ...] = (
            "../evil",
            "shaders/../../evil",
            "/etc/passwd",
            "C:/evil",
            "shaders\\..\\evil",
            "shaders//a",
            "./a",
            "shaders/nul.txt",
            "shaders/a.",
            "shaders/a ",
            "shaders/a\nb",
            "",
        )
        for name in names:
            with self.subTest(name=name), self.assertRaises(ArchiveError):
                archive.check_entry_name(name=name)

    def test_nothing_is_written_when_one_entry_is_unsafe(self) -> None:
        """Validation happens before extraction."""
        source: Path = self.write_zip(entries=[("ok.txt", b""), ("../evil", b"")])
        with self.assertRaises(ArchiveError):
            archive.extract_archive(source=source, target=self.target)
        self.assertEqual(first=list(self.target.iterdir()), second=[])
        self.assertFalse(expr=(self.folder / "evil").exists())

    def test_rejects_symbolic_links(self) -> None:
        """Links could point outside of the folder."""
        link: zipfile.ZipInfo = zipfile.ZipInfo(filename="shaders/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        source: Path = self.write_zip(entries=[(link, b"/etc")])
        with self.assertRaisesRegex(ArchiveError, "Symbolic link"):
            archive.extract_archive(source=source, target=self.target)

    def test_rejects_names_that_differ_only_in_case(self) -> None:
        """They would overwrite each other on Windows and macOS."""
        source: Path = self.write_zip(entries=[("a/B.txt", b"1"), ("a/b.txt", b"2")])
        with self.assertRaisesRegex(ArchiveError, "Duplicate"):
            archive.extract_archive(source=source, target=self.target)

    def test_rejects_oversized_archives(self) -> None:
        """Limits protect against decompression bombs."""
        source: Path = self.write_zip(entries=[("a", b"12345"), ("b", b"")])
        with mock.patch.object(target=archive, attribute="MAX_TOTAL_BYTES", new=4):
            with self.assertRaisesRegex(ArchiveError, "too large"):
                archive.extract_archive(source=source, target=self.target)
        with mock.patch.object(target=archive, attribute="MAX_ENTRIES", new=1):
            with self.assertRaisesRegex(ArchiveError, "too many"):
                archive.extract_archive(source=source, target=self.target)

    def test_rejects_corrupt_data(self) -> None:
        """A wrong checksum aborts the extraction."""
        source: Path = self.write_zip(entries=[("a.txt", b"original")])
        source.write_bytes(source.read_bytes().replace(b"original", b"tampered", 1))
        with self.assertRaises(ArchiveError):
            archive.extract_archive(source=source, target=self.target)

    def test_rejects_other_files(self) -> None:
        """A file that is no ZIP archive gives a clear error."""
        source: Path = self.folder / "input.zip"
        source.write_bytes(b"not a zip")
        with self.assertRaises(ArchiveError):
            archive.extract_archive(source=source, target=self.target)


class CreationTests(ArchiveTestCase):
    """Created archives are reproducible and never replace files by accident."""

    def test_is_reproducible(self) -> None:
        """Order of creation and modification times do not matter."""
        results: list[bytes] = []
        for index, names in enumerate((("b", "a/c"), ("a/c", "b"))):
            root: Path = self.folder / f"root{index}"
            for name in names:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(data=name)
            output: Path = self.folder / f"{index}.zip"
            archive.write_archive(root=root, output=output, overwrite=False)
            results.append(output.read_bytes())
        self.assertEqual(first=results[0], second=results[1])
        with zipfile.ZipFile(file=io.BytesIO(results[0])) as stream:
            self.assertEqual(first=stream.namelist(), second=["a/c", "b"])
            self.assertIsNone(obj=stream.testzip())

    def test_overwrites_only_on_request(self) -> None:
        """An existing file survives unless the caller allows it."""
        (self.target / "a").write_text(data="new")
        output: Path = self.folder / "out.zip"
        output.write_text(data="precious")
        with self.assertRaises(OutputError):
            archive.write_archive(root=self.target, output=output, overwrite=False)
        self.assertEqual(first=output.read_text(), second="precious")
        archive.write_archive(root=self.target, output=output, overwrite=True)
        self.assertTrue(expr=zipfile.is_zipfile(filename=output))
        self.assertEqual(first=list(self.folder.glob(pattern=".vpdh-*")), second=[])


if __name__ == "__main__":
    unittest.main()
