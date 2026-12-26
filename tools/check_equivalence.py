"""Check the claims that a patch leaves the image unchanged.

Usage: python tools/check_equivalence.py ORIGINAL.zip PATCHED.zip

1. Without DH and with all options off, every program of PATCHED preprocesses to the
   same tokens as ORIGINAL. PATCHED therefore has to be made without --optimize.
2. The shadow optimization gives the same pixels for random coloured shadows.
3. The sky and exposure optimizations do not change any data that is used.
4. The passes that can be skipped really return their input while they are off.
5. LOD depth survives the conversion used for anti-aliasing and motion blur.
6. Depth of field only changes where it blurs by less than half a pixel.

Needs NumPy, Pillow, PyOpenGL, the C preprocessor ``cpp`` and your own shader copy.
"""

import argparse
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
from check_glsl import EVERYTHING, FANCY, NOTHING
from gl_context import create_context
from OpenGL import GL
from render_scene import FAR, HEIGHT, LOD_FAR, WIDTH, Scene, terrain_mesh, texture
from shader_pack import Environment, ShaderPack


def preprocess(source: str) -> str:
    """Run the C preprocessor on GLSL and drop the version directive.

    Args:
        source: Complete GLSL source.

    Returns:
        Source without directives and comments.
    """
    body: str = re.sub(r"^\s*#version[^\n]*\n", "", source, flags=re.MULTILINE)
    result: subprocess.CompletedProcess[str] = subprocess.run(
        ["cpp", "-P", "-undef", "-nostdinc", "-w"],
        input=body,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def tokens(source: str) -> str:
    """Preprocess GLSL and reduce it to single-spaced tokens.

    Args:
        source: Complete GLSL source.

    Returns:
        Normalised text.
    """
    return " ".join(preprocess(source=source).split())


def check_neutral(original: Path, patched: Path) -> bool:
    """Compare all programs without DH.

    Args:
        original: Archive of the original shader.
        patched: Archive with the DH patch.

    Returns:
        Whether the check passed.
    """
    before, after = ShaderPack(archive=original), ShaderPack(archive=patched)
    equal: int = 0
    total: int = 0
    for name, options in (
        ("default", {}),
        ("fancy", FANCY),
        ("everything", EVERYTHING),
        ("minimal", NOTHING),
    ):
        environment: Environment = Environment(
            name=name, distant_horizons=False, options=options
        )
        for program in before.programs():
            for suffix in (".vsh", ".fsh"):
                total += 1
                equal += tokens(
                    source=before.source(name=program + suffix, environment=environment)
                ) == tokens(
                    source=after.source(name=program + suffix, environment=environment)
                )
    print(f"Without DH: {equal} of {total} shaders are token-identical to the original")
    return equal == total


def check_buffers(original: Path, patched: Path) -> bool:
    """Check that no buffer of the pack's geometry programs changes its size or format.

    Such programs share the depth buffer of the screen, so all of their targets need the
    size of the screen.

    Args:
        original: Archive of the original shader.
        patched: Archive with the DH patch.

    Returns:
        Whether the check passed.
    """
    before, after = ShaderPack(archive=original), ShaderPack(archive=patched)
    for pack, archive in ((before, original), (after, patched)):
        with zipfile.ZipFile(archive) as content:
            pack.files["properties"] = content.read(
                "shaders/shaders.properties"
            ).decode()
    used: set[int] = {
        target
        for program in before.programs()
        if "/gbuffers_" in program or "/dh_" in program
        for targets in before.render_targets(name=program + ".fsh")
        for target in targets
    }
    pattern: str = r"(?:size\.buffer\.|const (?:int|bool) )colortex(\d+)"
    changed: set[int] = set()
    for name, text in after.files.items():
        old: set[str] = set(before.files.get(name, "").splitlines())
        for line in text.splitlines():
            if line not in old:
                changed |= {int(number) for number in re.findall(pattern, line)}
    clash: set[int] = used & changed
    print(f"Buffers: geometry uses {sorted(used)}, the patch changes {sorted(changed)}")
    return not clash and bool(changed)


def random_shadows(
    scene: Scene, seed: int, tint: float = 0.3, solid_in_first: bool = True
) -> None:
    """Fill the shadow map with random solid and coloured occluders.

    Args:
        scene: Scene to change.
        seed: Random seed.
        tint: Share of the shadow map with coloured shadows.
        solid_in_first: Whether solid occluders are in the first map as well.
    """
    size: int = 2048
    rng: np.random.Generator = np.random.default_rng(seed)
    solid: np.ndarray = (
        np.where(rng.random((256, 256)) < 0.3, 0.2, 1.0).repeat(8, 0).repeat(8, 1)
    )
    tinted: np.ndarray = (
        np.where(rng.random((512, 512)) < tint, 0.1, 1.0).repeat(4, 0).repeat(4, 1)
    )
    first: np.ndarray = np.minimum(solid, tinted) if solid_in_first else tinted
    for name, depth in (
        ("shadowtex1", solid),
        ("shadowtex0", first),
    ):
        t: int = texture(
            fmt=GL.GL_DEPTH_COMPONENT32F,
            w=size,
            h=size,
            data=depth.astype(np.float32),
            layout=GL.GL_DEPTH_COMPONENT,
            smooth=True,
        )
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, GL.GL_TEXTURE_COMPARE_MODE, GL.GL_COMPARE_REF_TO_TEXTURE
        )
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_COMPARE_FUNC, GL.GL_LEQUAL)
        scene.textures[name] = t
    color: np.ndarray = rng.random((size, size, 4), dtype=np.float32)
    scene.textures["shadowcolor0"] = texture(
        fmt=GL.GL_RGBA8, w=size, h=size, data=color
    )


def check_shadow(archive: Path) -> bool:
    """Compare chunk lighting with and without the shadow optimization.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    worst: float = 0.0
    lit: int = 0
    for seed in range(4):
        images: list[np.ndarray] = []
        for enabled in (False, True):
            scene: Scene = Scene(
                archive=archive,
                dh=True,
                options={"VPDH_OPT_SHADOW_COLOR": enabled},
                pitch=25,
                yaw=60 * seed,
            )
            random_shadows(scene=scene, seed=seed)
            clear_depth(scene=scene)
            scene.draw(
                program="gbuffers_terrain",
                targets=[0, 1, 2],
                depth=scene.depth,
                mesh=terrain_mesh(outer=FAR, cell=8),
                projection=scene.projection,
            )
            images.append(scene.read(t=scene.color[0]).copy())
        worst = max(worst, float(np.abs(images[0] - images[1]).max()))
        lit += len(np.unique(images[0].reshape(-1, 3).round(4), axis=0))
    print(
        f"Shadow optimization: largest pixel difference {worst:.7f} "
        f"({lit} distinct colours)"
    )
    return worst < 1e-3 and lit > 1000


def check_entity_shadow(archive: Path) -> bool:
    """Check that an occluder in the second shadow map alone casts a full shadow.

    The mod Shadow Pause draws entities like this to save a pass.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    images: list[np.ndarray] = []
    for both in (True, False):
        scene: Scene = Scene(
            archive=archive,
            dh=True,
            options={"VPDH_OPT_SHADOW_COLOR": not both},
            pitch=25,
            yaw=60,
        )
        random_shadows(scene=scene, seed=1)
        # Without this, the first map is the nearer one of both, like in the game.
        if not both:
            random_shadows(scene=scene, seed=1, solid_in_first=False)
        clear_depth(scene=scene)
        scene.draw(
            program="gbuffers_terrain",
            targets=[0, 1, 2],
            depth=scene.depth,
            mesh=terrain_mesh(outer=FAR, cell=8),
            projection=scene.projection,
        )
        images.append(scene.read(t=scene.color[0]).copy())
    worst: float = float(np.abs(images[0] - images[1]).max())
    print(f"Entities in one shadow map only: largest pixel difference {worst:.7f}")
    return worst < 1e-3


def clear_depth(scene: Scene) -> None:
    """Reset the depth of a scene.

    Args:
        scene: Scene to change.
    """
    far: np.ndarray = np.array([1.0], np.float32)
    GL.glClearTexImage(scene.depth, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT, far)


def check_rewrites(archive: Path) -> bool:
    """Compare frames with and without the options that avoid repeated work.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether all frames are identical.
    """
    water: dict[str, bool | str] = {
        "reflectionsEnabled": True,
        "customWaterNormals": True,
        "customWaterColor": True,
    }
    passed: bool = True
    for label, option, base, pitch, night, wetness in (
        ("clouds", "VPDH_OPT_CLOUD_READS", {}, -20, False, 0.0),
        ("clouds at the horizon", "VPDH_OPT_CLOUD_READS", {}, 2, False, 0.0),
        ("clouds behind the ground", "VPDH_OPT_CLOUD_READS", {}, 20, False, 0.0),
        ("clouds in rain", "VPDH_OPT_CLOUD_READS", {}, 2, False, 1.0),
        ("water waves", "VPDH_OPT_WATER_READS", water, 10, False, 0.0),
        ("unused work, day", "VPDH_OPT_UNUSED_WORK", {}, 2, False, 0.0),
        ("unused work, night", "VPDH_OPT_UNUSED_WORK", {}, -20, True, 0.0),
        ("unused work, reflections", "VPDH_OPT_UNUSED_WORK", water, 2, False, 0.0),
    ):
        images: list[np.ndarray] = []
        for enabled in (False, True):
            scene: Scene = Scene(
                archive=archive,
                dh=True,
                options={**base, option: enabled},
                pitch=pitch,
                yaw=0,
                night=night,
            )
            scene.uniforms["wetness"] = wetness
            images.append(np.array(scene.render()))
        same: bool = bool(np.array_equal(images[0], images[1]))
        passed &= same
        print(f"Rewrite, {label}: {'identical' if same else 'DIFFERENT'}")
    return passed


def check_lod_light(archive: Path) -> bool:
    """Compare LODs lit per pixel with LODs lit per face and from the light table.

    Every face gets random light levels and a random colour, with and without glow.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether only rounding differs.
    """
    mesh: dict[str, np.ndarray] = terrain_mesh(outer=1536, cell=16)
    rng: np.random.Generator = np.random.default_rng(5)
    faces: int = len(mesh["p"]) // 4
    mesh["l"] = rng.integers(0, 16, (faces, 2)).repeat(4, 0)
    mesh["c"][:, :3] = rng.random((faces, 3)).repeat(4, 0)
    passed: bool = True
    for world, material, night in (
        ("world0", 0, False),
        ("world0", 0, True),
        ("world0", 6, False),
        ("world1", 0, False),
        ("world-1", 0, False),
    ):
        images: list[list[np.ndarray]] = []
        for enabled in (False, True):
            scene: Scene = Scene(
                archive=archive,
                dh=True,
                options={
                    "reflectionsEnabled": True,
                    "VPDH_LOD_FACES": enabled,
                    "VPDH_LIGHT_CACHE": enabled,
                },
                pitch=2,
                yaw=0,
                night=night,
                dimension=world,
            )
            if enabled and world == "world0":
                scene.cache_light()
            clear_depth(scene=scene)
            far: np.ndarray = np.array([1.0], np.float32)
            GL.glClearTexImage(scene.lod, 0, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT, far)
            scene.draw(
                program="dh_terrain",
                targets=[0, 1, 2],
                depth=scene.lod,
                mesh=mesh,
                projection=scene.lod_projection,
                material=material,
            )
            images.append([scene.read(t=scene.color[i]).copy() for i in range(3)])
        before, after = images
        light: float = float(np.abs(before[0] - after[0]).max())
        brightest: float = float(before[0].max())
        data: float = float(np.abs(before[1] - after[1]).max())
        passed &= light < 2e-3 * brightest and data < 1e-4 and brightest > 0
        print(
            f"LOD light, {world}, material {material}, {'night' if night else 'day'}: "
            f"largest difference {light:.6f} of {brightest:.3f}, normals {data:.6f}"
        )
    return passed


def check_light_schedule(archive: Path) -> bool:
    """Check when each of the six light tables is calculated again.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether all tables follow the formula and react to sudden changes.
    """
    scene: Scene = Scene(
        archive=archive,
        dh=True,
        options={"VPDH_LOD_FACES": True, "VPDH_LIGHT_CACHE": True},
        pitch=0,
        yaw=0,
    )

    def updates(seconds: float) -> list[bool]:
        """Run the pass at a time and tell which tables were made in it."""
        scene.uniforms["frameTimeCounter"] = seconds
        scene.cache_light()
        GL.glBindTexture(GL.GL_TEXTURE_2D, scene.textures["colortex15"])
        data: bytes = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, GL.GL_FLOAT)
        table: np.ndarray = np.frombuffer(data, np.float32).reshape(109, 16, 4)
        return [
            bool(abs(table[1 + i * 18, 0, 3] - seconds - 1) < 1e-4) for i in range(6)
        ]

    passed: bool = all(updates(seconds=100.0))
    waits: list[float] = [0.0] * 6
    for step in range(1, 220):
        now: float = 100.0 + step * 0.05
        for i, made in enumerate(updates(seconds=now)):
            if made and not waits[i]:
                waits[i] = now - 100.0
    expected: list[float] = [min(5 * (16 << i) / 32, 10.0) for i in range(6)]
    passed &= bool(np.allclose(waits, expected, atol=0.051))
    scene.uniforms["sunAngle"] = 0.75
    passed &= all(updates(seconds=now + 0.01))
    print(f"LOD light tables: updated after {[round(w, 2) for w in waits]} seconds")
    return passed


def check_sky(archive: Path) -> bool:
    """Compare the sky seen with and without the unused half.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    images: list[np.ndarray] = []
    for enabled in (False, True):
        scene: Scene = Scene(
            archive=archive,
            dh=True,
            options={"VPDH_OPT_SKY_CAPTURE": enabled},
            pitch=0,
            yaw=30,
        )
        images.append(scene.render().copy())
    same: bool = np.array_equal(images[0], images[1])
    print(f"Unused sky: frame is {'identical' if same else 'DIFFERENT'}")
    return same


def exposure_chain(
    archive: Path, options: dict[str, bool | str]
) -> tuple[np.ndarray, np.ndarray, float]:
    """Run bloom and both exposure passes on random input.

    Args:
        archive: Shader pack ZIP.
        options: Option overrides.

    Returns:
        Bloom image, the exposure texels that the final pass reads, and the share of
        the screen that the passes draw to, added up.
    """
    scene: Scene = Scene(
        archive=archive,
        dh=True,
        options=options,
        pitch=0,
        yaw=0,
    )
    noise: np.ndarray = np.random.default_rng(3).random(
        (HEIGHT, WIDTH, 4), dtype=np.float32
    )
    scene.textures["colortex0"] = texture(
        fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT, data=noise * 3
    )
    bloom: int = texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT)
    exposure: int = 0
    area: float = 0.0
    for program in ("composite12", "composite13", "composite14"):
        # What a smaller pass leaves alone has old data. It must not matter.
        exposure = texture(fmt=GL.GL_R16F, w=WIDTH, h=HEIGHT, data=noise * 50)
        area += scene.scales.get(program, 1.0) ** 2
        first: bool = program == "composite12"
        scene.draw(
            program=program,
            targets=[5, 6] if first else [6],
            depth=None,
            mesh=scene.quad,
            projection=np.eye(4),
            targets_override=[bloom, exposure] if first else [exposure],
        )
        scene.textures["colortex6"] = exposure
    used: np.ndarray = scene.read(t=exposure)[::-1][: HEIGHT // 64, : WIDTH // 64, 0]
    return scene.read(t=bloom).copy(), used.copy(), area


def check_exposure(archive: Path) -> bool:
    """Compare bloom and exposure with and without the optimization.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    passed: bool = True
    for bloom, fast in ((True, False), (True, True), (False, False), (False, True)):
        common: dict[str, bool | str] = {
            "bloomEnabled": bloom,
            "VPDH_FAST_BLOOM": fast,
            "VPDH_OPT_EXPOSURE": False,
            "VPDH_OPT_EXPOSURE_AREA": False,
        }
        before: tuple[np.ndarray, np.ndarray, float] = exposure_chain(
            archive=archive, options=common
        )
        for names in (
            ("VPDH_OPT_EXPOSURE",),
            ("VPDH_OPT_EXPOSURE_AREA",),
            ("VPDH_OPT_EXPOSURE", "VPDH_OPT_EXPOSURE_AREA"),
        ):
            after: tuple[np.ndarray, np.ndarray, float] = exposure_chain(
                archive=archive, options={**common, **dict.fromkeys(names, True)}
            )
            same: bool = np.array_equal(before[1], after[1])
            same &= float(before[1].min()) > 0.0
            if bloom:
                same &= np.array_equal(before[0], after[0])
                same &= float(before[0].max()) > 0.0
            passed &= same
            print(
                f"Exposure, bloom {'on' if bloom else 'off'}, "
                f"two-step {'on' if fast else 'off'}, {' and '.join(names)}: "
                f"used data is {'identical' if same else 'DIFFERENT'}, "
                f"passes cover {after[2]:.2f} instead of {before[2]:.2f} screens"
            )
    return passed


def check_focus(archive: Path) -> bool:
    """Compare depth of field with and without the optimization.

    Where the blur is larger, no pixel may change. Elsewhere the change has to be small.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    passed: bool = True
    for label, zoom, pitch in (
        ("wide view", 0.49, 5),
        ("wide view, ground", 0.49, 60),
        ("normal view", 1.0, 5),
        ("zoom", 4.0, 5),
    ):
        images: list[np.ndarray] = []
        durations: list[float] = []
        for enabled, fast in ((False, False), (True, False), (True, True)):
            scene: Scene = Scene(
                archive=archive,
                dh=True,
                options={
                    "DoFToggle": True,
                    "VPDH_OPT_SMALL_BLUR": enabled,
                    "VPDH_FAST_DOF": fast,
                },
                pitch=pitch,
                yaw=0,
            )
            scene.projection = np.diag([zoom, zoom, 1.0, 1.0]) @ scene.projection
            scene.uniforms["gbufferProjection"] = scene.projection
            scene.uniforms["gbufferProjectionInverse"] = np.linalg.inv(scene.projection)
            scene.render()
            depth: np.ndarray = scene.read_depth(t=scene.depth).reshape(HEIGHT, WIDTH)
            scene.uniforms["centerDepthSmooth"] = float(depth[HEIGHT // 2, WIDTH // 2])
            image: np.ndarray = np.clip(scene.read(t=scene.color[0]), 0, 40).copy()
            source: int = texture(
                fmt=GL.GL_RGBA16F,
                w=WIDTH,
                h=HEIGHT,
                data=image[::-1].copy(),
                layout=GL.GL_RGB,
                smooth=True,
            )
            GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
            GL.glTexParameteri(
                GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR
            )
            scene.textures["colortex0"] = source
            target: int = texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT)
            for repeat in range(4):
                start: float = time.perf_counter()
                scene.draw(
                    program="composite10",
                    targets=[0],
                    depth=None,
                    mesh=scene.quad,
                    projection=np.eye(4),
                    targets_override=[target],
                )
                GL.glFinish()
                if repeat:
                    durations.append(time.perf_counter() - start)
            images.append(scene.read(t=target)[..., :3].copy())
        view: np.ndarray = scene.projection
        eye: np.ndarray = view[2, 3] / (depth * 2 - 1 + view[2, 2])
        focus: float = float(eye[HEIGHT // 2, WIDTH // 2])
        length: float = 0.5 * 0.035 * float(view[0, 0])
        lens: float = length / 2.8
        blur: np.ndarray = 1e3 * 2 * np.pi * length**2 * lens * WIDTH
        blur = blur * np.abs(eye - focus) / (eye * (focus + lens))
        large: np.ndarray = blur > 0.502
        change: np.ndarray = np.abs(images[0] - images[1]).max(axis=-1)
        relative: float = float(change.mean() / image[..., :3].mean())
        exact: bool = float(change[large].max(initial=0.0)) == 0.0
        fewer: float = float(
            np.abs(images[0] - images[2]).mean() / image[..., :3].mean()
        )
        passed &= exact and relative < 0.02 and fewer < 0.02
        print(
            f"Depth of field, {label}: focus {focus:.1f} blocks, "
            f"{100 * large.mean():.0f} % blurred by more than half a pixel "
            f"({'identical' if exact else 'DIFFERENT'} there), "
            f"mean change {100 * relative:.2f} %, "
            f"{1000 * np.median(durations[:3]):.0f} ms before, "
            f"{1000 * np.median(durations[3:6]):.0f} ms after; "
            f"with fewer samples {100 * fewer:.2f} %, "
            f"{1000 * np.median(durations[6:]):.0f} ms (software renderer)"
        )
    return passed


def check_copies(archive: Path) -> bool:
    """Check that the skipped passes copy their input.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    passed: bool = True
    for world, program, options in (
        ("world0", "deferred", {}),
        ("world1", "deferred", {}),
        ("world-1", "deferred", {}),
        ("world0", "composite2", {"godraysEnabled": False}),
    ):
        scene: Scene = Scene(
            archive=archive, dh=True, options=options, pitch=5, yaw=0, dimension=world
        )
        noise: np.ndarray = (
            np.random.default_rng(1).random((HEIGHT, WIDTH, 4), dtype=np.float32) * 40
        )
        scene.textures["colortex0"] = texture(
            fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT, data=noise
        )
        target: int = texture(fmt=GL.GL_RGBA16F, w=WIDTH, h=HEIGHT)
        scene.draw(
            program=program,
            targets=[0],
            depth=None,
            mesh=scene.quad,
            projection=np.eye(4),
            targets_override=[target],
        )
        same: bool = np.array_equal(
            scene.read(t=target), scene.read(t=scene.textures["colortex0"])
        )
        print(
            f"Skipped pass {world}/{program}: {'exact copy' if same else 'NOT A COPY'}"
        )
        passed &= same
    return passed


def check_reprojection(archive: Path) -> bool:
    """Compare LOD distances before and after the depth conversion.

    Args:
        archive: Shader pack ZIP.

    Returns:
        Whether the check passed.
    """
    scene: Scene = Scene(archive=archive, dh=True, options={}, pitch=0, yaw=0)
    near, far = FAR * 0.4, (LOD_FAR + 512) * 2**0.5
    distance: np.ndarray = np.geomspace(FAR, LOD_FAR, WIDTH)[None, :].repeat(HEIGHT, 0)
    depth: np.ndarray = (
        (far + near) / (far - near) - 2 * far * near / ((far - near) * distance)
    ) / 2 + 0.5
    for name in ("dhDepthTex0", "dhDepthTex1"):
        scene.textures[name] = texture(
            fmt=GL.GL_DEPTH_COMPONENT32F,
            w=WIDTH,
            h=HEIGHT,
            data=depth.astype(np.float32),
            layout=GL.GL_DEPTH_COMPONENT,
        )
    scene.pack.files["/world0/probe.vsh"] = scene.pack.files["/world0/deferred.vsh"]
    scene.pack.files["/world0/probe.fsh"] = """#version 400 compatibility
in vec2 uv;
layout(location = 0) out vec3 result;
uniform mat4 gbufferProjectionInverse;
#include "/lib/vpdh/reprojection.glsl"
void main() {
    float depth = vpdh_equivalentDepth(1.0);
    vec4 view = gbufferProjectionInverse * vec4(0.0, 0.0, depth * 2.0 - 1.0, 1.0);
    result = vec3(-view.z / view.w);
}
"""
    target: int = texture(fmt=GL.GL_RGBA32F, w=WIDTH, h=HEIGHT)
    scene.draw(
        program="probe",
        targets=[0],
        depth=None,
        mesh=scene.quad,
        projection=np.eye(4),
        targets_override=[target],
    )
    error: np.ndarray = np.abs(scene.read(t=target)[..., 0] / distance - 1).max()
    print(
        f"Reprojected LOD distance: largest error {error * 100:.2f} % "
        f"up to {LOD_FAR:.0f} blocks"
    )
    return error < 0.02


def main() -> int:
    """Run all checks.

    Returns:
        0 if everything passed, else 1.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "patched"):
        parser.add_argument(name, type=Path)
    options: argparse.Namespace = parser.parse_args()
    create_context()
    results: list[bool] = [
        check_neutral(original=options.original, patched=options.patched),
        check_buffers(original=options.original, patched=options.patched),
        check_shadow(archive=options.patched),
        check_entity_shadow(archive=options.patched),
        check_rewrites(archive=options.patched),
        check_lod_light(archive=options.patched),
        check_light_schedule(archive=options.patched),
        check_sky(archive=options.patched),
        check_exposure(archive=options.patched),
        check_focus(archive=options.patched),
        check_copies(archive=options.patched),
        check_reprojection(archive=options.patched),
    ]
    print("All checks passed" if all(results) else "SOME CHECKS FAILED")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
