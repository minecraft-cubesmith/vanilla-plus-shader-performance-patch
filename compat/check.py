"""Patch the official shader, compile it and compare it with what Iris provides.

Nothing runs in Minecraft. The check finds edits that no longer fit the shader, programs
that do not compile, and names that Iris no longer has. It cannot find wrong images.
"""

import os
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from run import newest_stable, project_versions, read_url, short_version

CACHE = Path(os.environ.get("COMPAT_CACHE", Path.home() / ".cache/compatibility-check"))
TOOLS = Path(__file__).resolve().parent.parent / "tools"

# What the patch uses from Iris, the way it is written in the classes of Iris. The programs
# dh_terrain and dh_water come from DhTerrain and DhWater, and dhProjectionInverse is made
# from dhProjection.
IRIS_NAMES = (
    "DhTerrain",
    "DhWater",
    "dhShadow.enabled",
    "dhDepthTex0",
    "dhDepthTex1",
    "dhProjection",
    "dhNearPlane",
    "dhFarPlane",
    "dhRenderDistance",
    "dhMaterialId",
    "DISTANT_HORIZONS",
    "DISTANT_HORIZONS_TEXTURES",
    "dh_hasTexture",
    "dh_sampleTexture",
    "DH_BLOCK_",
)


@dataclass
class Result:
    """available is False if another mod does not support the game version yet."""

    passed: bool
    reason: str = ""
    available: bool = True
    versions: dict = field(default_factory=dict)


def fetch(version):
    """Download the main file of a Modrinth version once and return its path."""
    files = version["files"]
    file = next((f for f in files if f["primary"]), files[0])
    path = CACHE / f"{version['id']}-{file['filename']}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(read_url(file["url"]))
    return path


def content_of(archive):
    """Return the bytes of all files in a JAR, without the JARs inside of it."""
    with zipfile.ZipFile(archive) as stream:
        names = [name for name in stream.namelist() if not name.endswith(".jar")]
        return b"\n".join(stream.read(name) for name in names)


def run_tool(*command, source=None):
    """Run a program. Returns what it printed if it failed, else None."""
    environment = {**os.environ, **({"PYTHONPATH": str(source)} if source else {})}
    process = subprocess.run(
        [sys.executable, *map(str, command)],
        capture_output=True,
        text=True,
        env=environment,
    )
    return process.stdout + process.stderr if process.returncode else None


def check_shader(shader, artifact, folder):
    """Patch and compile the shader. Returns the problem, or None."""
    with zipfile.ZipFile(artifact) as stream:
        stream.extractall(folder / "patcher")
    source = next((folder / "patcher").glob("**/vanilla_plus_dh/__main__.py"))
    patched = folder / "patched.zip"
    return (
        run_tool(
            *("-m", "vanilla_plus_dh", "--try-unknown-version"),
            *("--input", shader, "--output", patched),
            source=source.parent.parent,
        )
        or run_tool(TOOLS / "check_glsl.py", patched)
        or run_tool(TOOLS / "check_core.py", patched)
    )


SHADER_RESULTS = {}


def check(state, minecraft, dependency, artifact, folder):
    """Check a shader version with the newest Iris and DH for a game version."""
    versions = {}
    found = {}
    for companion in state["companions"]:
        available = project_versions(companion["slug"], minecraft, "fabric")
        version = newest_stable(available)
        if version is None:
            return Result(False, f"no {companion['name']} for it", available=False)
        versions[companion["name"]] = short_version(version)
        found[companion["name"]] = version

    iris = content_of(fetch(found["Iris"]))
    missing = [name for name in IRIS_NAMES if name.encode() not in iris]
    if missing:
        return Result(False, f"Iris no longer contains {', '.join(missing)}")

    # The result does not depend on the version of Minecraft.
    if dependency["id"] not in SHADER_RESULTS:
        SHADER_RESULTS[dependency["id"]] = check_shader(
            fetch(dependency), artifact, folder
        )
    problem = SHADER_RESULTS[dependency["id"]]
    return Result(problem is None, problem or "", versions=versions)
