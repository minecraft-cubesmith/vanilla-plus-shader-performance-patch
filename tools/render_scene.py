"""Render a synthetic world with the real programs of a patched shader pack.

Usage: python tools/render_scene.py PATCHED.zip OUTPUT_FOLDER

Real chunks cover the area around the camera and LODs cover the rest, with the same
height map, so the transition can be inspected and measured. The frame stops after
the main composite pass, and a plain exposure curve replaces the pack's grading.

This emulates Iris; it does not run it. Treat a good result as necessary, not as
sufficient. It needs NumPy, Pillow, PyOpenGL and your own copy of the shader.
"""

import argparse
import io
import sys
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from gl_context import build_program, create_context
from OpenGL import GL
from PIL import Image
from shader_pack import Environment, ShaderPack, custom_uniforms, pass_scales

WIDTH: int = 1280
HEIGHT: int = 720
FAR: float = 192.0
LOD_FAR: float = 1536.0
SEA: float = 62.0
CAMERA: np.ndarray = np.array([0.0, 92.0, 0.0])
VIEWPORTS: dict[tuple[int, ...], tuple[int, int]] = {
    (3,): (256, 256),
    (15,): (16, 109),
    (10,): (514, 2560),
}
FORMATS: dict[int, int] = {
    0: GL.GL_RGBA16F,
    1: GL.GL_RGBA16,
    2: GL.GL_RGBA16,
    3: GL.GL_RGB16F,
    5: GL.GL_RGBA16F,
    7: GL.GL_RGB10_A2,
}


def height_at(x: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Return the block height of the synthetic terrain.

    Args:
        x: East-west coordinates.
        z: North-south coordinates.

    Returns:
        Array with the result.
    """
    hills: np.ndarray = 14 * np.sin(x / 61) * np.cos(z / 47) + 9 * np.sin(
        x / 23 + z / 31
    )
    rise: np.ndarray = (
        95 * np.clip((-z - 520) / 700, 0, 1) * (0.65 + 0.35 * np.sin(x / 90))
    )
    return np.floor(60 + hills + rise)


def terrain_mesh(outer: float, cell: int) -> dict[str, np.ndarray]:
    """Build axis-aligned columns within a radius of the camera.

    Args:
        outer: Radius in blocks.
        cell: Column size in blocks.

    Returns:
        Mesh arrays by name.
    """
    n: int = int(outer // cell)
    cx, cz = np.meshgrid(
        np.arange(-n, n) * cell, np.arange(-n, n) * cell, indexing="ij"
    )
    x, z = cx.ravel().astype(float), cz.ravel().astype(float)
    keep: np.ndarray = np.hypot(x + cell / 2, z + cell / 2) < outer
    x, z = x[keep], z[keep]
    mid: float = cell / 2
    h: np.ndarray = height_at(x=x + mid, z=z + mid)
    quads, normals, heights = [], [], []

    def add(corners: list[tuple], normal: tuple, mask: np.ndarray) -> None:
        """Append quads to the mesh.

        Args:
            corners: Corner coordinates of the quads.
            normal: Direction that the quads face.
            mask: Quads to keep.
        """
        quad: np.ndarray = np.stack(
            [np.stack(np.broadcast_arrays(*c), axis=-1) for c in corners], axis=1
        )
        quads.append(quad[mask])
        normals.append(np.broadcast_to(np.array(normal, float), (mask.sum(), 4, 3)))
        heights.append(np.repeat(h[mask][:, None], 4, axis=1))

    x1, z1, every = x + cell, z + cell, np.ones(len(x), bool)
    add([(x, h, z), (x, h, z1), (x1, h, z1), (x1, h, z)], (0, 1, 0), every)
    for dx, dz, corners in (
        (0, 1, lambda b: [(x, h, z1), (x, b, z1), (x1, b, z1), (x1, h, z1)]),
        (0, -1, lambda b: [(x1, h, z), (x1, b, z), (x, b, z), (x, h, z)]),
        (1, 0, lambda b: [(x1, h, z1), (x1, b, z1), (x1, b, z), (x1, h, z)]),
        (-1, 0, lambda b: [(x, h, z), (x, b, z), (x, b, z1), (x, h, z1)]),
    ):
        below: np.ndarray = height_at(x=x + mid + dx * cell, z=z + mid + dz * cell)
        add(corners(below), (dx, 0, dz), below < h)
    p, nrm = (
        np.concatenate(quads).reshape(-1, 3),
        np.concatenate(normals).reshape(-1, 3),
    )
    top: np.ndarray = np.concatenate(heights).reshape(-1)[:, None]
    grass, sand, rock = [0.42, 0.60, 0.28], [0.80, 0.75, 0.56], [0.52, 0.52, 0.53]
    color: np.ndarray = np.where(top <= SEA + 1, sand, np.where(top > 118, rock, grass))
    return {"p": p - CAMERA, "n": nrm, "c": np.c_[color, np.ones(len(p))]}


def water_mesh(outer: float) -> dict[str, np.ndarray]:
    """Build a water plane that covers a square around the camera.

    Args:
        outer: Radius in blocks.

    Returns:
        Mesh arrays by name.
    """
    cell: int = 16
    g: np.ndarray = np.arange(-outer, outer, cell)
    x, z = (a.ravel() for a in np.meshgrid(g, g, indexing="ij"))
    y: np.ndarray = np.full_like(x, SEA - 0.12)
    p: np.ndarray = np.stack(
        [
            np.stack([x, y, z], -1),
            np.stack([x, y, z + cell], -1),
            np.stack([x + cell, y, z + cell], -1),
            np.stack([x + cell, y, z], -1),
        ],
        1,
    )
    p = p[np.hypot(x + 8, z + 8) < outer].reshape(-1, 3)
    n: np.ndarray = np.broadcast_to([0.0, 1.0, 0.0], p.shape)
    return {
        "p": p - CAMERA,
        "n": n,
        "c": np.tile([0.25, 0.46, 0.89, 0.706], (len(p), 1)),
    }


def perspective(near: float, far: float) -> np.ndarray:
    """Return a column-vector projection matrix.

    Args:
        near: Near plane.
        far: Far plane.

    Returns:
        Matrix with 4 by 4 elements.
    """
    f: float = 1 / np.tan(np.radians(70) / 2)
    m: np.ndarray = np.zeros((4, 4))
    m[0, 0], m[1, 1] = f * HEIGHT / WIDTH, f
    m[2, 2], m[2, 3], m[3, 2] = (
        (far + near) / (near - far),
        2 * far * near / (near - far),
        -1,
    )
    return m


def rotation(pitch: float, yaw: float) -> np.ndarray:
    """Return the view matrix of a camera at the origin.

    Args:
        pitch: Downward tilt in degrees.
        yaw: Turn in degrees.

    Returns:
        Matrix with 4 by 4 elements.
    """
    p, y = np.radians(pitch), np.radians(yaw)
    rx: np.ndarray = np.array(
        [
            [1, 0, 0, 0],
            [0, np.cos(p), -np.sin(p), 0],
            [0, np.sin(p), np.cos(p), 0],
            [0, 0, 0, 1],
        ]
    )
    ry: np.ndarray = np.array(
        [
            [np.cos(y), 0, np.sin(y), 0],
            [0, 1, 0, 0],
            [-np.sin(y), 0, np.cos(y), 0],
            [0, 0, 0, 1],
        ]
    )
    return rx @ ry


def texture(
    fmt: int,
    w: int,
    h: int,
    data: np.ndarray | bytes | None = None,
    layout: int = GL.GL_RGBA,
    kind: int = GL.GL_FLOAT,
    smooth: bool = False,
    repeat: bool = False,
) -> int:
    """Create a 2D texture.

    Args:
        fmt: Internal format.
        w: Width.
        h: Height.
        data: Initial content.
        layout: Channel layout of the data.
        kind: Data type of the data.
        smooth: Whether to filter linearly.
        repeat: Whether to wrap around.

    Returns:
        Name of the new texture.
    """
    t: int = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, t)
    GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, fmt, w, h, 0, layout, kind, data)
    f: int = GL.GL_LINEAR if smooth else GL.GL_NEAREST
    r: int = GL.GL_REPEAT if repeat else GL.GL_CLAMP_TO_EDGE
    for key, value in (
        (GL.GL_TEXTURE_MIN_FILTER, f),
        (GL.GL_TEXTURE_MAG_FILTER, f),
        (GL.GL_TEXTURE_WRAP_S, r),
        (GL.GL_TEXTURE_WRAP_T, r),
    ):
        GL.glTexParameteri(GL.GL_TEXTURE_2D, key, value)
    return t


def solid_texture(red: float, green: float, blue: float, alpha: float) -> int:
    """Create a texture with a single colour.

    Args:
        red: Red channel.
        green: Green channel.
        blue: Blue channel.
        alpha: Alpha channel.

    Returns:
        Name of the new texture.
    """
    color: np.ndarray = np.array([red, green, blue, alpha], np.float32)
    return texture(fmt=GL.GL_RGBA8, w=1, h=1, data=color)


def depth_texture(w: int = WIDTH, h: int = HEIGHT) -> int:
    """Create a floating-point depth texture.

    Args:
        w: Width.
        h: Height.

    Returns:
        Name of the new texture.
    """
    return texture(
        fmt=GL.GL_DEPTH_COMPONENT32F, w=w, h=h, data=None, layout=GL.GL_DEPTH_COMPONENT
    )


class Scene:
    """One synthetic world and the render targets of a frame."""

    def __init__(
        self,
        archive: Path,
        dh: bool,
        options: dict,
        pitch: float,
        yaw: float,
        night: bool = False,
        dimension: str = "world0",
    ) -> None:
        """Prepare programs, targets and uniforms.

        Args:
            archive: Shader pack ZIP.
            dh: Whether DH is active.
            options: Shader option overrides.
            pitch: Downward tilt in degrees.
            yaw: Turn in degrees.
            night: Whether to use night lighting.
            dimension: World folder of the pack.
        """
        self.pack: ShaderPack = ShaderPack(archive=archive)
        self.world: str = dimension
        self.programs: dict[str, int] = {}
        self.env: Environment = Environment(
            name="render",
            distant_horizons=dh,
            textures=False,
            options={"taaEnabled": False, **options},
        )
        self.dh: bool = dh
        self.archive: Path = archive
        self.scales: dict[str, float] = pass_scales(
            archive=archive, options=self.env.options
        )
        # Buffers of the half-resolution passes shrink together with the scene.
        half: float = 0.5 * self.scales.get("composite1", 1.0)
        self.half: tuple[int, int] = (int(WIDTH * half), int(HEIGHT * half))
        self.milliseconds: float = 0.0
        self.total: float = 0.0
        self.view: np.ndarray = rotation(pitch=pitch, yaw=yaw)
        self.projection: np.ndarray = perspective(near=0.05, far=FAR * 4)
        self.lod_projection: np.ndarray = perspective(
            near=FAR * 0.4, far=(LOD_FAR + 512) * 2**0.5
        )
        self.color: dict[int, int] = {
            i: texture(
                fmt=f,
                w=256 if i == 3 else WIDTH,
                h=256 if i == 3 else HEIGHT,
                smooth=i == 3,
            )
            for i, f in FORMATS.items()
        }
        self.depth, self.depth_opaque = depth_texture(), depth_texture()
        self.lod, self.lod_opaque = depth_texture(), depth_texture()
        with zipfile.ZipFile(archive) as z:
            self.pack_properties: str = z.read("shaders/shaders.properties").decode()
            noise: Image.Image = Image.open(
                io.BytesIO(z.read("shaders/img/noise2D.png"))
            ).convert("RGBA")
        rng: np.random.Generator = np.random.default_rng(4)
        blocks: np.ndarray = (rng.random((32, 32)) > 0.62).repeat(8, 0).repeat(8, 1)
        clouds: np.ndarray = np.ones((256, 256, 4), np.float32)
        clouds[..., 3] = blocks
        shadow: int = depth_texture(w=16, h=16)
        GL.glClearTexImage(
            shadow, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT, np.array([1.0], np.float32)
        )
        GL.glBindTexture(GL.GL_TEXTURE_2D, shadow)
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, GL.GL_TEXTURE_COMPARE_MODE, GL.GL_COMPARE_REF_TO_TEXTURE
        )
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_COMPARE_FUNC, GL.GL_LEQUAL)
        self.textures: dict[str, int] = {
            f"colortex{i}": t for i, t in self.color.items()
        } | {
            "noisetex": texture(
                GL.GL_RGBA8,
                *noise.size,
                noise.tobytes(),
                GL.GL_RGBA,
                GL.GL_UNSIGNED_BYTE,
                smooth=True,
                repeat=True,
            ),
            # Iris does not filter textures of the game.
            "colortex8": texture(
                fmt=GL.GL_RGBA8, w=256, h=256, data=clouds, repeat=True
            ),
            "colortex9": solid_texture(0, 0, 0, 1),
            "colortex10": solid_texture(0, 0, 0, 0),
            "gcolor": solid_texture(1, 1, 1, 1),
            "water": solid_texture(1, 1, 1, 0.706),
            "normals": solid_texture(0.5, 0.5, 1, 1),
            "specular": solid_texture(0, 0, 0, 0),
            "shadowtex0": shadow,
            "shadowtex1": shadow,
            "shadowcolor0": solid_texture(0, 0, 0, 0),
            "depthtex0": self.depth,
            "depthtex1": self.depth_opaque,
            "depthtex2": self.depth_opaque,
            "dhDepthTex0": self.lod,
            "dhDepthTex1": self.lod_opaque,
        }
        for name, fmt in (("colortex12", GL.GL_RGBA16F), ("colortex13", GL.GL_RG16F)):
            self.textures[name] = texture(
                fmt=fmt, w=self.half[0], h=self.half[1], smooth=True
            )
        self.cloud_targets: list[int] = [
            texture(fmt=fmt, w=self.half[0], h=self.half[1], smooth=True)
            for fmt in (GL.GL_RGBA16F, GL.GL_RG16F)
        ]
        self.textures["colortex10"] = texture(fmt=GL.GL_RGBA16F, w=514, h=2560)
        self.textures["colortex15"] = texture(fmt=GL.GL_RGBA32F, w=16, h=109)
        sun: np.ndarray = np.array([0.45, 0.80, -0.39])
        sun /= np.linalg.norm(sun)
        light: np.ndarray = sun
        inv: Callable[[np.ndarray], np.ndarray] = np.linalg.inv
        v3: np.ndarray = self.view[:3, :3]
        self.uniforms: dict[str, object] = {
            "far": FAR,
            "near": 0.05,
            "dhRenderDistance": int(LOD_FAR),
            "dhNearPlane": FAR * 0.4,
            "dhFarPlane": (LOD_FAR + 512) * 2**0.5,
            "gbufferModelView": self.view,
            "gbufferModelViewInverse": inv(self.view),
            "gbufferProjection": self.projection,
            "gbufferProjectionInverse": inv(self.projection),
            "dhProjection": self.lod_projection,
            "dhProjectionInverse": inv(self.lod_projection),
            "shadowModelView": np.eye(4),
            "shadowProjection": np.diag([1 / 128, 1 / 128, -1 / 256, 1]),
            "cameraPosition": CAMERA,
            "eyeAltitude": float(CAMERA[1]),
            "viewSize": np.array([WIDTH, HEIGHT]),
            "pixelSize": np.array([1 / WIDTH, 1 / HEIGHT]),
            "viewWidth": float(WIDTH),
            "viewHeight": float(HEIGHT),
            "lightDir": light,
            "lightDirView": v3 @ light,
            "sunDir": light if not night else -light,
            "moonDir": -light if not night else light,
            "cloudLightDir": light,
            "cloudLightDirView": v3 @ light,
            "cloudLightFlip": 1.0,
            "lightFlip": 1.0,
            "sunAngle": 0.75 if night else 0.2,
            "worldTime": 18000 if night else 4000,
            "daytime": np.array([0.0, 0, 0, 1] if night else [0.0, 1, 0, 0]),
            "previousCameraPosition": CAMERA,
            "gbufferPreviousModelView": self.view,
            "gbufferPreviousProjection": self.projection,
            "skyColor": np.array([0.0, 0, 0.02] if night else [0.47, 0.65, 1.0]),
            "fogColor": np.array([0.04, 0.04, 0.08] if night else [0.72, 0.82, 1.0]),
            "RMoonPhaseOcclusion": 1.1,
            "frameTimeCounter": 3.0,
            "worldAnimTime": 0.17,
        }
        if dimension == "world-1":
            self.uniforms["fogColor"] = np.array([0.2, 0.03, 0.03])
        self.set_frame(frame=0)
        self.quad: dict[str, np.ndarray] = {
            "p": np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float),
            "n": np.zeros((4, 3)),
            "c": np.ones((4, 4)),
        }
        self.lines: list[str] = []

    def set_frame(self, frame: int) -> None:
        """Set the frame number and the uniforms that the patch adds to the pack.

        Args:
            frame: Number of the frame.
        """
        self.uniforms["frameCounter"] = frame
        self.uniforms.update(
            custom_uniforms(
                archive=self.archive,
                options=self.env.options,
                values={
                    "viewWidth": float(WIDTH),
                    "viewHeight": float(HEIGHT),
                    "frameCounter": frame,
                },
            )
        )

    def draw(
        self,
        program: str,
        targets: list[int],
        depth: int | None,
        mesh: dict,
        projection: np.ndarray,
        material: int = 0,
        entity: float = 0,
        blend: dict[int, bool] | None = None,
        targets_override: list[int] | None = None,
    ) -> None:
        """Draw a mesh with a program of the pack.

        Args:
            program: Program name without a suffix.
            targets: Render target numbers, in output order.
            depth: Depth texture to test against, or None.
            mesh: Positions, normals, colours and optional light levels.
            projection: Projection matrix.
            material: DH material number.
            entity: Block number of the pack.
            blend: Render targets that use blending.
            targets_override: Textures to draw into instead.
        """
        handle: int = self.programs.get(program, 0)
        if not handle:
            handle, log = build_program(
                vertex=self.pack.source(
                    name=f"/{self.world}/{program}.vsh", environment=self.env
                ),
                fragment=self.pack.source(
                    name=f"/{self.world}/{program}.fsh", environment=self.env
                ),
            )
            if not handle:
                raise RuntimeError(f"{program}: {log}")
            self.programs[program] = handle
        declared: list[list[int]] = self.pack.render_targets(
            name=f"/{self.world}/{program}.fsh"
        )
        assert targets in declared, f"{program} does not write to {targets}"
        GL.glUseProgram(handle)
        self.bind(handle=handle, material=material)
        buffer: int = GL.glGenFramebuffers(1)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, buffer)
        attachments: list[int] = targets_override or [self.color[t] for t in targets]
        for i, t in enumerate(attachments):
            GL.glFramebufferTexture2D(
                GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0 + i, GL.GL_TEXTURE_2D, t, 0
            )
            (GL.glEnablei if blend and blend.get(targets[i]) else GL.glDisablei)(
                GL.GL_BLEND, i
            )
        GL.glBlendFuncSeparate(
            GL.GL_SRC_ALPHA,
            GL.GL_ONE_MINUS_SRC_ALPHA,
            GL.GL_ONE,
            GL.GL_ONE_MINUS_SRC_ALPHA,
        )
        GL.glDrawBuffers(
            len(attachments),
            [GL.GL_COLOR_ATTACHMENT0 + i for i in range(len(attachments))],
        )
        if depth is None:
            GL.glDisable(GL.GL_DEPTH_TEST)
        else:
            GL.glFramebufferTexture2D(
                GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, GL.GL_TEXTURE_2D, depth, 0
            )
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_LESS)
        w, h = VIEWPORTS.get(tuple(targets), (WIDTH, HEIGHT))
        if tuple(targets) in ((12, 13), (9,)):
            w, h = self.half
        scale: float = self.scales.get(program, 1.0)
        GL.glViewport(0, 0, int(w * scale), int(h * scale))
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixd(projection.T)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixd(self.view.T if depth is not None else np.eye(4))
        p, n, c = (np.ascontiguousarray(mesh[k], np.float32) for k in "pnc")
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, p)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glNormalPointer(GL.GL_FLOAT, 0, n)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glColorPointer(4, GL.GL_FLOAT, 0, c)
        light: np.ndarray = np.tile(
            np.array([[0.5 / 16, 15.5 / 16]], np.float32), (len(p), 1)
        )
        if "l" in mesh:
            light = np.ascontiguousarray((mesh["l"] + 0.5) / 16, np.float32)
        # OpenGL only gets a pointer, so this has to live until the mesh is drawn.
        place: np.ndarray = p[:, :2].copy()
        for unit in range(3):
            GL.glClientActiveTexture(GL.GL_TEXTURE0 + unit)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, place if unit == 0 else light)
        location: int = GL.glGetAttribLocation(handle, "mc_Entity")
        if location >= 0:
            GL.glVertexAttrib2f(location, entity, 0)
        location = GL.glGetAttribLocation(handle, "at_tangent")
        if location >= 0:
            side: np.ndarray = np.abs(n[:, :1]) > 0.5
            tangent: np.ndarray = np.where(side, [[0, 0, 1, 1]], [[1, 0, 0, 1]]).astype(
                np.float32
            )
            GL.glEnableVertexAttribArray(location)
            GL.glVertexAttribPointer(location, 4, GL.GL_FLOAT, False, 0, tangent)
        GL.glFinish()
        start: float = time.perf_counter()
        GL.glDrawArrays(GL.GL_QUADS, 0, len(p))
        GL.glFinish()
        self.milliseconds = (time.perf_counter() - start) * 1e3
        self.total += self.milliseconds
        assert GL.glGetError() == 0
        if location >= 0:
            GL.glDisableVertexAttribArray(location)
        GL.glDeleteFramebuffers(1, [buffer])

    def bind(self, handle: int, material: int) -> None:
        """Set every uniform that the program declares.

        Args:
            handle: Linked program.
            material: DH material number.
        """
        unit: int = 0
        for i in range(GL.glGetProgramiv(handle, GL.GL_ACTIVE_UNIFORMS)):
            name: str | bytes = GL.glGetActiveUniform(handle, i)[0]
            name = (name.decode() if isinstance(name, bytes) else name).split("[")[0]
            where: int = GL.glGetUniformLocation(handle, name)
            if where < 0:
                continue
            if name in self.textures:
                GL.glActiveTexture(GL.GL_TEXTURE0 + unit)
                GL.glBindTexture(GL.GL_TEXTURE_2D, self.textures[name])
                GL.glUniform1i(where, unit)
                unit += 1
                continue
            value: Any = material if name == "dhMaterialId" else self.uniforms.get(name)
            if value is None:
                continue
            if isinstance(value, int):
                GL.glUniform1i(where, value)
            elif isinstance(value, float):
                GL.glUniform1f(where, value)
            elif value.shape == (4, 4):
                GL.glUniformMatrix4fv(where, 1, GL.GL_TRUE, value.astype(np.float32))
            else:
                getattr(GL, f"glUniform{len(value)}f")(where, *map(float, value))
        GL.glActiveTexture(GL.GL_TEXTURE0)

    def copy_depth(self, source: int, target: int) -> None:
        """Copy a depth texture.

        Args:
            source: Text or texture to read.
            target: Texture to write.
        """
        GL.glCopyImageSubData(
            source,
            GL.GL_TEXTURE_2D,
            0,
            0,
            0,
            0,
            target,
            GL.GL_TEXTURE_2D,
            0,
            0,
            0,
            0,
            WIDTH,
            HEIGHT,
            1,
        )

    def read(self, t: int) -> np.ndarray:
        """Read a colour texture.

        Args:
            t: Texture to read.

        Returns:
            Array with the result.
        """
        GL.glBindTexture(GL.GL_TEXTURE_2D, t)
        data: bytes = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, GL.GL_FLOAT)
        return np.frombuffer(data, np.float32).reshape(HEIGHT, WIDTH, 3)[::-1]

    def read_depth(self, t: int) -> np.ndarray:
        """Read a depth texture.

        Args:
            t: Texture to read.

        Returns:
            Array with the result.
        """
        GL.glBindTexture(GL.GL_TEXTURE_2D, t)
        data: bytes = GL.glGetTexImage(
            GL.GL_TEXTURE_2D, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT
        )
        return np.frombuffer(data, np.float32).reshape(HEIGHT, WIDTH)[::-1]

    def cache_light(self) -> None:
        """Run the pass that stores and reuse the light of LODs."""
        target: int = texture(fmt=GL.GL_RGBA32F, w=16, h=109)
        self.draw(
            program="prepare2",
            targets=[15],
            depth=None,
            mesh=self.quad,
            projection=np.eye(4),
            targets_override=[target],
        )
        self.textures["colortex15"] = target

    def trace_reflections(self) -> None:
        """Run the pass that traces reflections in half resolution."""
        size: dict[str, int] = {"w": self.half[0], "h": self.half[1]}
        target: int = texture(fmt=GL.GL_RGBA16F, **size)
        self.draw(
            program="composite",
            targets=[9],
            depth=None,
            mesh=self.quad,
            projection=np.eye(4),
            targets_override=[target],
        )
        self.textures["colortex9"] = target

    def draw_cloud_map(self, frames: int) -> float:
        """Run the pass that updates the cloud map.

        Args:
            frames: Number of frames to run.

        Returns:
            Average duration in milliseconds.
        """
        total: float = 0.0
        for frame in range(frames):
            self.uniforms["frameCounter"] = frame
            self.draw(
                program="prepare3",
                targets=[10],
                depth=None,
                mesh=self.quad,
                projection=np.eye(4),
                targets_override=[self.textures["colortex10"]],
            )
            total += self.milliseconds
        return total / frames

    def render(self, water: bool = True) -> np.ndarray:
        """Render the frame up to the main composite pass.

        Args:
            water: Whether to draw water.

        Returns:
            Array with the result.
        """
        one: np.ndarray = np.array([1.0], np.float32)
        for t in (self.depth, self.depth_opaque, self.lod, self.lod_opaque):
            GL.glClearTexImage(t, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT, one)
        for i in (0, 1, 2, 5, 7):
            GL.glClearTexImage(
                self.color[i],
                0,
                GL.GL_RGBA,
                GL.GL_FLOAT,
                np.array(
                    [1.0] * 4 if i == 7 else [0, 0, 0, 1.0 if i == 0 else 0], np.float32
                ),
            )
        flat: np.ndarray = np.eye(4)
        if self.world == "world0":
            self.draw(
                program="prepare",
                targets=[3],
                depth=None,
                mesh=self.quad,
                projection=flat,
            )
            self.draw(
                program="prepare1",
                targets=[0],
                depth=None,
                mesh=self.quad,
                projection=flat,
            )
            if self.env.options.get("VPDH_LIGHT_CACHE"):
                self.cache_light()
        else:
            self.draw(
                program="prepare",
                targets=[0],
                depth=None,
                mesh=self.quad,
                projection=flat,
            )
        opaque, clear = [0, 1, 2], [5, 1, 2, 7]
        if self.dh:
            self.draw(
                program="dh_terrain",
                targets=opaque,
                depth=self.lod,
                mesh=terrain_mesh(outer=LOD_FAR, cell=8),
                projection=self.lod_projection,
            )
            self.copy_depth(source=self.lod, target=self.lod_opaque)
        self.draw(
            program="gbuffers_terrain",
            targets=opaque,
            depth=self.depth,
            mesh=terrain_mesh(outer=FAR, cell=8),
            projection=self.projection,
        )
        self.copy_depth(source=self.depth, target=self.depth_opaque)
        self.forward: np.ndarray = self.read(t=self.color[0])
        if self.env.options.get("VPDH_HALF_CLOUDS") and self.world == "world0":
            self.draw(
                program="deferred1",
                targets=[12, 13],
                depth=None,
                mesh=self.quad,
                projection=flat,
                targets_override=self.cloud_targets,
            )
            # Like Iris, read the last frame while drawing and the new one afterwards.
            old: list[int] = [self.textures["colortex12"], self.textures["colortex13"]]
            self.textures["colortex12"], self.textures["colortex13"] = (
                self.cloud_targets
            )
            self.cloud_targets = old
        if water:
            block: int = self.textures["gcolor"]
            blend: dict[int, bool] = {5: True, 7: True}
            if self.dh:
                self.draw(
                    program="dh_water",
                    targets=clear,
                    depth=self.lod,
                    mesh=water_mesh(outer=LOD_FAR),
                    projection=self.lod_projection,
                    material=12,
                    blend=blend,
                )
            # Chunks take their opacity from the texture, LODs from the vertex colour.
            near: dict[str, np.ndarray] = water_mesh(outer=FAR)
            near["c"][:, 3] = 1.0
            self.textures["gcolor"] = self.textures["water"]
            self.draw(
                program="gbuffers_water",
                targets=clear,
                depth=self.depth,
                mesh=near,
                projection=self.projection,
                entity=10001,
                blend=blend,
            )
            self.textures["gcolor"] = block
        if self.env.options.get("VPDH_HALF_REFLECTIONS") and self.world == "world0":
            self.trace_reflections()
        result: int = texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT)
        mask: int = texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT)
        nether: bool = self.world == "world-1"
        self.draw(
            program="composite1",
            targets=[0] if nether else [0, 2],
            depth=None,
            mesh=self.quad,
            projection=flat,
            targets_override=[result] if nether else [result, mask],
        )
        # The passes after this one read and replace the image.
        self.result: int = result
        return self.read(t=result)


def save(image: np.ndarray, path: Path, exposure: float) -> None:
    """Save linear colours with a simple exposure curve.

    Args:
        image: Linear colours.
        path: File to write.
        exposure: Brightness factor.
    """
    mapped: np.ndarray = 1 - np.exp(-np.maximum(image, 0) * exposure)
    Image.fromarray((mapped ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)).save(path)


def main() -> int:
    """Render all test images and check the ones that can be measured.

    Returns:
        0 if everything passed, else 1.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("output", type=Path)
    options: argparse.Namespace = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    print(create_context())

    fancy: dict[str, bool | str] = {
        "reflectionsEnabled": True,
        "customWaterNormals": True,
        "customWaterColor": True,
    }
    for name, dh, extra, night, world, exposure in (
        ("day-original", False, fancy, False, "world0", 2.2),
        ("day-dh", True, fancy, False, "world0", 2.2),
        ("day-dh-default-options", True, {}, False, "world0", 2.2),
        (
            "day-dh-no-lod-reflections",
            True,
            {**fancy, "VPDH_REFLECTIONS": False},
            False,
            "world0",
            2.2,
        ),
        ("night-dh", True, fancy, True, "world0", 40.0),
        ("end-dh", True, fancy, False, "world1", 5.0),
        ("nether-dh", True, {}, False, "world-1", 30.0),
    ):
        scene: Scene = Scene(
            archive=options.pack,
            dh=dh,
            options=extra,
            pitch=7,
            yaw=0,
            night=night,
            dimension=world,
        )
        save(
            image=scene.render(water=world == "world0"),
            path=options.output / f"{name}.png",
            exposure=exposure,
        )

    # Same surface, once as a chunk and once as an LOD: lighting has to agree.
    scene = Scene(
        archive=options.pack,
        dh=True,
        options={"cloudVolumeEnabled": False, "VPDH_OVERLAP": "192"},
        pitch=20,
        yaw=0,
    )
    scene.render(water=False)
    chunk: np.ndarray = scene.forward.copy()
    for t in (scene.color[0], scene.color[1], scene.color[2]):
        GL.glClearTexImage(t, 0, GL.GL_RGBA, GL.GL_FLOAT, np.zeros(4, np.float32))
    GL.glClearTexImage(
        scene.lod, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT, np.array([1.0], np.float32)
    )
    scene.draw(
        program="dh_terrain",
        targets=[0, 1, 2],
        depth=scene.lod,
        mesh=terrain_mesh(outer=LOD_FAR, cell=8),
        projection=scene.lod_projection,
    )
    lod: np.ndarray = scene.read(t=scene.color[0])
    distance: list[np.ndarray] = [
        2 * n * f / (f + n - (2 * d - 1) * (f - n))
        for d, n, f in (
            (scene.read_depth(t=scene.depth_opaque).astype(float), 0.05, FAR * 4),
            (
                scene.read_depth(t=scene.lod).astype(float),
                FAR * 0.4,
                (LOD_FAR + 512) * 2**0.5,
            ),
        )
    ]
    both: np.ndarray = np.abs(distance[0] - distance[1]) < 0.02
    error: np.ndarray = np.abs(lod[both] - chunk[both])
    print(
        f"Lighting, chunk versus LOD: {both.sum()} pixels, "
        f"mean {chunk[both].mean():.4f}, "
        f"99th percentile difference {np.percentile(error, 99):.6f}"
    )
    return 0 if both.sum() > 1000 and np.percentile(error, 99) < 0.01 else 1


if __name__ == "__main__":
    sys.exit(main())
