"""Compile and link every program of a shader pack with a real OpenGL driver.

Usage: python tools/check_glsl.py PATCHED.zip [--baseline ORIGINAL.zip]

This needs your own copy of the shader, so it is not part of the automated tests. It
does not replace a test in Minecraft, because Iris transforms the sources further.
"""

import argparse
import sys
from pathlib import Path

from gl_context import build_program, create_context
from OpenGL import GL
from shader_pack import Environment, ShaderPack

FANCY: dict[str, bool | str] = {
    "ssaoEnabled": True,
    "reflectionsEnabled": True,
    "customWaterNormals": True,
    "customWaterColor": True,
}
EVERYTHING: dict[str, bool | str] = {
    **FANCY,
    "resourcepackReflectionsEnabled": True,
    "reflectionCaptureEnabled": True,
    "DoFToggle": True,
    "motionblurToggle": True,
    "legacyFlareToggle": True,
    "UseLightleakPrevention": True,
    "cloudVolumeStoryMode": True,
    "VPDH_NETHER_CLEAR_FOG": True,
}
FAST: dict[str, bool | str] = {
    "VPDH_OPT_SHADOW_COLOR": True,
    "VPDH_OPT_SKY_CAPTURE": True,
    "VPDH_OPT_EXPOSURE": True,
    "VPDH_OPT_EXPOSURE_AREA": True,
    "VPDH_OPT_TAAU": True,
    "VPDH_OPT_CLOUD_READS": True,
    "VPDH_OPT_WATER_READS": True,
    "VPDH_OPT_UNUSED_WORK": True,
    "VPDH_OPT_SMALL_BLUR": True,
    "VPDH_FAST_DOF": True,
    "VPDH_FAST_BLOOM": True,
    "VPDH_LOD_FACES": True,
    "VPDH_LIGHT_CACHE": True,
    "VPDH_HALF_CLOUDS": True,
    "VPDH_CLOUD_INTERVAL": "4",
    "VPDH_CLOUD_MAP": True,
    "VPDH_HALF_REFLECTIONS": True,
    "VPDH_REFLECTION_REUSE": True,
    "VPDH_SKIP_CAVE_SHADOWS": True,
    "VPDH_CLOUD_LIGHT_STEPS": "3",
    "VPDH_REFLECTION_STEPS": "12",
}
NOTHING: dict[str, bool | str] = {
    "taaEnabled": False,
    "fogEnabled": False,
    "waterFogEnabled": False,
    "cloudVolumeEnabled": False,
    "godraysEnabled": False,
    "normalmapEnabled": False,
    "windEffectsEnabled": False,
    "VPDH_TEXTURES": False,
    "VPDH_REFLECTIONS": False,
}


def environments() -> list[Environment]:
    """List the combinations that are compiled.

    Returns:
        Environments with and without DH.
    """
    result: list[Environment] = []
    for dh in (True, False):
        label: str = "DH" if dh else "no DH"
        for name, options in (
            ("default", {}),
            ("fancy", FANCY),
            ("everything", EVERYTHING),
            ("minimal", NOTHING),
            ("default, fast", FAST),
            ("fancy, fast", {**FANCY, **FAST}),
            ("everything, fast", {**EVERYTHING, **FAST}),
            (
                "reflections without SSR",
                {**FANCY, "screenspaceReflectionsEnabled": False},
            ),
            (
                "simple resource pack reflections",
                {**EVERYTHING, "roughReflectionsEnabled": False},
            ),
            *(
                (
                    f"{label_}, upscaler {mode}, {scale} %",
                    {**extra, "VPDH_UPSCALER": mode, "VPDH_RENDER_SCALE": scale},
                )
                for label_, extra, mode, scale in (
                    ("default", {}, "1", "67"),
                    ("default", {}, "2", "50"),
                    ("everything, fast", {**EVERYTHING, **FAST}, "1", "85"),
                    ("fancy, fast", {**FANCY, **FAST}, "2", "75"),
                    ("everything", {**EVERYTHING, "showFocusPlane": True}, "2", "67"),
                    ("minimal", NOTHING, "2", "67"),
                    ("minimal", NOTHING, "1", "50"),
                    ("default", {}, "1", "100"),
                    ("everything", EVERYTHING, "2", "100"),
                    ("default", {}, "2", "59"),
                )
            ),
            *((f"preset {i}", {"colorPreset": str(i)}) for i in range(1, 6)),
        ):
            result.append(
                Environment(
                    name=f"{label}, {name}", distant_horizons=dh, options=options
                )
            )
    result.append(
        Environment(name="DH, Iris before 1.11.4", textures=False, options=FANCY)
    )
    return result


def check(pack: ShaderPack, label: str) -> dict[tuple[str, str], str]:
    """Compile all programs in all environments.

    Args:
        pack: Shader pack to check.
        label: Name for the report.

    Returns:
        Error logs keyed by environment and program.
    """
    failures: dict[tuple[str, str], str] = {}
    total: int = 0
    for environment in environments():
        for program in pack.programs():
            is_lod: bool = "/dh_" in program
            if is_lod and not environment.distant_horizons:
                continue  # Iris only compiles these while DH is active.
            handle, log = build_program(
                vertex=pack.source(name=f"{program}.vsh", environment=environment),
                fragment=pack.source(name=f"{program}.fsh", environment=environment),
            )
            total += 1
            if handle:
                GL.glDeleteProgram(handle)
            else:
                failures[(environment.name, program)] = log
    print(f"{label}: {total - len(failures)} of {total} programs compiled and linked")
    return failures


def main() -> int:
    """Run the check.

    Returns:
        1 if the patched pack fails where the baseline does not, else 0.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("--baseline", type=Path)
    options: argparse.Namespace = parser.parse_args()

    print(f"Driver: {create_context()}")
    known: dict[tuple[str, str], str] = {}
    if options.baseline:
        known = check(pack=ShaderPack(archive=options.baseline), label="Baseline")
    failures: dict[tuple[str, str], str] = check(
        pack=ShaderPack(archive=options.pack), label="Patched"
    )
    new: dict[tuple[str, str], str] = {
        key: log for key, log in failures.items() if key not in known
    }
    for (environment, program), log in new.items():
        print(f"\nFAILED {program} [{environment}]\n{log[:1500]}")
    if known:
        print(f"\nFailures that the original has too: {len(known)}")
        for (environment, program), log in list(known.items())[:3]:
            print(f"  {program} [{environment}]: {log.strip()[:200]}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
