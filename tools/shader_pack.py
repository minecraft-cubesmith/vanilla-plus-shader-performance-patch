"""Load shader pack programs the way Iris does, as far as a compiler test needs.

Iris rewrites shaders before it compiles them. This module emulates the documented
parts of that: include resolution, option overrides, standard macros and the names
that Iris declares in Distant Horizons programs.
"""

import math
import re
import subprocess
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import numpy as np

STANDARD_MACROS: dict[str, str] = {
    "MC_VERSION": "260401",
    "MC_GL_VERSION": "450",
    "MC_GLSL_VERSION": "450",
    "MC_RENDER_QUALITY": "1.0",
    "MC_SHADOW_QUALITY": "1.0",
    "MC_HAND_DEPTH": "0.125",
    "IS_IRIS": "",
}

# Values from StandardMacros.java of Iris.
DH_BLOCKS: tuple[str, ...] = (
    "UNKNOWN",
    "LEAVES",
    "STONE",
    "WOOD",
    "METAL",
    "DIRT",
    "LAVA",
    "DEEPSLATE",
    "SNOW",
    "SAND",
    "TERRACOTTA",
    "NETHER_STONE",
    "WATER",
    "GRASS",
    "AIR",
    "ILLUMINATED",
)

DH_VERTEX_PRELUDE: str = "uniform int dhMaterialId;\n"
DH_FRAGMENT_PRELUDE: str = """
uniform bool vpdhTestHasTexture;
uniform vec4 vpdhTestTile;
bool dh_hasTexture() { return vpdhTestHasTexture; }
vec4 dh_sampleTexture() { return vpdhTestTile; }
"""

# The LOD texture functions of Iris 1.12.4 for a single tile. FRACT is what Iris applies
# to the block position before it calculates derivatives. DH itself applies nothing.
TILE_VERTEX_PRELUDE: str = """
uniform vec3 vpdhTestCamera;
out vec3 vpdhTestPosition;
flat out vec3 vpdhTestNormal;
"""
TILE_VERTEX_START: str = """
    vpdhTestPosition = gl_Vertex.xyz + vpdhTestCamera;
    vpdhTestNormal = gl_Normal;
"""
TILE_FRAGMENT_PRELUDE: str = """
uniform sampler2D dhBlockAtlas;
in vec3 vpdhTestPosition;
flat in vec3 vpdhTestNormal;
bool dh_hasTexture() { return true; }
vec4 dh_sampleTexture() {
    vec3 pos = FRACT(vpdhTestPosition);
    vec2 faceUv = vpdhTestNormal.y > 0.5 ? pos.xz : vpdhTestNormal.y < -0.5
                ? vec2(pos.x, 1.0 - pos.z) : abs(vpdhTestNormal.x) > 0.5
                ? vec2(pos.z, 1.0 - pos.y) : vec2(pos.x, 1.0 - pos.y);
    vec2 tileScale = 16.0 / vec2(textureSize(dhBlockAtlas, 0));
    return textureGrad(dhBlockAtlas, fract(faceUv) * tileScale,
                       dFdx(faceUv) * tileScale, dFdy(faceUv) * tileScale);
}
"""

_INCLUDE: re.Pattern[str] = re.compile(
    pattern=r'^[ \t]*#include[ \t]+"([^"]+)"[^\n]*$', flags=re.MULTILINE
)


def initialize_outputs(text: str) -> str:
    """Zero vertex outputs that are never written, like Iris does.

    Args:
        text: Expanded vertex shader.

    Returns:
        The source with initializers at the start of ``main``.
    """
    names: list[str] = []

    def declare(match: re.Match[str]) -> str:
        """Add an initializer macro to a declaration that needs one."""
        name: str = match.group(2)
        if len(re.findall(pattern=rf"\b{name}\b", string=text)) != 1:
            return match.group(0)
        names.append(name)
        # The declaration may sit in an #if block, so the macro has to sit there too.
        value: str = f"{name} = {match.group(1)}(0.0);"
        return f"{match.group(0)}\n#define INITIALIZE_{name} {value}"

    result: str = re.sub(
        pattern=r"^[ \t]*out (float|vec[234]) (\w+);",
        repl=declare,
        string=text,
        flags=re.MULTILINE,
    )
    statements: str = "".join(
        f"\n#ifdef INITIALIZE_{name}\nINITIALIZE_{name}\n#endif\n" for name in names
    )
    return result.replace("void main() {", f"void main() {{{statements}", 1)


@dataclass(frozen=True, kw_only=True)
class Environment:
    """Conditions under which programs are compiled.

    Attributes:
        name: Label for reports.
        distant_horizons: Whether DH is installed and enabled.
        textures: Whether Iris offers LOD textures.
        options: Option overrides. Booleans switch a define, strings set a value.
        tiles: Whose LOD texture function to use, "iris" or "dh". Empty for a constant.
    """

    name: str
    distant_horizons: bool = True
    textures: bool = True
    tiles: str = ""
    options: dict[str, bool | str] = field(default_factory=dict)


class ShaderPack:
    """Text files of a shader pack, read from an archive."""

    def __init__(self, archive: Path) -> None:
        """Read the shader files of an archive.

        Args:
            archive: Shader pack ZIP.
        """
        self.files: dict[str, str] = {}
        with zipfile.ZipFile(file=archive) as stream:
            for name in stream.namelist():
                suffix: str = PurePosixPath(name).suffix
                if name.startswith("shaders/") and suffix in (".glsl", ".vsh", ".fsh"):
                    text: str = stream.read(name=name).decode(encoding="utf-8")
                    key: str = name.removeprefix("shaders")
                    self.files[key] = text.replace("\r\n", "\n")

    def programs(self) -> list[str]:
        """List programs that have both a vertex and a fragment stage.

        Returns:
            Paths without a suffix, such as ``/world0/final``.
        """
        return sorted(
            name.removesuffix(".fsh")
            for name in self.files
            if re.match(pattern=r"/world[^/]+/", string=name)
            and name.endswith(".fsh")
            and f"{name.removesuffix('.fsh')}.vsh" in self.files
        )

    def _resolve(self, name: str) -> str:
        """Expand the includes of a file recursively.

        Args:
            name: Path of the file inside ``shaders``.

        Returns:
            The expanded source.
        """

        def expand(match: re.Match[str]) -> str:
            """Return the text of an included file."""
            target: str = match.group(1)
            if not target.startswith("/"):
                target = str(PurePosixPath(name).parent / target)
            return self._resolve(name=target)

        return _INCLUDE.sub(repl=expand, string=self.files[name])

    def source(self, name: str, environment: Environment) -> str:
        """Build the source that is handed to the GLSL compiler.

        Args:
            name: Path of the program file inside ``shaders``.
            environment: Conditions to compile under.

        Returns:
            Complete GLSL source.
        """
        text: str = self._resolve(name=name)
        if name.endswith(".vsh"):
            text = initialize_outputs(text=text)
        for option, value in environment.options.items():
            pattern: str = rf"^([ \t]*)(?://)?[ \t]*#define[ \t]+{option}\b[^\n]*$"
            replacement: str = (
                rf"\1#define {option}"
                if value is True
                else (
                    rf"\1//#define {option}"
                    if value is False
                    else rf"\1#define {option} {value}"
                )
            )
            text = re.sub(
                pattern=pattern, repl=replacement, string=text, flags=re.MULTILINE
            )

        macros: dict[str, str] = dict(STANDARD_MACROS)
        macros.update(
            {f"DH_BLOCK_{block}": str(i) for i, block in enumerate(DH_BLOCKS)}
        )
        if environment.distant_horizons:
            macros["DISTANT_HORIZONS"] = ""
            if environment.textures:
                macros["DISTANT_HORIZONS_TEXTURES"] = ""

        # Iris runs the preprocessor before it looks for the version, so lines above it
        # still count. The compiler wants the version first.
        prelude: str = "".join(
            f"#define {key} {value}\n" for key, value in macros.items()
        )
        if PurePosixPath(name).name.startswith("dh_"):
            vertex: bool = name.endswith(".vsh")
            if not environment.tiles:
                prelude += DH_VERTEX_PRELUDE if vertex else DH_FRAGMENT_PRELUDE
            elif vertex:
                prelude += DH_VERTEX_PRELUDE + TILE_VERTEX_PRELUDE
                # The source also holds the entry points of variants that are not used.
                text = text.replace(
                    "void main() {", f"void main() {{{TILE_VERTEX_START}"
                )
            else:
                prelude += TILE_FRAGMENT_PRELUDE.replace(
                    "FRACT", "fract" if environment.tiles == "iris" else ""
                )

        version: re.Match[str] | None = re.search(
            pattern=r"^[ \t]*#version[^\n]*\n", string=text, flags=re.MULTILINE
        )
        if version is None:
            raise ValueError(f"{name}: no #version directive")
        return f"{version.group(0)}{prelude}" + re.sub(
            r"^[ \t]*#version[^\n]*\n", "", text, flags=re.MULTILINE
        )

    def render_targets(self, name: str) -> list[list[int]]:
        """Find the buffer lists that a program declares.

        A program can declare one list per variant. Iris uses the last active one.

        Args:
            name: Path of the fragment program inside ``shaders``.

        Returns:
            Buffer numbers in output order, for each declaration.
        """
        found: list[str] = re.findall(
            pattern=r"/\*\s*RENDERTARGETS:([^*]*)\*/", string=self._resolve(name=name)
        )
        # Without a comment, a program writes to buffer 0.
        return [[int(part) for part in entry.split(",")] for entry in found or ["0"]]


def upscaling_properties(
    archive: Path, options: Mapping[str, bool | str], edit: str = "up-properties"
) -> dict[str, str]:
    """Preprocess the properties that an edit has added, like Iris does.

    Args:
        archive: Shader pack ZIP.
        options: Option overrides.
        edit: Identifier of the edit. The default belongs to upscaling.

    Returns:
        Active properties of the marked block. Empty for a pack without one.
    """
    with zipfile.ZipFile(file=archive) as stream:
        text: str = stream.read("shaders/shaders.properties").decode()
    block: re.Match[str] | None = re.search(
        rf"END-OF-FILE {edit}\][^\n]*\n(.*?)# \[VPDH:END {edit}",
        text.replace("\r\n", "\n"),
        flags=re.DOTALL,
    )
    if block is None:
        return {}
    macros: dict[str, bool | str] = {
        "VPDH_UPSCALER": "0",
        "VPDH_RENDER_SCALE": "67",
        "bloomEnabled": True,
        **options,
    }
    result: str = subprocess.run(
        ["cpp", "-P", "-undef", "-nostdinc", "-w"]
        + [
            f"-D{name}" if value is True else f"-D{name}={value}"
            for name, value in macros.items()
            if value is not False
        ],
        input=block.group(1),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    pairs: list[list[str]] = [
        line.split("=", 1) for line in result.splitlines() if "=" in line
    ]
    return {key.strip(): value.strip() for key, value in pairs}


def pass_scales(archive: Path, options: Mapping[str, bool | str]) -> dict[str, float]:
    """Read the viewport scale of each pass.

    Args:
        archive: Shader pack ZIP.
        options: Option overrides.

    Returns:
        Scales by program name.
    """
    return {
        key.removeprefix("scale."): float(value)
        for edit in ("up-properties", "opt-exposure-area")
        for key, value in upscaling_properties(
            archive=archive, options=options, edit=edit
        ).items()
        if key.startswith("scale.")
    }


def custom_uniforms(
    archive: Path, options: Mapping[str, bool | str], values: Mapping[str, float]
) -> dict[str, np.ndarray]:
    """Calculate the custom uniforms of the upscaling block.

    Args:
        archive: Shader pack ZIP.
        options: Option overrides.
        values: Uniforms that the expressions use.

    Returns:
        Values by uniform name.
    """
    functions: dict[str, object] = {
        "__builtins__": {},
        "vec2": lambda x, y: np.array([x, y]),
        "frac": lambda x: x - math.floor(x),
    }
    return {
        key.split(".")[-1]: eval(expression, functions, dict(values))  # noqa: S307
        for key, expression in upscaling_properties(
            archive=archive, options=options
        ).items()
        if key.startswith("uniform.")
    }
