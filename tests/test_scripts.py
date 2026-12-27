"""Tests of the scripts for players: they have to do exactly what the package does."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests.synthetic_pack import build_archive, synthetic_files
from vanilla_plus_dh.cli import main as run_package

ROOT: Path = Path(__file__).resolve().parent.parent
MODES: tuple[tuple[str, ...], ...] = (
    (),
    ("--optimize",),
    ("--neutral",),
    ("--skip-optimization", "skip-unused-sky"),
)
UNKNOWN: str = "--try-unknown-version"


def script_commands(folder: Path) -> dict[str, list[str]]:
    """Find the ways to run the scripts on this system.

    Args:
        folder: Extracted release.

    Returns:
        Commands without arguments, keyed by a name for messages.
    """
    commands: dict[str, list[str]] = {}
    if os.name == "nt":
        commands["cmd"] = [str(folder / "patch.cmd")]
    else:
        # On macOS this is bash 3.2.
        commands["bash"] = ["/bin/bash", str(folder / "patch.sh")]
    if shell := shutil.which("pwsh"):
        script: str = str(folder / "patch.ps1")
        commands["pwsh"] = [shell, "-NoProfile", "-File", script]
    return commands


class ScriptTests(unittest.TestCase):
    """The release is built once, and each script runs in its own process."""

    @classmethod
    def setUpClass(cls) -> None:
        """Build and extract the release and create a pack."""
        temporary = tempfile.TemporaryDirectory(prefix="vpdh test ")
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name).resolve()
        release: Path = cls.folder / "release.zip"
        subprocess.run(
            [sys.executable, str(ROOT / "tools/build_release.py"), str(release)],
            check=True,
        )
        with zipfile.ZipFile(release) as archive:
            archive.extractall(cls.folder)
        cls.commands = script_commands(folder=cls.folder / "vanilla-plus-dh-patcher")
        cls.source = cls.folder / "my pack (1) ñ.zip"
        cls.source.write_bytes(build_archive(files=synthetic_files()))

    def run_script(
        self, command: list[str], *arguments: str | Path
    ) -> subprocess.CompletedProcess[bytes]:
        """Run a script without a terminal."""
        return subprocess.run(
            [*command, *map(str, arguments)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            cwd=self.folder,
        )

    def test_same_archive_as_the_package(self) -> None:
        """Every byte of the archive and of the settings file is the same."""
        for number, mode in enumerate(MODES):
            expected: Path = self.folder / f"package {number}.zip"
            arguments: list[str] = ["--input", str(self.source), UNKNOWN, *mode]
            self.assertEqual(run_package([*arguments, "--output", str(expected)]), 0)
            for name, command in self.commands.items():
                with self.subTest(script=name, mode=mode):
                    output: Path = self.folder / f"{name} {number}.zip"
                    result = self.run_script(command, *arguments, "--output", output)
                    self.assertEqual(result.returncode, 0, msg=result.stderr)
                    self.assertEqual(output.read_bytes(), expected.read_bytes())
                    settings: list[Path] = [
                        path.with_name(f"{path.name}.txt")
                        for path in (output, expected)
                    ]
                    self.assertEqual(*(path.exists() for path in settings))
                    if settings[0].exists():
                        self.assertEqual(*(path.read_bytes() for path in settings))

    def test_default_output(self) -> None:
        """The archive goes next to the input, and nothing is replaced."""
        for name, command in self.commands.items():
            with self.subTest(script=name):
                source: Path = self.folder / f"{name}.zip"
                shutil.copyfile(self.source, source)
                output: Path = self.folder / f"{name} DH.zip"
                settings: Path = self.folder / f"{name} DH.zip.txt"
                settings.write_text("mine", encoding="utf-8")

                dry = self.run_script(command, source, UNKNOWN, "--dry-run")
                self.assertEqual(dry.returncode, 0, msg=dry.stderr)
                self.assertFalse(output.exists())
                for extra, code in (((), 0), ((), 1), (("--overwrite",), 0)):
                    result = self.run_script(command, source, UNKNOWN, *extra)
                    self.assertEqual(result.returncode, code, msg=result.stderr)
                self.assertEqual(settings.read_text(encoding="utf-8"), "mine")
                self.assertEqual(source.read_bytes(), self.source.read_bytes())
                self.assertEqual(list(self.folder.glob(".vpdh*")), [])

                # What was patched once is refused.
                again = self.run_script(command, output, UNKNOWN)
                self.assertEqual(again.returncode, 1)
                self.assertIn(b"already patched", again.stderr)

    def test_failures(self) -> None:
        """Wrong inputs and arguments give an error and no archive."""
        broken: Path = self.folder / "broken.zip"
        with (
            zipfile.ZipFile(self.source) as old,
            zipfile.ZipFile(broken, mode="w") as new,
        ):
            for name in old.namelist():
                data: bytes = old.read(name)
                if name.endswith("program/post/bloom.fsh"):
                    data = re.sub(rb"(?m)^vec3 makeBloomBuffer", b"vec3 other", data)
                new.writestr(name, data)
        text: Path = self.folder / "text.zip"
        text.write_text("no archive", encoding="utf-8")
        output: Path = self.folder / "failure.zip"

        for arguments, code, message in (
            ((self.source,), 1, b"Unknown or modified shader"),
            ((broken, UNKNOWN), 1, b"expected 1 match, found 0"),
            ((text,), 1, b"Cannot read archive"),
            ((self.folder / "missing.zip",), 1, b"not found"),
            ((self.source, "--wrong"), 2, b"Unknown option"),
            ((self.source, "--skip-optimization", "x"), 2, b"Unknown optimization"),
            ((self.source, "--neutral", "--optimize"), 2, b"do not work together"),
        ):
            for name, command in self.commands.items():
                with self.subTest(script=name, message=message):
                    result = self.run_script(command, *arguments, "--output", output)
                    self.assertEqual(result.returncode, code, msg=result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
