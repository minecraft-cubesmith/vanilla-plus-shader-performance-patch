"""Load shader pack programs the way Iris does, as far as a compiler test needs.

Iris rewrites shaders before it compiles them. This module emulates the documented
parts of that: include resolution, option overrides, standard macros and the names
that Iris declares in Distant Horizons programs.
"""

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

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
    """

    name: str
    distant_horizons: bool = True
    textures: bool = True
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
            prelude += (
                DH_VERTEX_PRELUDE if name.endswith(".vsh") else DH_FRAGMENT_PRELUDE
            )

        version: re.Match[str] | None = re.search(
            pattern=r"^[ \t]*#version[^\n]*\n", string=text, flags=re.MULTILINE
        )
        if version is None:
            raise ValueError(f"{name}: no #version directive")
        return (
            f"{version.group(0)}{prelude}"
            + re.sub(r"^[ \t]*#version[^\n]*\n", "", text, flags=re.MULTILINE)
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
