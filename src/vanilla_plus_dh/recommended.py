"""Recommended settings that a normal run starts with.

Options of this project get their value in the GLSL modules. Options that belong to
Vanilla Plus must not be edited in its files, so they go into the settings file that
Iris reads next to the archive.
"""

import re
from dataclasses import dataclass, replace

from vanilla_plus_dh.edits import Edit, NewFile
from vanilla_plus_dh.errors import EditError


@dataclass(frozen=True, kw_only=True)
class RecommendedSettings:
    """Values for one shader release.

    Attributes:
        patch_options: Options of this project, where a boolean is on or off.
        pack_options: Options of the original pack, as Iris writes them.
    """

    patch_options: dict[str, bool | str]
    pack_options: dict[str, str]


V3_3: RecommendedSettings = RecommendedSettings(
    patch_options={
        "VPDH_UPSCALER": "2",
        "VPDH_RENDER_SCALE": "70",
        "VPDH_HALF_CLOUDS": True,
        "VPDH_CLOUD_MAP": True,
        "VPDH_HALF_REFLECTIONS": True,
        "VPDH_REFLECTION_FRAMES": "2",
        "VPDH_REFLECTION_STEPS": "12",
        "VPDH_SKIP_CAVE_SHADOWS": True,
        "VPDH_LOD_FACES": True,
        "VPDH_LIGHT_CACHE": True,
    },
    pack_options={
        "DoFToggle": "true",
        "bloomEnabled": "false",
        "cloudVolumeAlt": "200",
        "colorPreset": "2",
        "customWaterColor": "true",
        "customWaterNormals": "true",
        "fogEnabled": "false",
        "fogFalloff": "0.3",
        "fogStart": "0.9",
        "reflectionsEnabled": "true",
        "ssaoEnabled": "true",
    },
)


def _set_option(text: str, option: str, value: bool | str) -> tuple[str, int]:
    """Change the default of an option in a GLSL module.

    Args:
        text: Source of the module.
        option: Name of the option.
        value: Whether a switch is on, or the value of a list.

    Returns:
        The new source and the number of definitions that were found.
    """
    if isinstance(value, bool):
        return re.subn(
            pattern=rf"^(?://)?#define {option}$",
            repl=f"{'' if value else '//'}#define {option}",
            string=text,
            flags=re.MULTILINE,
        )
    # The value has to be one that the settings screen offers.
    return re.subn(
        pattern=rf"^(#define {option} )\S+(\s*//\[(?:.* )?{re.escape(value)}[ \]])",
        repl=rf"\g<1>{value}\g<2>",
        string=text,
        flags=re.MULTILINE,
    )


def apply_defaults(
    edits: tuple[Edit, ...], settings: RecommendedSettings
) -> tuple[Edit, ...]:
    """Give the options of this project their recommended defaults.

    Args:
        edits: Edits that create the modules with the options.
        settings: Values to use.

    Returns:
        The same edits with new defaults.

    Raises:
        EditError: If an option is not defined exactly once.
    """
    result: list[Edit] = list(edits)
    for option, value in settings.patch_options.items():
        total: int = 0
        for index, edit in enumerate(result):
            if isinstance(edit, NewFile) and edit.path.startswith("shaders/lib/vpdh/"):
                text, found = _set_option(
                    text=edit.content, option=option, value=value
                )
                total += found
                result[index] = replace(edit, content=text)
        if total != 1:
            raise EditError(f"Option {option} was found {total} times")
    return tuple(result)


def settings_file(settings: RecommendedSettings) -> str:
    """Write the options of the original pack the way Iris does.

    Args:
        settings: Values to use.

    Returns:
        Content of the file.
    """
    lines: list[str] = [
        "# Shader settings, written by vanilla-plus-dh-patcher. Iris keeps this file."
    ]
    lines.extend(f"{name}={value}" for name, value in settings.pack_options.items())
    return "\n".join(lines) + "\n"
