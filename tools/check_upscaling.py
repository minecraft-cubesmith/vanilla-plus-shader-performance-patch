"""Check that the faster temporal upscaling returns the same image.

Usage: python tools/check_upscaling.py PATCHED.zip [SCALE ...]

Both versions run through the same frames of a test scene, each with its own history, so
a difference would add up. Colours are compared after the pass, before anything rounds
them to 8 bits.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from gl_context import create_context
from measure_upscaling import Sequence, path_of

FRAMES: int = 12
OPTION: str = "VPDH_OPT_TAAU"


def run(archive: Path, scale: str, moving: bool, fast: bool) -> list[np.ndarray]:
    """Render a sequence.

    Args:
        archive: Shader pack ZIP.
        scale: Render scale in percent.
        moving: Whether the camera moves.
        fast: Whether the option is on.

    Returns:
        Colours of each frame.
    """
    sequence: Sequence = Sequence(
        archive=archive, mode="2", scale=scale, options={OPTION: fast}
    )
    images: list[np.ndarray] = []
    for frame in range(FRAMES):
        yaw, position = path_of(frame=frame, moving=moving)
        sequence.move(yaw=yaw, position=position)
        if frame == 0:
            sequence.move(yaw=yaw, position=position)
        images.append(sequence.frame(number=frame).astype(np.float64))
    return images


def main() -> int:
    """Compare both versions.

    Returns:
        0 if they agree, else 1.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("scales", nargs="*", default=["67", "70"])
    options: argparse.Namespace = parser.parse_args()
    print(create_context())

    good: bool = True
    for scale in options.scales:
        for moving in (False, True):
            before: list[np.ndarray] = run(options.pack, scale, moving, fast=False)
            after: list[np.ndarray] = run(options.pack, scale, moving, fast=True)
            errors: list[np.ndarray] = [
                np.abs(a - b)[..., :3] / np.maximum(np.abs(b)[..., :3], 1e-2)
                for a, b in zip(after, before, strict=True)
            ]
            # Without this, an empty image would pass.
            changes: float = float(np.abs(before[-1] - before[0]).mean())
            spread: float = float(before[-1][..., :3].std())
            typical: float = float(np.mean(errors[-1]))
            worst: float = float(np.max(errors))
            high: float = float(np.mean(errors[-1] > 1 / 255))
            same: bool = typical < 1e-4 and high < 1e-4 and spread > 1e-3
            good &= same
            print(
                f"{scale} % {'moving' if moving else 'still':6} mean difference "
                f"{typical:.1e}, largest {worst:.1e}, above 1/255: {high:.1e}, "
                f"contrast {spread:.3f}, change over time {changes:.1e} "
                f"{'OK' if same else 'DIFFERENT'}",
                flush=True,
            )
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
