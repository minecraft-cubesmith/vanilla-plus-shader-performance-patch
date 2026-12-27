"""Rendering with fewer pixels for Vanilla Plus Shader 3.3.

The scene is drawn into the lower left corner of the screen-sized buffers. All programs
up to the upscaler keep working with screen coordinates from 0 to 1. Three things
change:

* vertices move to the corner after everything else is done,
* texture reads go through macros that convert the coordinates,
* ``viewSize`` and ``pixelSize`` describe the corner.
"""

from importlib import resources

from vanilla_plus_dh.edits import Edit, Insertion, NewFile, Position

# Render scales in percent. The game shows them as a slider.
SCALES: range = range(50, 101)

_ON: str = "#if VPDH_UPSCALER > 0"
_WORLDS: tuple[str, ...] = ("world0", "world1", "world-1")

_CORNER: str = f"""
#endif
{_ON}
vpdh_toCorner({{position}});
#endif
#ifdef taaEnabled
"""
_CORNER_ALONE: str = f"""
{_ON}
vpdh_toCorner({{position}});
#endif
"""
_UNUSED: str = f"""
{_ON}
if (vpdh_isUnused()) return;
#endif
"""
_READS_BEGIN: str = f"""
{_ON}
#define texture(map, screen) textureLod(map, vpdh_place(screen), 0.0)
#endif
"""
_READS_END: str = f"""
{_ON}
#undef texture
#endif
"""
_PIXELS: str = f"""
{_ON}
#define viewSize vpdhRenderSize
#define pixelSize (1.0 / vpdhRenderSize)
#endif
"""
_SHARP_TEXTURES: str = f"""
{_ON} && defined gTEXTURED
vec4 vpdh_sharp(sampler2D map, vec2 place) {{
    return texture(map, place, VPDH_MIP_BIAS);
}}
#define texture(map, place) vpdh_sharp(map, place)
#endif
"""

# Iris reads the centre of the whole buffer, which is somewhere else now.
_FOCUS: str = f"""
{_ON}
float vpdh_centerDepth() {{
    return textureLod(depthtex0, vpdh_place(vec2(0.5)), 0.0).x;
}}
#define centerDepthSmooth vpdh_centerDepth()
#endif
"""

# The original main() only draws the screen, so it runs first and one value is added.
_EXPOSURE_BEGIN: str = """
#include "/lib/vpdh/upscaling.glsl"
#include "/lib/vpdh/optimizations.glsl"
#if VPDH_UPSCALER == 2 && defined VPDH_OPT_TAAU
uniform sampler2D colortex4;
flat out float vpdhHistoryAlpha;
#define main vpdh_originalMain
#endif
"""
_EXPOSURE_END: str = """
#if VPDH_UPSCALER == 2 && defined VPDH_OPT_TAAU
#undef main
void main() {
    vpdh_originalMain();
    vpdhHistoryAlpha = texelFetch(colortex4, ivec2(0), 0).a;
}
#endif
"""

# Whether the pack switched anti-aliasing on has to be known first.
_TEMPORAL_BEGIN: str = """
#include "/settings.glsl"
#include "/lib/vpdh/upscaling.glsl"
#if VPDH_UPSCALER == 1 && !defined VPDH_SMALL_TEMPORAL
#include "/lib/head.glsl"
#include "/lib/vpdh/upscale_fsr.glsl"
#elif VPDH_UPSCALER == 2 && !defined VPDH_SMALL_TEMPORAL
#include "/lib/head.glsl"
#include "/lib/vpdh/optimizations.glsl"
#include "/lib/vpdh/upscale_temporal.glsl"
#else
"""
_TEMPORAL_PIXELS: str = f"""
{_ON}
#define viewWidth vpdhRenderSize.x
#define viewHeight vpdhRenderSize.y
#define texture(map, screen) textureLod(map, vpdh_place(screen), 0.0)
#endif
"""

# The pack sharpens more if Iris renders with a lower quality setting.
_SHARPEN: str = f"""
{_ON}
#if VPDH_RENDER_SCALE < 60
#undef MC_RENDER_QUALITY
#define MC_RENDER_QUALITY 0.5
#elif VPDH_RENDER_SCALE <= 90
#undef MC_RENDER_QUALITY
#define MC_RENDER_QUALITY 0.75
#endif
#endif
"""


def _read_module(name: str) -> str:
    """Read a GLSL module of this project.

    Args:
        name: File name.

    Returns:
        GLSL source.
    """
    return (
        resources.files("vanilla_plus_dh")
        .joinpath("glsl", "lib", "vpdh", name)
        .read_text(encoding="utf-8")
    )


def _scale_macros(scale: int) -> tuple[str, ...]:
    """Define what depends on the render scale.

    Iris truncates the size of viewports. Without the small addition, a product that
    should be a whole number could end up just below it, and one pixel would be missing.

    Args:
        scale: Render scale in percent.

    Returns:
        Lines with macros for ``shaders.properties``.
    """
    factor: float = scale / 100 + (0.00005 if scale < 100 else 0.0)
    # The number of sample positions grows with the size of the gaps to fill.
    phases: int = round(8 * (100 / scale) ** 2)
    return (
        f"#define VPDH_SCALE {factor:.5f}",
        f"#define VPDH_HALF_SCALE {factor / 2:.6f}",
        f"#define VPDH_PHASES {phases}",
    )


def _properties() -> str:
    """Build the additions to ``shaders.properties``.

    ``frac`` is used instead of ``floor`` because the latter exists for two types in
    Iris' expressions.

    Returns:
        Text for the end of the file.
    """
    width: str = (
        "(viewWidth * VPDH_SCALE - frac(viewWidth * VPDH_SCALE + 0.001) + 0.001)"
    )
    height: str = width.replace("viewWidth", "viewHeight")

    def jitter(phases: str, reach: str) -> str:
        """Sample positions of the R2 sequence, spread over ``reach`` pixels."""
        x, y = (
            f"(frac(0.5 + (frameCounter % {phases}) * {step}) - 0.5) * {reach} / {size}"
            for step, size in (("0.754877666", width), ("0.569840291", height))
        )
        return f"uniform.vec2.taaOffset = vec2({x}, {y})"

    lines: list[str] = [_ON]
    for scale in SCALES:
        lines.append(
            f"#{'el' if scale > SCALES[0] else ''}if VPDH_RENDER_SCALE == {scale}"
        )
        lines += _scale_macros(scale=scale)
    lines += [
        "#endif",
        f"uniform.vec2.vpdhRenderSize = vec2({width}, {height})",
        "uniform.vec2.vpdhRenderShare = "
        f"vec2({width} / viewWidth, {height} / viewHeight)",
        *(
            f"scale.{program}=VPDH_SCALE"
            for program in ("prepare1", "deferred", "composite1", "composite2")
        ),
        "size.buffer.colortex12=VPDH_HALF_SCALE VPDH_HALF_SCALE",
        "size.buffer.colortex13=VPDH_HALF_SCALE VPDH_HALF_SCALE",
        "#if defined VPDH_HALF_REFLECTIONS && !defined reflectionCaptureEnabled",
        "size.buffer.colortex9=VPDH_HALF_SCALE VPDH_HALF_SCALE",
        "#endif",
        "#if VPDH_UPSCALER == 1",
        "scale.composite8=VPDH_SCALE",
        # As far as the original offsets reach, but in rendered pixels.
        jitter(phases="8", reach="1.0"),
        "#else",
        jitter(phases="VPDH_PHASES", reach="2.0"),
        "#endif",
        "#endif",
        "#if VPDH_UPSCALER != 1",
        *(f"program.{world}/composite8.enabled=false" for world in _WORLDS),
        "#endif",
    ]
    return "\n".join(lines)


def _insert(
    identifier: str,
    path: str,
    position: Position,
    anchor: str,
    payload: str,
    purpose: str,
) -> Insertion:
    """Create an insertion into a shader file.

    Args:
        identifier: Name without the common prefix.
        path: File inside ``shaders``.
        position: Side of the anchor.
        anchor: Pattern to search for.
        payload: Text to insert.
        purpose: Explanation for the summary.

    Returns:
        The edit.
    """
    return Insertion(
        identifier=f"up-{identifier}",
        path=f"shaders/{path}",
        position=position,
        anchor=anchor,
        payload=payload,
        purpose=purpose,
    )


def _geometry_edits() -> list[Edit]:
    """Build the edits that draw all geometry into the corner.

    Returns:
        Edits for the vertex and fragment programs of the scene.
    """
    main: str = r"^void main\(\) \{"
    after, before = Position.AFTER, Position.BEFORE
    move: str = "Draw into the corner that is upscaled"
    skip: str = "Skip the unused part of the buffers"
    forward: tuple[str, str] = (
        "program/gbuffer/forward",
        "program/gbuffer/DIM/forward",
    )
    edits: list[Edit] = []

    for path, anchor, name in (
        *(
            (f"{f}.vsh", r"^[ \t]*gl_Position\.xy \+= taaOffset", "gl_Position")
            for f in forward
        ),
        (
            "program/gbuffer/line.glsl",
            r"^[ \t]*gl_Position\.xy \+= taaOffset",
            "gl_Position",
        ),
        ("program/gbuffer/overlay.vsh", r"^[ \t]*pos\.xy \+= taaOffset", "pos"),
    ):
        edits.append(
            _insert("corner", path, after, anchor, _CORNER.format(position=name), move)
        )
    for world in ("world0", "world1"):
        edits.append(
            _insert(
                "corner",
                f"{world}/gbuffers_skytextured.vsh",
                after,
                r"^[ \t]*gl_Position = gl_ProjectionMatrix \* gl_Position;",
                _CORNER_ALONE.format(position="gl_Position"),
                move,
            )
        )
        edits.append(
            _insert(
                "unused",
                f"{world}/gbuffers_skytextured.fsh",
                after,
                main,
                _UNUSED,
                skip,
            )
        )
    edits.append(
        _insert(
            "corner",
            "world0/gbuffers_weather.vsh",
            before,
            r"^[ \t]*gl_Position = pos;",
            _CORNER_ALONE.format(position="pos"),
            move,
        )
    )
    for path in (
        *(f"{f}.fsh" for f in forward),
        "program/gbuffer/overlay.fsh",
        "world0/gbuffers_weather.fsh",
    ):
        edits.append(_insert("unused", path, after, main, _UNUSED, skip))
    edits.append(
        _insert(
            "unused",
            "program/gbuffer/line.glsl",
            before,
            r"^[ \t]*vec4 sceneColor\s*= tint;",
            _UNUSED,
            skip,
        )
    )
    for path in forward:
        edits.append(
            _insert(
                "sharp-textures",
                f"{path}.fsh",
                before,
                main,
                _SHARP_TEXTURES,
                "Textures as sharp as in the full resolution",
            )
        )
    return edits


def _screen_edits() -> list[Edit]:
    """Build the edits for programs that read the buffers of the scene.

    Returns:
        Edits for the passes before and after the upscaler.
    """
    main: str = r"^void main\(\) \{"
    after, before, end = Position.AFTER, Position.BEFORE, Position.END
    read: str = "Read the corner of the buffers"
    stop: str = "End of the changed reads"
    edits: list[Edit] = []

    for world in _WORLDS:
        path: str = f"{world}/composite1.fsh"
        edits.append(
            _insert(
                "pixels",
                path,
                after,
                r"^uniform vec2 viewSize, pixelSize;",
                _PIXELS,
                "Sizes of the corner",
            )
        )
        edits.append(_insert("reads", path, before, main, _READS_BEGIN, read))
        if world == "world0":
            sky: str = r"^[ \t]*vec3 skyColor\s*=\s*texture\(colortex3\b"
            edits.append(_insert("sky", path, before, sky, _READS_END, stop))
            edits.append(_insert("sky-end", path, after, sky, _READS_BEGIN, read))

    lens: str = "program/post/lens0.fsh"
    capture: str = "program/deferred/capture.fsh"
    grading: str = "program/grade/grading.fsh"
    temporal: str = "program/post/temporal.fsh"
    for name, path, position, anchor, payload, purpose in (
        (
            "reads",
            "program/deferred/ssao.fsh",
            before,
            r"^vec2 offsetDist\(",
            _READS_BEGIN,
            read,
        ),
        (
            "reads",
            "world0/composite2.fsh",
            before,
            r"^vec3 getGodrays\(",
            _READS_BEGIN,
            read,
        ),
        ("reads", capture, before, r"^[ \t]*vec3 depthSample\s*=", _READS_BEGIN, read),
        (
            "reads-end",
            capture,
            before,
            r"^[ \t]*vec3 scenePos\s*= captureScenePos",
            _READS_END,
            stop,
        ),
        ("focus", lens, before, r"^vec3 getBokehDoF\(", _FOCUS + _READS_BEGIN, read),
        (
            "reads",
            "program/post/lens1.fsh",
            before,
            r"^float ditherBluenoiseStatic\(",
            _READS_BEGIN,
            read,
        ),
        ("rain", grading, before, r"^float gauss9Rain\(", _READS_BEGIN, read),
        ("rain-end", grading, before, r"^vec3 bloomExpand\(", _READS_END, stop),
        (
            "focus",
            grading,
            before,
            r"^void getFocusPlane\(",
            _FOCUS + _READS_BEGIN,
            read,
        ),
        (
            "focus-end",
            grading,
            after,
            r"^[ \t]*if \(stex\(depthtex0\)",
            _READS_END,
            stop,
        ),
        (
            "sharpen",
            "program/grade/final.fsh",
            before,
            r"^[ \t]*if \(MC_RENDER_QUALITY > 0\.9\) \{\r?\n"
            r"[ \t]*sceneImage\s*= textureCAS",
            _SHARPEN,
            "Sharpen more after upscaling",
        ),
        (
            "upscaler",
            temporal,
            before,
            r"^/\* RENDERTARGETS: ",
            _TEMPORAL_BEGIN,
            "Upscale instead",
        ),
        (
            "pixels",
            temporal,
            after,
            r"^uniform float viewHeight;",
            _TEMPORAL_PIXELS,
            read,
        ),
        ("upscaler-end", temporal, end, "", "#endif", "End of the original program"),
    ):
        edits.append(_insert(name, path, position, anchor, payload, purpose))

    for world in _WORLDS:
        vertex: str = f"{world}/composite9.vsh"
        once: str = "Read the exposure once per frame"
        edits.append(
            _insert(
                f"exposure-{world}",
                vertex,
                before,
                r'^#include "/program/deferred/vertexSimple\.vsh"',
                _EXPOSURE_BEGIN,
                once,
            )
        )
        edits.append(
            _insert(f"exposure-end-{world}", vertex, end, "", _EXPOSURE_END, once)
        )
        edits.append(
            NewFile(
                path=f"shaders/{world}/composite8.vsh",
                content=f'#include "/{world}/composite9.vsh"\n',
                purpose="Anti-aliasing before FSR, vertex stage",
            )
        )
        edits.append(
            NewFile(
                path=f"shaders/{world}/composite8.fsh",
                content=(
                    f'#define VPDH_SMALL_TEMPORAL\n#include "/{world}/composite9.fsh"\n'
                ),
                purpose="Anti-aliasing before FSR, reuses the pack's own",
            )
        )
    return edits


def build_edits() -> tuple[Edit, ...]:
    """Build the edits that add both upscalers.

    Returns:
        Edits in the order in which they are applied, after all other edits.
    """
    return (
        *(
            NewFile(
                path=f"shaders/lib/vpdh/{name}",
                content=_read_module(name=name),
                purpose=purpose,
            )
            for name, purpose in (
                ("upscaling.glsl", "Upscaling options and helpers"),
                ("upscale_common.glsl", "Colour range for both upscalers"),
                ("upscale_fsr.glsl", "Upscaling with FSR 1"),
                ("upscale_temporal.glsl", "Temporal upscaling"),
            )
        ),
        Insertion(
            identifier="up-options",
            path="shaders/lib/head.glsl",
            position=Position.END,
            payload='#include "/lib/vpdh/upscaling.glsl"',
            purpose="Load the upscaling options everywhere",
        ),
        Insertion(
            identifier="up-properties",
            path="shaders/shaders.properties",
            position=Position.END,
            payload=_properties(),
            purpose="Viewports, buffers and sample positions of the upscalers",
            comment="#",
        ),
        *_geometry_edits(),
        *_screen_edits(),
    )
