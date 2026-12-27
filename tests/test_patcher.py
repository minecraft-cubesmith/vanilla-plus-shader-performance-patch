"""Tests for the complete workflow, run on a synthetic shader pack."""

import contextlib
import io
import os
import re
import tempfile
import unittest
import zipfile
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from tests import synthetic_pack
from vanilla_plus_dh import cli, patcher
from vanilla_plus_dh.edits import Insertion, strip_insertions
from vanilla_plus_dh.errors import (
    AlreadyPatchedError,
    ArchiveError,
    EditError,
    OutputError,
    UnsupportedVersionError,
)
from vanilla_plus_dh.optimizations import upscaling_v3_3
from vanilla_plus_dh.patcher import PatchRequest, PatchResult
from vanilla_plus_dh.patches import VERSION_PATCHES, VersionPatch
from vanilla_plus_dh.validation import MANIFEST_NAME, file_sha256

REAL_ARCHIVE_VARIABLE: str = "VPDH_ORIGINAL_ZIP"


def read_zip(path: Path) -> dict[str, str]:
    """Read all text of an archive.

    Args:
        path: Archive to read.

    Returns:
        Decoded entries by name.
    """
    with zipfile.ZipFile(file=path) as stream:
        return {
            name: stream.read(name=name).decode(errors="replace")
            for name in stream.namelist()
        }


class WorkflowTests(unittest.TestCase):
    """The patcher does what was asked, or fails without side effects."""

    def setUp(self) -> None:
        """Write the synthetic pack."""
        temporary: tempfile.TemporaryDirectory[str] = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder: Path = Path(temporary.name)
        self.files: dict[str, str] = synthetic_pack.synthetic_files()
        self.source: Path = self.folder / "pack.zip"
        self.output: Path = self.folder / "pack DH.zip"
        self.source.write_bytes(synthetic_pack.build_archive(files=self.files))
        self.versions: tuple[VersionPatch, ...] = (
            synthetic_pack.synthetic_version(
                content_hash=synthetic_pack.content_hash_of(files=self.files)
            ),
        )

    def patch(self, output: Path | None = None, **options: object) -> PatchResult:
        """Run the patcher on the synthetic pack.

        Args:
            output: Archive to create, or None for the default.
            **options: Further fields of the request.

        Returns:
            The result.
        """
        fields: dict[str, object] = {
            "source": self.source,
            "output": output or self.output,
            **options,
        }
        return patcher.run(
            request=PatchRequest(**fields),  # type: ignore[arg-type]
            version_patches=self.versions,
        )

    def test_changes_are_purely_additive(self) -> None:
        """Without the marked blocks and new files, the original remains."""
        self.patch(optimize=True)
        patched: dict[str, str] = read_zip(path=self.output)
        for name, text in self.files.items():
            with self.subTest(name=name):
                self.assertEqual(
                    first=strip_insertions(text=patched[name]), second=text
                )
        self.assertIn(member="shaders/world0/dh_terrain.fsh", container=patched)
        self.assertIn(member="shaders/world-1/dh_water.vsh", container=patched)

    def test_input_is_untouched(self) -> None:
        """The original archive keeps its content."""
        before: str = file_sha256(path=self.source)
        self.patch()
        self.assertEqual(first=file_sha256(path=self.source), second=before)

    def test_is_reproducible(self) -> None:
        """Two runs give the same bytes."""
        first: PatchResult = self.patch(output=self.folder / "1.zip")
        second: PatchResult = self.patch(output=self.folder / "2.zip")
        self.assertIsNotNone(obj=first.output_sha256)
        self.assertEqual(first=first.output_sha256, second=second.output_sha256)

    def test_dry_run_writes_nothing(self) -> None:
        """A dry run reports the edits but creates no file."""
        result: PatchResult = self.patch(dry_run=True)
        self.assertGreater(a=len(result.compatibility_edits), b=0)
        self.assertIsNone(obj=result.output_sha256)
        self.assertEqual(first=list(self.folder.iterdir()), second=[self.source])

    def test_optimizations_start_as_requested(self) -> None:
        """All archives have the options; only their defaults differ."""
        self.patch(output=self.folder / "plain.zip")
        self.patch(output=self.folder / "full.zip", optimize=True)
        some: PatchResult = self.patch(
            output=self.folder / "some.zip",
            optimize=True,
            skipped_optimizations=frozenset({"skip-copy-passes"}),
        )
        self.assertEqual(first=len(some.optimizations), second=10)
        module: str = "shaders/lib/vpdh/optimizations.glsl"
        archives: dict[str, dict[str, str]] = {
            name: read_zip(path=self.folder / f"{name}.zip")
            for name in ("plain", "full", "some")
        }
        for item in self.versions[0].optimizations:
            define: str = f"\n#define {item.option}\n"
            with self.subTest(option=item.option):
                self.assertNotIn(member=define, container=archives["plain"][module])
                self.assertIn(member=define, container=archives["full"][module])
                self.assertEqual(
                    first=define in archives["some"][module],
                    second=item.identifier != "skip-copy-passes",
                )
        for archive in archives.values():
            del archive[module], archive[MANIFEST_NAME]
        self.assertEqual(first=archives["plain"], second=archives["full"])

    def test_every_option_is_on_a_screen_and_translated(self) -> None:
        """Players can find, read and change each option."""
        self.patch()
        patched: dict[str, str] = read_zip(path=self.output)
        options: set[str] = set(
            re.findall(
                pattern=r"^(?://)?#define (VPDH_\w+)",
                string=patched["shaders/lib/vpdh/settings.glsl"]
                + patched["shaders/lib/vpdh/optimizations.glsl"],
                flags=re.MULTILINE,
            )
        ) - {"VPDH_SETTINGS", "VPDH_OPTIMIZATIONS"}
        self.assertEqual(first=len(options), second=31)
        for option in options:
            with self.subTest(option=option):
                self.assertRegex(
                    text=patched["shaders/shaders.properties"],
                    expected_regex=rf"(?m)^screen\.VPDH\w*=.*\b{option}\b",
                )
                for language in ("en_US", "es_ES"):
                    text: str = patched[f"shaders/lang/{language}.lang"]
                    self.assertIn(member=f"\noption.{option}=", container=text)
                    self.assertIn(member=f"\noption.{option}.comment=", container=text)

    def test_upscaling_starts_switched_off(self) -> None:
        """The choice between the upscalers is on the screen, and off by default."""
        self.patch(optimize=True)
        patched: dict[str, str] = read_zip(path=self.output)
        module: str = patched["shaders/lib/vpdh/upscaling.glsl"]
        for option, default, values in (
            ("VPDH_UPSCALER", "0", "0 1 2"),
            ("VPDH_RENDER_SCALE", "67", " ".join(map(str, range(50, 101)))),
        ):
            with self.subTest(option=option):
                self.assertRegex(
                    text=module,
                    expected_regex=rf"#define {option} {default}\s+//\[{values}\]",
                )
                self.assertRegex(
                    text=patched["shaders/shaders.properties"],
                    expected_regex=rf"(?m)^screen\.VPDH_PERFORMANCE=.*\b{option}\b",
                )
                for language in ("en_US", "es_ES"):
                    self.assertIn(
                        member=f"\noption.{option}.comment=",
                        container=patched[f"shaders/lang/{language}.lang"],
                    )

    def test_settings_pages(self) -> None:
        """Both pages are on the main screen, and the old sliders stay sliders."""
        self.patch()
        lines: list[str] = (
            read_zip(path=self.output)["shaders/shaders.properties"]
            .replace("\r\n", "\n")
            .splitlines()
        )
        self.assertIn(
            member="screen=<profile> [ATMOS] [VPDH] [VPDH_PERFORMANCE]", container=lines
        )
        self.assertIn(
            member="sliders=fogStart fogFalloff VPDH_RENDER_SCALE", container=lines
        )
        page: str = next(line for line in lines if line.startswith("screen.VPDH="))
        self.assertNotIn(member="VPDH_PERFORMANCE", container=page)

    def test_upscaling_edits_vanish_while_off(self) -> None:
        """Every block in an original program depends on the upscaling option."""
        for edit in upscaling_v3_3.build_edits():
            if not isinstance(edit, Insertion) or not edit.path.endswith("sh"):
                continue
            # This one only closes the condition of another edit.
            if edit.identifier != "up-upscaler-end":
                with self.subTest(path=edit.path, edit=edit.identifier):
                    self.assertIn(member="VPDH_UPSCALER", container=edit.payload)

    def test_cloud_pass_replaces_the_outputs_it_includes(self) -> None:
        """Iris uses the last output comment, so it has to follow the include."""
        self.patch()
        text: str = read_zip(path=self.output)["shaders/world0/deferred1.fsh"]
        self.assertLess(
            a=text.index("#define VPDH_CLOUD_PASS"), b=text.index("#include")
        )
        self.assertLess(
            a=text.index("#include"), b=text.index("/* RENDERTARGETS: 12,13 */")
        )

    def test_glsl_edits_vanish_without_dh(self) -> None:
        """Every block in an original program is guarded by a DH-only macro."""
        for edit in self.patch(dry_run=True).compatibility_edits:
            if isinstance(edit, Insertion) and edit.path.endswith("sh"):
                with self.subTest(path=edit.path, edit=edit.identifier):
                    first: str = edit.payload.splitlines()[0]
                    self.assertIn(
                        member=first,
                        container=("#ifdef DISTANT_HORIZONS", "#ifdef VPDH_LOD"),
                    )
                    self.assertTrue(expr=edit.payload.endswith("#endif"))
                    self.assertNotIn(member="#else", container=edit.payload)

    def test_includes_exist(self) -> None:
        """Every file that the patch includes is in the archive."""
        self.patch()
        patched: dict[str, str] = read_zip(path=self.output)
        for name, text in patched.items():
            for target in re.findall(pattern=r'#include "(/[^"]+)"', string=text):
                with self.subTest(name=name, target=target):
                    self.assertIn(member=f"shaders{target}", container=patched)

    def test_rejects_patched_archives(self) -> None:
        """A patched archive is recognised as such."""
        self.patch()
        self.assertIn(member=MANIFEST_NAME, container=read_zip(path=self.output))
        self.source = self.output
        with self.assertRaises(AlreadyPatchedError):
            self.patch(output=self.folder / "twice.zip")

    def test_rejects_unknown_content(self) -> None:
        """Any change below shaders/ makes the version unknown."""
        self.files["shaders/lib/head.glsl"] += "// edited"
        self.source.write_bytes(synthetic_pack.build_archive(files=self.files))
        with self.assertRaisesRegex(UnsupportedVersionError, "Unknown or modified"):
            self.patch()
        self.assertFalse(expr=self.output.exists())

    def test_accepts_repacked_archives(self) -> None:
        """Compression, order and files outside of shaders/ do not matter."""
        self.files["readme.txt"] = "extra"
        self.source.write_bytes(
            synthetic_pack.build_archive(files=dict(reversed(self.files.items())))
        )
        self.assertFalse(expr=self.patch().official_archive)

    def test_rejects_nested_packs(self) -> None:
        """An extra top-level folder gives a helpful error."""
        nested: dict[str, str] = {f"pack/{k}": v for k, v in self.files.items()}
        self.source.write_bytes(synthetic_pack.build_archive(files=nested))
        with self.assertRaisesRegex(UnsupportedVersionError, "extra folder"):
            self.patch()

    def test_aborts_when_an_anchor_is_missing(self) -> None:
        """A pack that matches the hash but not the edits fails cleanly."""
        name: str = "shaders/world0/composite1.fsh"
        self.files[name] = self.files[name].replace("vec3 getFog(", "vec3 fog(")
        self.source.write_bytes(synthetic_pack.build_archive(files=self.files))
        self.versions = (
            synthetic_pack.synthetic_version(
                content_hash=synthetic_pack.content_hash_of(files=self.files)
            ),
        )
        with self.assertRaisesRegex(EditError, "fog-distance-begin"):
            self.patch()
        self.assertFalse(expr=self.output.exists())

    def test_detects_unplanned_changes(self) -> None:
        """Verification catches damage that no edit explains."""
        apply_edits: Callable[..., None] = patcher.apply_edits

        def damage_text(root: Path, edits: tuple[object, ...]) -> None:
            """Change original text."""
            apply_edits(root=root, edits=edits)
            path: Path = root / "shaders/world0/composite1.fsh"
            path.write_bytes(path.read_bytes().replace(b"0.5", b"0.6", 1))

        def damage_other(root: Path, edits: tuple[object, ...]) -> None:
            """Change a file without edits."""
            apply_edits(root=root, edits=edits)
            (root / "shaders/lib/util/colorspace.glsl").write_text(data="")

        def add_file(root: Path, edits: tuple[object, ...]) -> None:
            """Create an unplanned file."""
            apply_edits(root=root, edits=edits)
            (root / "shaders/extra.glsl").write_text(data="")

        def skip_edits(root: Path, edits: tuple[object, ...]) -> None:
            """Leave the last edit out."""
            apply_edits(root=root, edits=edits[:-1])

        for damage in (damage_text, damage_other, add_file, skip_edits):
            with (
                self.subTest(damage=damage.__name__),
                mock.patch.object(target=patcher, attribute="apply_edits", new=damage),
                self.assertRaises(EditError),
            ):
                self.patch()
            self.assertFalse(expr=self.output.exists())

    def test_protects_existing_files(self) -> None:
        """Only --overwrite replaces an output, and never the input."""
        self.output.write_text(data="precious")
        with self.assertRaises(OutputError):
            self.patch()
        self.assertEqual(first=self.output.read_text(), second="precious")
        self.patch(overwrite=True)
        self.assertTrue(expr=zipfile.is_zipfile(filename=self.output))
        with self.assertRaises(OutputError):
            self.patch(output=self.source, overwrite=True)

    def test_reports_a_missing_input(self) -> None:
        """A wrong path is an expected error."""
        self.source = self.folder / "missing.zip"
        with self.assertRaises(ArchiveError):
            self.patch()

    def test_diff_lists_changed_files_only(self) -> None:
        """The local diff covers edits and leaves other files out."""
        diff: str = self.patch(dry_run=True, with_diff=True).diff
        self.assertIn(
            member="+++ patched/shaders/world0/composite1.fsh", container=diff
        )
        self.assertNotIn(
            member="patched/shaders/lib/util/colorspace.glsl", container=diff
        )
        self.assertFalse(
            expr=any(
                line.startswith("-") and not line.startswith("--- ")
                for line in diff.splitlines()
            )
        )

    def test_command_line(self) -> None:
        """The interface returns exit codes and prints a summary."""
        arguments: list[str] = ["--input", str(self.source), "--optimize"]
        stdout: io.StringIO = io.StringIO()
        original_run: Callable[..., PatchResult] = patcher.run
        with (
            mock.patch.object(
                target=cli,
                attribute="run",
                new=lambda request: original_run(
                    request=request, version_patches=self.versions
                ),
            ),
            contextlib.redirect_stdout(new_target=stdout),
        ):
            self.assertEqual(first=cli.main(arguments=arguments), second=0)
            with self.assertLogs(level="ERROR"):
                self.assertEqual(first=cli.main(arguments=arguments), second=1)
        self.assertTrue(expr=self.output.is_file())
        self.assertIn(member="limit-exposure-passes", container=stdout.getvalue())
        self.assertIn(member="Do not share", container=stdout.getvalue())

    def test_skip_does_not_work_with_neutral(self) -> None:
        """A flag without effect is a usage error."""
        with (
            contextlib.redirect_stderr(new_target=io.StringIO()),
            self.assertRaises(SystemExit) as caught,
        ):
            cli.main(
                arguments=[
                    *("--input", "a", "--neutral"),
                    *("--skip-optimization", "skip-copy-passes"),
                ]
            )
        self.assertEqual(first=caught.exception.code, second=2)

    def test_recommended_settings(self) -> None:
        """Options of the patch change in the archive, those of the pack do not."""
        self.patch(output=self.folder / "plain.zip", optimize=True)
        result: PatchResult = self.patch(optimize=True, recommended=True)
        plain: dict[str, str] = read_zip(path=self.folder / "plain.zip")
        patched: dict[str, str] = read_zip(path=self.output)
        self.assertEqual(
            first={name for name in patched if patched[name] != plain[name]},
            second={
                "shaders/lib/vpdh/optimizations.glsl",
                "shaders/lib/vpdh/upscaling.glsl",
            },
        )
        for line in ("#define VPDH_UPSCALER 2 ", "#define VPDH_RENDER_SCALE 70 "):
            self.assertIn(
                member=f"\n{line}", container=patched["shaders/lib/vpdh/upscaling.glsl"]
            )
        self.assertIn(
            member="\n#define VPDH_CLOUD_MAP\n",
            container=patched["shaders/lib/vpdh/optimizations.glsl"],
        )
        self.assertEqual(
            first=result.settings_path, second=self.folder / "pack DH.zip.txt"
        )
        self.assertIn(
            member="\nssaoEnabled=true\n",
            container=(self.folder / "pack DH.zip.txt").read_text(encoding="utf-8"),
        )

    def test_keeps_the_settings_of_the_player(self) -> None:
        """An existing settings file is never replaced."""
        settings: Path = self.folder / "pack DH.zip.txt"
        settings.write_text(data="fogStart=0.5\n", encoding="utf-8")
        result: PatchResult = self.patch(recommended=True)
        self.assertIsNone(obj=result.settings_path)
        self.assertEqual(
            first=settings.read_text(encoding="utf-8"), second="fogStart=0.5\n"
        )

    def test_unknown_version_only_on_request(self) -> None:
        """A new version of the shader is refused unless the user wants to try it."""
        self.files["shaders/new.glsl"] = "// new\n"
        self.source.write_bytes(synthetic_pack.build_archive(files=self.files))
        with self.assertRaises(UnsupportedVersionError):
            self.patch()
        self.assertEqual(first=self.patch(try_unknown=True).version, second="unknown")


@unittest.skipUnless(
    condition=os.environ.get(REAL_ARCHIVE_VARIABLE),
    reason=f"set {REAL_ARCHIVE_VARIABLE} to your own copy of Vanilla Plus 3.3",
)
class RealShaderTests(unittest.TestCase):
    """Checks against the real shader, which is never part of the repository."""

    def test_patches_the_official_release(self) -> None:
        """All edits apply to the official archive."""
        with tempfile.TemporaryDirectory() as folder:
            result: PatchResult = patcher.run(
                request=PatchRequest(
                    source=Path(os.environ[REAL_ARCHIVE_VARIABLE]),
                    output=Path(folder) / "out.zip",
                    optimize=True,
                )
            )
        self.assertEqual(first=result.version, second="3.3")
        self.assertEqual(
            first=len(result.optimizations),
            second=len(VERSION_PATCHES[0].optimizations),
        )


if __name__ == "__main__":
    unittest.main()
