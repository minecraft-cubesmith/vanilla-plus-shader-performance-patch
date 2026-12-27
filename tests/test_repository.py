"""Tests that keep third-party material and stray files out of the repository."""

import re
import unittest
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent
IGNORED: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "build",
        "dist",
        ".mypy_cache",
        ".ruff_cache",
    }
)
ALLOWED_SUFFIXES: frozenset[str] = frozenset(
    {
        *(".py", ".glsl", ".md", ".toml", ".yml", ".lock", ".json", ""),
        *(".sh", ".ps1", ".cmd"),
    }
)


def repository_files() -> list[Path]:
    """List the files that belong to the repository.

    Returns:
        Paths of all files outside of ignored folders.
    """
    return [
        path
        for path in ROOT.rglob(pattern="*")
        if path.is_file()
        and not any(
            part in IGNORED or part.endswith(".egg-info")
            for part in path.relative_to(ROOT).parts
        )
    ]


# MIT-licensed work of others, which has to keep its notice.
FOREIGN_NOTICES: dict[str, str] = {
    "upscale_fsr.glsl": "Advanced Micro Devices, Inc. All rights reserved."
}


class RepositoryTests(unittest.TestCase):
    """The repository only holds original project files."""

    def test_only_expected_file_types(self) -> None:
        """Archives, diffs, images and shader stages do not belong here."""
        for path in repository_files():
            if path.name in (".gitignore", ".gitattributes"):
                continue
            with self.subTest(path=path):
                self.assertIn(member=path.suffix, container=ALLOWED_SUFFIXES)

    def test_no_foreign_copyright_headers(self) -> None:
        """Only listed files carry a copyright notice of another author."""
        notice: re.Pattern[str] = re.compile(
            pattern=r"copyright\s+(?:\(c\)|©)\s*\d*\s*(.*)", flags=re.IGNORECASE
        )
        for path in repository_files():
            for holder in notice.findall(string=path.read_text(encoding="utf-8")):
                with self.subTest(path=path):
                    expected: str = FOREIGN_NOTICES.get(
                        path.name, "minecraft-cubesmith"
                    )
                    self.assertIn(member=expected, container=holder)

    def test_glsl_is_marked_as_original(self) -> None:
        """Every GLSL module states its license and origin."""
        modules: list[Path] = [p for p in repository_files() if p.suffix == ".glsl"]
        self.assertGreater(a=len(modules), b=0)
        for path in modules:
            with self.subTest(path=path):
                header: str = path.read_text(encoding="utf-8")[:200]
                self.assertIn(member="SPDX-License-Identifier: MIT", container=header)
                self.assertIn(member="not written by RRe36", container=header)

    def test_line_length(self) -> None:
        """Python code stays within 88 columns."""
        for path in repository_files():
            if path.suffix != ".py":
                continue
            lines: list[str] = path.read_text(encoding="utf-8").splitlines()
            for number, line in enumerate(lines, start=1):
                with self.subTest(path=path, line=number):
                    self.assertLessEqual(a=len(line), b=88)


if __name__ == "__main__":
    unittest.main()
