"""Measure how much the colour of LOD faces changes from one frame to the next.

Usage: python tools/measure_flicker.py PATCHED.zip [OUTPUT_DIRECTORY]

The camera stands still or walks. Only the offset of the anti-aliasing and the position
change, so a face should keep its colour. Pixels at an edge of a face are left out.
The function that reads LOD textures copies the one of Iris 1.12.4, and once the one of
Distant Horizons for comparison.
"""

import argparse
import re
import sys
from pathlib import Path

import numpy as np
from gl_context import create_context
from OpenGL import GL
from render_scene import (
    CAMERA,
    FAR,
    HEIGHT,
    LOD_FAR,
    WIDTH,
    Scene,
    save,
    terrain_mesh,
    texture,
)
from shader_pack import Environment

FRAMES: int = 8
EXPOSURE: float = 2.2
LIMIT: float = 1.0
RINGS: tuple[tuple[float, float], ...] = ((192, 256), (256, 384), (384, 768))


def tile_texture() -> int:
    """Create a block texture with all mipmaps, relative to mid grey like those of DH.

    Returns:
        Name of the new texture.
    """
    rng: np.random.Generator = np.random.default_rng(7)
    level: np.ndarray = 0.5 + rng.normal(0, 0.08, (16, 16))
    level += 0.5 - level.mean()
    handle: int = texture(fmt=GL.GL_RGBA8, w=16, h=16, repeat=False)
    for mip in range(5):
        pixels: np.ndarray = np.ones((*level.shape, 4), np.float32)
        pixels[..., :3] = level[..., None]
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            mip,
            GL.GL_RGBA8,
            *level.shape,
            0,
            GL.GL_RGBA,
            GL.GL_FLOAT,
            pixels,
        )
        if len(level) > 1:
            half: int = len(level) // 2
            level = level.reshape(half, 2, half, 2).mean((1, 3))
    GL.glTexParameteri(
        GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST_MIPMAP_LINEAR
    )
    return handle


def frames(
    archive: Path, tiles: str, options: dict[str, bool], pitch: float, step: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Draw the LODs in consecutive frames.

    Args:
        archive: Shader pack ZIP.
        tiles: Whose texture function to use.
        options: Shader option overrides.
        pitch: Downward tilt in degrees.
        step: Blocks that the camera moves per frame.

    Returns:
        Display colours of all frames, pixels inside a face, and distances.
    """
    scene: Scene = Scene(
        archive=archive,
        dh=True,
        options={"taaEnabled": True, **options},
        pitch=pitch,
        yaw=0,
    )
    scene.env = Environment(
        name="flicker", textures=bool(tiles), tiles=tiles, options=scene.env.options
    )
    scene.textures["dhBlockAtlas"] = tile_texture()
    properties: str = scene.pack_properties
    mesh: dict[str, np.ndarray] = terrain_mesh(outer=LOD_FAR, cell=8)
    start: np.ndarray = mesh["p"].copy()
    images, normals, depths = [], [], []
    scene.uniforms["vpdhTestCamera"] = CAMERA
    scene.render(water=False)
    for frame in range(FRAMES):
        scene.set_frame(frame=frame)
        scene.uniforms["taaOffset"] = jitter(properties=properties, frame=frame)
        moved: np.ndarray = np.array([0.0, 0.0, -step * frame])
        mesh["p"] = start - moved
        scene.uniforms["cameraPosition"] = CAMERA + moved
        scene.uniforms["vpdhTestCamera"] = CAMERA + moved
        for i in (0, 1, 2):
            GL.glClearTexImage(
                scene.color[i], 0, GL.GL_RGBA, GL.GL_FLOAT, np.zeros(4, np.float32)
            )
        GL.glClearTexImage(
            scene.lod, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT, np.ones(1, np.float32)
        )
        scene.draw(
            program="dh_terrain",
            targets=[0, 1, 2],
            depth=scene.lod,
            mesh=mesh,
            projection=scene.lod_projection,
        )
        linear: np.ndarray = scene.read(t=scene.color[0]).copy()
        images.append((1 - np.exp(-linear * EXPOSURE)) ** (1 / 2.2) * 255)
        normals.append(scene.read(t=scene.color[1])[..., :2].copy())
        depths.append(scene.read_depth(t=scene.lod).astype(float))
    n, f = FAR * 0.4, (LOD_FAR + 512) * 2**0.5
    z: np.ndarray = 2 * n * f / (f + n - (2 * np.array(depths) - 1) * (f - n))
    # A pixel counts if it and its neighbours show the same direction in every frame.
    inside: np.ndarray = depths[0] < 1
    for normal, depth in zip(normals, depths, strict=True):
        for shift in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)):
            other: np.ndarray = np.roll(normal, shift, (0, 1))
            inside &= np.abs(other - normals[0]).max(-1) < 1e-3
            inside &= np.roll(depth, shift, (0, 1)) < 1
    return np.array(images), inside, z.mean(0)


def jitter(properties: str, frame: int) -> np.ndarray:
    """Return the offset that the anti-aliasing of the pack gives a frame.

    Args:
        properties: Content of ``shaders.properties``.
        frame: Number of the frame.

    Returns:
        Offset in clip space.
    """
    block: str = properties.split("uniform.vec2.taaOffset", 1)[1]
    found: list[str] = re.findall(r"fmod8 == \d,\s*(-?[\d.]+)", block)[:16]
    values: np.ndarray = np.array(found, float).reshape(2, 8)
    return values[:, frame % 8] * 0.6 / np.array([WIDTH, HEIGHT])


def main() -> int:
    """Compare the texture functions.

    Returns:
        0 if faces stay steady with the texture function of Iris, else 1.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    arguments: argparse.Namespace = parser.parse_args()
    print(create_context())
    table: dict[str, bool] = {"VPDH_LOD_FACES": True, "VPDH_LIGHT_CACHE": True}
    worst: float = 0.0
    print("Average change of a pixel between frames, in steps of 1/255")
    print(f"{'':34}" + "".join(f"{f'{a}-{b} m':>12}" for a, b in RINGS))
    for step in (0.0, 0.07):
        for name, tiles, options in (
            ("no textures", "", table),
            ("texture function of Iris", "iris", table),
            ("  light per pixel", "iris", dict.fromkeys(table, False)),
            ("texture function of DH", "dh", table),
        ):
            images, inside, z = frames(
                archive=arguments.pack,
                tiles=tiles,
                options=options,
                pitch=12,
                step=step,
            )
            change: np.ndarray = np.abs(np.diff(images, axis=0)).mean((0, 3))
            row: list[float] = [
                float(change[inside & (z >= a) & (z < b)].mean()) for a, b in RINGS
            ]
            label: str = f"{'walking' if step else 'still'}, {name.strip()}"
            print(f"{label:34}" + "".join(f"{value:12.3f}" for value in row))
            if tiles == "iris":
                worst = max(worst, *row)
            if arguments.output and not step:
                arguments.output.mkdir(parents=True, exist_ok=True)
                linear: np.ndarray = -np.log(
                    1 - np.minimum(images[0] / 255, 0.999) ** 2.2
                )
                save(
                    image=linear / EXPOSURE,
                    path=arguments.output / f"{name.strip().replace(' ', '-')}.png",
                    exposure=EXPOSURE,
                )
    return 0 if worst < LIMIT else 1


if __name__ == "__main__":
    sys.exit(main())
