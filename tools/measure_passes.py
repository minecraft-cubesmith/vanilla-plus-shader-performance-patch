"""Time single passes with and without each performance option.

Usage: python tools/measure_passes.py PATCHED.zip

The numbers come from whatever OpenGL driver is present. With a software renderer they
show how much work an option removes, NOT how many frames per second a GPU gains.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from check_equivalence import clear_depth, random_shadows
from gl_context import create_context
from OpenGL import GL
from render_scene import FAR, HEIGHT, WIDTH, Scene, terrain_mesh, texture

REPEATS: int = 7


def time_program(
    scene: Scene, program: str, targets: list[int], repeats: int = REPEATS
) -> float:
    """Measure the median duration of a pass.

    Args:
        scene: Prepared scene.
        program: Program name without a suffix.
        targets: Render target numbers, in output order.
        repeats: Number of measurements.

    Returns:
        Milliseconds.
    """
    terrain: bool = program.startswith("gbuffers")
    mesh: dict[str, np.ndarray] = (
        terrain_mesh(outer=FAR, cell=8) if terrain else scene.quad
    )
    durations: list[float] = []
    for _ in range(repeats):
        clear_depth(scene=scene)
        scene.draw(
            program=program,
            targets=targets,
            depth=scene.depth if terrain else None,
            mesh=mesh,
            projection=scene.projection if terrain else np.eye(4),
            targets_override=(
                None
                if terrain or program == "prepare"
                else [
                    texture(
                        fmt=GL.GL_R16F if t == 6 else GL.GL_RGBA16F, w=WIDTH, h=HEIGHT
                    )
                    for t in targets
                ]
            ),
        )
        durations.append(scene.milliseconds)
    return float(np.median(durations))


def time_frame(archive: Path, extra: dict[str, bool | str], idle: bool) -> float:
    """Add up all main passes of a frame with default settings.

    Args:
        archive: Shader pack ZIP.
        extra: Performance options to change.
        idle: Whether passes that only copy the image run.

    Returns:
        Milliseconds. LODs, water and shadow map rendering are included as far as the
        test scene has them; entities and the hand are not.
    """
    scene: Scene = Scene(archive=archive, dh=True, options=extra, pitch=2, yaw=0)
    totals: list[float] = []
    for _ in range(3):
        scene.total = 0.0
        scene.render()
        if idle:
            time_program(scene=scene, program="deferred", targets=[0], repeats=1)
        for program, targets in (
            ("composite2", [0]),
            ("composite9", [0, 4]),
            ("composite12", [5, 6]),
            ("composite13", [6]),
            ("composite14", [6, 14] if extra.get("VPDH_FAST_BLOOM") else [6]),
            ("composite15", [0, 4]),
            ("final", [0]),
        ):
            scene.textures.setdefault("colortex6", scene.textures["colortex0"])
            for number in (4, 14):
                scene.textures.setdefault(
                    f"colortex{number}", scene.textures["colortex0"]
                )
            time_program(scene=scene, program=program, targets=targets, repeats=1)
        totals.append(scene.total)
    return min(totals)


def main() -> int:
    """Print a table of all measurements.

    Returns:
        Always 0.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    options: argparse.Namespace = parser.parse_args()
    print(create_context())
    print(f"{GL.glGetString(GL.GL_RENDERER).decode()}, {WIDTH}x{HEIGHT}")

    fancy: dict[str, bool | str] = {
        "reflectionsEnabled": True,
        "customWaterNormals": True,
        "customWaterColor": True,
    }
    exposure: dict[str, bool | str] = {"VPDH_OPT_EXPOSURE": True}
    for label, program, targets, base, change in (
        (
            "Shadow colour",
            "gbuffers_terrain",
            [0, 1, 2],
            {},
            {"VPDH_OPT_SHADOW_COLOR": True},
        ),
        ("Unused sky", "prepare", [3], {}, {"VPDH_OPT_SKY_CAPTURE": True}),
        ("Exposure, pass 1", "composite12", [5, 6], {}, exposure),
        ("Exposure, pass 2", "composite13", [6], {}, exposure),
        ("Exposure, pass 3", "composite14", [6], {}, exposure),
        ("Idle SSAO pass", "deferred", [0], {}, None),
        ("Idle godray pass", "composite2", [0], {"godraysEnabled": False}, None),
        (
            "Cloud light 5 to 3",
            "composite1",
            [0, 2],
            {},
            {"VPDH_CLOUD_LIGHT_STEPS": "3"},
        ),
        (
            "LOD reflections 24 to 12",
            "composite1",
            [0, 2],
            {**fancy, "cloudVolumeEnabled": False},
            {"VPDH_REFLECTION_STEPS": "12"},
        ),
    ):
        results: list[float] = []
        for extra in ({}, change or {}):
            scene: Scene = Scene(
                archive=options.pack,
                dh=True,
                options={**base, **extra},
                pitch=-20 if "Cloud" in label else 7,
                yaw=0,
            )
            if program == "gbuffers_terrain":
                random_shadows(scene=scene, seed=1, tint=0.02)
            if program == "composite1":
                scene.render()
            scene.textures.setdefault("colortex6", scene.textures["colortex0"])
            results.append(time_program(scene=scene, program=program, targets=targets))
        after: float = results[1] if change else 0.0
        print(f"{label:26} {results[0]:8.2f} ms -> {after:8.2f} ms")

    same_image: dict[str, bool | str] = {
        "VPDH_OPT_SHADOW_COLOR": True,
        "VPDH_OPT_SKY_CAPTURE": True,
        "VPDH_OPT_EXPOSURE": True,
        "VPDH_OPT_CLOUD_READS": True,
        "VPDH_OPT_WATER_READS": True,
        "VPDH_OPT_UNUSED_WORK": True,
        "VPDH_OPT_SMALL_BLUR": True,
        "VPDH_FAST_DOF": True,
    }
    before: float = time_frame(archive=options.pack, extra={}, idle=True)
    lossless: float = time_frame(archive=options.pack, extra=same_image, idle=False)
    fastest: float = time_frame(
        archive=options.pack,
        extra={**same_image, "VPDH_CLOUD_LIGHT_STEPS": "3"},
        idle=False,
    )
    nearly: float = time_frame(
        archive=options.pack,
        extra={**same_image, "VPDH_FAST_BLOOM": True},
        idle=False,
    )
    print(f"\nWhole frame, default settings:            {before:8.1f} ms")
    print(f"  with the options that keep the image:   {lossless:8.1f} ms")
    print(f"  and two-step bloom:                     {nearly:8.1f} ms")
    print(f"  or instead cloud light quality 3:       {fastest:8.1f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
