"""Compare both upscalers with the full resolution, still and in motion.

Usage: python tools/measure_upscaling.py PATCHED.zip [OUTPUT_DIRECTORY]

The reference is the average of many full-resolution frames with different sample
positions, so it has no jagged edges. "Native" is the normal image with the pack's own
anti-aliasing. The times come from a software renderer. They only show how much work is
left and are NOT frame rates of a GPU.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from gl_context import create_context
from measure_quality import display
from OpenGL import GL
from PIL import Image
from render_scene import CAMERA, HEIGHT, WIDTH, Scene, rotation, texture

FRAMES: int = 40
REFERENCE_FRAMES: int = 32
MOVING_FRAMES: int = 24
EXPOSURE: float = 2.2
MODES: tuple[tuple[str, str], ...] = (
    ("0", "67"),
    ("1", "50"),
    ("1", "67"),
    ("1", "75"),
    ("1", "85"),
    ("2", "50"),
    ("2", "67"),
    ("2", "75"),
    ("2", "85"),
)


def detailed_texture() -> int:
    """Create a block texture with fine detail and mipmaps.

    Returns:
        Name of the new texture.
    """
    rng: np.random.Generator = np.random.default_rng(1)
    pixels: np.ndarray = np.ones((256, 256, 4), np.float32)
    pixels[..., :3] = rng.uniform(0.55, 1.0, (256, 256, 1))
    pixels[::16, :, :3] *= 0.5
    pixels[:, ::16, :3] *= 0.5
    name: int = texture(fmt=GL.GL_RGBA8, w=256, h=256, data=pixels, repeat=True)
    GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
    GL.glTexParameteri(
        GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR
    )
    return name


def r2_offset(frame: int, reach: float) -> np.ndarray:
    """Return a sample position in full-resolution screen units.

    Args:
        frame: Number of the frame.
        reach: Largest offset, relative to half a pixel.

    Returns:
        Offset for ``taaOffset``.
    """
    steps: np.ndarray = (0.5 + frame * np.array([0.754877666, 0.569840291])) % 1.0
    return (steps - 0.5) * 2.0 * reach / np.array([WIDTH, HEIGHT])


class Sequence:
    """Several frames of one scene with all passes up to the final image."""

    def __init__(
        self, archive: Path, mode: str, scale: str, options: dict | None = None
    ) -> None:
        """Prepare the scene and an empty history.

        Args:
            archive: Shader pack ZIP.
            mode: Value of the upscaler option.
            scale: Render scale in percent.
            options: More shader options.
        """
        self.mode: str = mode
        self.scene: Scene = Scene(
            archive=archive,
            dh=True,
            options={
                "taaEnabled": True,
                "reflectionsEnabled": True,
                "customWaterNormals": True,
                "VPDH_UPSCALER": mode,
                "VPDH_RENDER_SCALE": scale,
                **(options or {}),
            },
            pitch=9,
            yaw=0,
        )
        self.scene.textures["gcolor"] = detailed_texture()
        self.history: int = texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT, smooth=True)
        start: np.ndarray = np.array([0.0, 0.0, 0.0, EXPOSURE], np.float32)
        GL.glClearTexImage(self.history, 0, GL.GL_RGBA, GL.GL_FLOAT, start)

    def move(self, yaw: float, position: np.ndarray) -> None:
        """Set the camera and remember where it was.

        Args:
            yaw: Turn in degrees.
            position: Offset from the starting point in blocks.
        """
        uniforms: dict = self.scene.uniforms
        uniforms["gbufferPreviousModelView"] = uniforms["gbufferModelView"]
        uniforms["previousCameraPosition"] = uniforms["cameraPosition"]
        view: np.ndarray = rotation(pitch=9, yaw=yaw)
        # Meshes are relative to the starting point, so the offset goes into the matrix
        # that draws them, but not into the one that the shader calculates with.
        shift: np.ndarray = np.eye(4)
        shift[:3, 3] = -position
        self.scene.view = view @ shift
        uniforms["gbufferModelView"] = view
        uniforms["gbufferModelViewInverse"] = np.linalg.inv(view)
        uniforms["cameraPosition"] = CAMERA + position
        light: np.ndarray = uniforms["lightDir"]
        uniforms["lightDirView"] = view[:3, :3] @ light
        uniforms["cloudLightDirView"] = view[:3, :3] @ light

    def frame(self, number: int) -> np.ndarray:
        """Render one frame.

        Args:
            number: Number of the frame.

        Returns:
            Linear colours of the finished frame.
        """
        self.scene.set_frame(frame=number)
        if self.mode == "0":
            # The pack's own offsets reach about half as far as a pixel.
            self.scene.uniforms["taaOffset"] = r2_offset(frame=number % 8, reach=0.5)
        self.scene.total = 0.0
        self.scene.render()
        image: int = self.scene.result
        for program in (
            ("composite8", "composite9") if self.mode == "1" else ("composite9",)
        ):
            spatial: bool = self.mode == "1" and program == "composite9"
            self.scene.textures["colortex0"] = image
            self.scene.textures["colortex4"] = self.history
            GL.glBindTexture(GL.GL_TEXTURE_2D, image)
            for key in (GL.GL_TEXTURE_MIN_FILTER, GL.GL_TEXTURE_MAG_FILTER):
                GL.glTexParameteri(GL.GL_TEXTURE_2D, key, GL.GL_LINEAR)
            targets: list[int] = [
                texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT, smooth=True)
                for _ in range(1 if spatial else 2)
            ]
            self.scene.draw(
                program=program,
                targets=[0] if spatial else [0, 4],
                depth=None,
                mesh=self.scene.quad,
                projection=np.eye(4),
                targets_override=targets,
            )
            GL.glDeleteTextures([image])
            image = targets[0]
            if not spatial:
                GL.glDeleteTextures([self.history])
                self.history = targets[1]
        self.scene.textures["colortex0"] = self.scene.color[0]
        result: np.ndarray = np.array(self.scene.read(t=image))
        GL.glDeleteTextures([image])
        return result


def path_of(frame: int, moving: bool) -> tuple[float, np.ndarray]:
    """Return the camera of a frame.

    Args:
        frame: Number of the frame.
        moving: Whether the camera moves at all.

    Returns:
        Turn in degrees and offset in blocks.
    """
    if not moving:
        return 0.0, np.zeros(3)
    # About 24 degrees and 6 blocks per second at 60 frames per second.
    return 0.4 * frame, np.array([0.0, 0.0, -0.1]) * frame


def reference(archive: Path, frame: int, moving: bool) -> np.ndarray:
    """Average many full-resolution images of one camera position.

    Args:
        archive: Shader pack ZIP.
        frame: Frame of the camera path.
        moving: Whether the camera moves.

    Returns:
        Display values.
    """
    sequence: Sequence = Sequence(archive=archive, mode="0", scale="67")
    yaw, position = path_of(frame=frame, moving=moving)
    sequence.move(yaw=yaw, position=position)
    total: np.ndarray = np.zeros((HEIGHT, WIDTH, 3))
    for i in range(REFERENCE_FRAMES):
        sequence.scene.set_frame(frame=i)
        sequence.scene.uniforms["taaOffset"] = r2_offset(frame=i, reach=1.0)
        total += display(image=sequence.scene.render())
        GL.glDeleteTextures([sequence.scene.result])
    return total / REFERENCE_FRAMES


def psnr(image: np.ndarray, wanted: np.ndarray) -> float:
    """Compare two images.

    Args:
        image: Display values.
        wanted: Display values.

    Returns:
        Peak signal-to-noise ratio in decibels.
    """
    return float(-10 * np.log10(np.mean((image - wanted) ** 2)))


def main() -> int:
    """Measure all modes.

    Returns:
        0 if every mode came close enough to the reference, else 1.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    options: argparse.Namespace = parser.parse_args()
    print(create_context())
    if options.output:
        options.output.mkdir(parents=True, exist_ok=True)

    worst: float = 100.0
    for moving in (False, True):
        label: str = "moving" if moving else "still"
        frames: int = MOVING_FRAMES if moving else FRAMES
        wanted: np.ndarray = reference(
            archive=options.pack, frame=frames - 1, moving=moving
        )
        images: dict[str, np.ndarray] = {"reference": wanted}
        for mode, scale in MODES:
            sequence: Sequence = Sequence(archive=options.pack, mode=mode, scale=scale)
            times: list[float] = []
            for frame in range(frames):
                yaw, position = path_of(frame=frame, moving=moving)
                sequence.move(yaw=yaw, position=position)
                if frame == 0:
                    sequence.move(yaw=yaw, position=position)
                result: np.ndarray = sequence.frame(number=frame)
                times.append(sequence.scene.total)
            shown: np.ndarray = display(image=result)
            name: str = {"0": "native", "1": f"fsr-{scale}", "2": f"taau-{scale}"}[mode]
            quality: float = psnr(image=shown, wanted=wanted)
            worst = min(worst, quality)
            images[name] = shown
            print(
                f"{label:6} {name:8} PSNR {quality:5.2f} dB, "
                f"{np.median(times[2:]):6.0f} ms",
                flush=True,
            )
        if options.output:
            for name, image in images.items():
                data: np.ndarray = (np.clip(image, 0, 1) * 255 + 0.5).astype(np.uint8)
                Image.fromarray(data).save(options.output / f"{label}-{name}.png")
    return 0 if worst > 20.0 else 1


if __name__ == "__main__":
    sys.exit(main())
