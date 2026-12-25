"""Compile a pack in the strict form that Iris uses before it generates SPIR-V.

Usage: python tools/check_core.py PATCHED.zip

For Vulkan, Iris turns each program into GLSL 4.5 core: built-in inputs become normal
ones, plain uniforms move into a shared block, and all resources get explicit numbers.
This tool does the same in a simplified way and compiles the result with the core
profile of an OpenGL driver. It finds code that depends on the compatibility profile
and declarations that disagree between stages. It does NOT produce SPIR-V and does not
use a Vulkan driver.
"""

import argparse
import re
import sys
from pathlib import Path

from check_equivalence import preprocess
from check_glsl import environments
from gl_context import build_program, create_context
from OpenGL import GL
from shader_pack import ShaderPack

VALUE_TYPE: str = r"(?:float|int|uint|bool|[iu]?vec[234]|mat[234](?:x[234])?)"
COLUMNS: dict[str, int] = {"mat2x3": 2, "mat3": 3, "mat3x3": 3, "mat4x3": 4, "mat4": 4}
VERTEX_INPUTS: str = """
layout(location = 0) in vec4 iris_Vertex;
layout(location = 1) in vec3 iris_Normal;
layout(location = 2) in vec4 iris_Color;
layout(location = 3) in vec4 iris_MultiTexCoord0;
layout(location = 4) in vec4 iris_MultiTexCoord1;
layout(location = 5) in vec4 iris_MultiTexCoord2;
"""


def lower(vertex: str, fragment: str) -> tuple[str, str]:
    """Rewrite both stages of a program for the core profile.

    Args:
        vertex: Preprocessed vertex shader.
        fragment: Preprocessed fragment shader.

    Returns:
        Both stages as GLSL 4.5 core.

    Raises:
        ValueError: If the stages declare a uniform with different types.
    """
    uniforms: dict[str, str] = {
        "iris_ModelViewMatrix": "mat4",
        "iris_ProjectionMatrix": "mat4",
        "iris_NormalMatrix": "mat3",
    }
    samplers: dict[str, int] = {}
    varyings: dict[str, int] = {}
    next_location: int = 0

    def take_uniform(match: re.Match[str]) -> str:
        """Move plain uniforms to the block."""
        kind: str = match.group(1)
        for name in (part.strip() for part in match.group(2).split(",")):
            if uniforms.setdefault(name, kind) != kind:
                raise ValueError(f"uniform {name} has two types")
        return ""

    def bind_sampler(match: re.Match[str]) -> str:
        """Give a sampler a binding."""
        result: str = ""
        for name in (part.strip() for part in match.group(2).split(",")):
            binding: int = samplers.setdefault(name, len(samplers))
            result += f"layout(binding = {binding}) uniform {match.group(1)} {name};\n"
        return result

    def locate(match: re.Match[str]) -> str:
        """Give a varying the same location in both stages."""
        nonlocal next_location
        name: str = match.group(4)
        if name not in varyings:
            varyings[name] = next_location
            next_location += COLUMNS.get(match.group(3), 1)
        return f"layout(location = {varyings[name]}) {match.group(0).strip()}"

    stages: list[str] = []
    for source, direction in ((vertex, "out"), (fragment, "in")):
        text: str = re.sub(r"gl_TextureMatrix\s*\[\s*\d\s*\]", "mat4(1.0)", source)
        text = re.sub(
            r"\bgl_(Vertex|Normal|Color|MultiTexCoord\d|(?:ModelView|Projection|Normal)"
            r"Matrix)\b",
            r"iris_\1",
            text,
        )
        text = re.sub(r"\battribute\b", "in", text)
        text = re.sub(rf"\buniform\s+({VALUE_TYPE})\s+([\w\s,]+);", take_uniform, text)
        text = re.sub(r"\buniform\s+(sampler\w+)\s+([\w\s,]+);", bind_sampler, text)
        text = re.sub(
            rf"^[ \t]*(flat\s+)?({direction})\s+({VALUE_TYPE})\s+(\w+)\s*;",
            locate,
            text,
            flags=re.MULTILINE,
        )
        stages.append(text)

    members: str = " ".join(
        f"{kind} {name};" for name, kind in sorted(uniforms.items())
    )
    header: str = (
        "#version 450 core\n"
        f"layout(std140, binding = 0) uniform iris_Frame {{ {members} }};\n"
    )
    return header + VERTEX_INPUTS + stages[0], header + stages[1]


def main() -> int:
    """Compile all programs with DH enabled.

    Returns:
        1 if a program failed, else 0.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    options: argparse.Namespace = parser.parse_args()
    print(f"Driver: {create_context(core=True)}")
    pack: ShaderPack = ShaderPack(archive=options.pack)
    total: int = 0
    failed: int = 0
    for environment in environments():
        if not environment.distant_horizons:
            continue
        for program in pack.programs():
            total += 1
            stages: list[str] = [
                preprocess(
                    source=pack.source(name=f"{program}{s}", environment=environment)
                )
                for s in (".vsh", ".fsh")
            ]
            try:
                vertex, fragment = lower(vertex=stages[0], fragment=stages[1])
                handle, log = build_program(vertex=vertex, fragment=fragment)
            except ValueError as error:
                handle, log = 0, str(error)
            if handle:
                GL.glDeleteProgram(handle)
                continue
            failed += 1
            if failed <= 5:
                print(f"FAILED {program} [{environment.name}]\n{log[:600]}")
    print(f"{total - failed} of {total} programs compile as GLSL 4.5 core")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
