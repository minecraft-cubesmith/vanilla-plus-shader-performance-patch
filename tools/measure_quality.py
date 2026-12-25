"""Measure how much the nearly invisible performance options change the image.

Usage: python tools/measure_quality.py PATCHED.zip [OUTPUT_DIRECTORY]

Clouds are averaged over 16 frames, because the anti-aliasing of the pack is meant to
smooth the noise, which is different in each frame. The times only show how much work an
option removes. They are NOT frame rates of a GPU.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from check_equivalence import random_shadows
from gl_context import create_context
from measure_passes import time_program
from OpenGL import GL
from render_scene import HEIGHT, WIDTH, Scene, save, texture

FRAMES: int = 16
EXPOSURE: float = 2.2
MINIMUM_PSNR: float = 40.0


def display(image: np.ndarray) -> np.ndarray:
    """Convert linear colours to display values.

    Args:
        image: Linear colours.

    Returns:
        Values between 0 and 1.
    """
    return (1 - np.exp(-np.maximum(image, 0) * EXPOSURE)) ** (1 / 2.2)


def render_clouds(
    archive: Path, half: bool, pitch: float
) -> tuple[np.ndarray, np.ndarray, float]:
    """Render the scene with one of the two cloud resolutions.

    Args:
        archive: Shader pack ZIP.
        half: Whether clouds use half resolution.
        pitch: Vertical view angle in degrees.

    Returns:
        Average image, first image, and the shortest time of the passes with clouds.
    """
    scene: Scene = Scene(
        archive=archive,
        dh=True,
        options={"VPDH_HALF_CLOUDS": half, "taaEnabled": True},
        pitch=pitch,
        yaw=0,
    )
    first: np.ndarray = np.array(scene.render())
    total: np.ndarray = first.copy()
    for frame in range(1, FRAMES):
        scene.uniforms["frameCounter"] = frame
        total += scene.render()
    names: dict[str, list[int]] = {"composite1": [0, 2]}
    if half:
        names["deferred1"] = [12, 13]
    duration: float = sum(
        time_program(scene=scene, program=name, targets=targets)
        for name, targets in names.items()
    )
    return total / FRAMES, first, duration


def compare_clouds(archive: Path, output: Path | None) -> bool:
    """Compare clouds at full and half resolution.

    Args:
        archive: Shader pack ZIP.
        output: Directory for images, or None.

    Returns:
        Whether the difference is small enough.
    """
    passed: bool = True
    for pitch in (2, -20):
        full, full_frame, full_time = render_clouds(
            archive=archive, half=False, pitch=pitch
        )
        half, half_frame, half_time = render_clouds(
            archive=archive, half=True, pitch=pitch
        )
        values: list[float] = []
        for first, second in ((full, half), (full_frame, half_frame)):
            error: np.ndarray = display(image=first) - display(image=second)
            values.append(float(-10 * np.log10(np.mean(error**2))))
        passed &= values[0] >= MINIMUM_PSNR
        print(
            f"Half-resolution clouds, pitch {pitch}: {full_time:.0f} -> "
            f"{half_time:.0f} ms, PSNR {values[0]:.1f} dB averaged, "
            f"{values[1]:.1f} dB single frame"
        )
        if output is not None:
            for name, image in (("full", full), ("half", half)):
                save(
                    image=image,
                    path=output / f"clouds_{name}_{pitch}.png",
                    exposure=EXPOSURE,
                )
    return passed


def compare_bloom(archive: Path) -> bool:
    """Compare the graded image with bloom combined in one and in two steps.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether an 8-bit screen could not show the difference.
    """
    images: list[np.ndarray] = []
    durations: list[float] = []
    for enabled in (False, True):
        scene: Scene = Scene(
            archive=archive,
            dh=True,
            options={"VPDH_FAST_BLOOM": enabled},
            pitch=-20,
            yaw=0,
        )
        source: np.ndarray = np.ones((HEIGHT, WIDTH, 4), np.float32)
        source[..., :3] = np.array(scene.render())[..., :3]
        targets: list[int] = [
            texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT, data=data, smooth=True)
            for data in (source, None, None, None, None, None)
        ]
        color, bloom, exposure, wide, result, history = targets
        for number in (0, 3, 4, 6, 11):
            scene.textures[f"colortex{number}"] = color
        scene.textures["colortex5"] = bloom
        scene.textures["colortex14"] = wide
        duration: float = 0.0
        for program, numbers, buffers in (
            ("composite12", [5, 6], [bloom, exposure]),
            (
                "composite14",
                [6, 14] if enabled else [6],
                [exposure, wide] if enabled else [exposure],
            ),
            ("composite15", [0, 4], [result, history]),
        ):
            times: list[float] = []
            for _ in range(7):
                scene.draw(
                    program=program,
                    targets=numbers,
                    depth=None,
                    mesh=scene.quad,
                    projection=np.eye(4),
                    targets_override=buffers,
                )
                times.append(scene.milliseconds)
            if program != "composite12":
                duration += float(np.median(times))
        images.append(scene.read(t=result)[..., :3].copy())
        durations.append(duration)
    worst: float = float(np.abs(images[0] - images[1]).max()) * 255
    print(
        f"Two-step bloom: {durations[0]:.0f} -> {durations[1]:.0f} ms, "
        f"largest difference {worst:.2f} of 255"
    )
    return worst < 0.5


def compare_sunlit(archive: Path) -> bool:
    """Check that skipping shadows in caves leaves sunlit terrain alone.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether both images are the same.
    """
    images: list[np.ndarray] = []
    for enabled in (False, True):
        scene: Scene = Scene(
            archive=archive,
            dh=False,
            options={"VPDH_SKIP_CAVE_SHADOWS": enabled},
            pitch=2,
            yaw=0,
        )
        random_shadows(scene=scene, seed=1)
        time_program(
            scene=scene, program="gbuffers_terrain", targets=[0, 1, 2], repeats=1
        )
        images.append(scene.read(t=scene.color[0]))
    worst: float = float(np.abs(images[0] - images[1]).max())
    print(f"Cave shadow skip, terrain with sky light: largest difference {worst:.7f}")
    return worst == 0


def main() -> int:
    """Run all comparisons.

    Returns:
        0 if everything passed, else 1.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    options: argparse.Namespace = parser.parse_args()
    if options.output is not None:
        options.output.mkdir(parents=True, exist_ok=True)
    create_context()
    clouds: bool = compare_clouds(archive=options.pack, output=options.output)
    bloom: bool = compare_bloom(archive=options.pack)
    sunlit: bool = compare_sunlit(archive=options.pack)
    return 0 if clouds and bloom and sunlit else 1


if __name__ == "__main__":
    sys.exit(main())
