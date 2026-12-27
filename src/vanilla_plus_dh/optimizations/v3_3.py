"""Performance options for Vanilla Plus Shader 3.3.

The code of every option is always part of the patched archive, so that players can
switch it in the game. ``recommended.py`` has the values that a normal run starts with.
``docs/performance-analysis.md`` holds the reasoning, the tests and the candidates that
were rejected.
"""

from importlib import resources

from vanilla_plus_dh.edits import Edit, Insertion, NewFile, Position
from vanilla_plus_dh.errors import EditError
from vanilla_plus_dh.optimizations import Optimization, upscaling_v3_3

OPTIMIZATIONS: tuple[Optimization, ...] = (
    Optimization(
        identifier="skip-copy-passes",
        summary="Skip full-screen passes that only copy the image",
        option="VPDH_OPT_SKIP_COPIES",
    ),
    Optimization(
        identifier="shadow-color-early-out",
        summary="Skip coloured-shadow lookups where no coloured shadow exists",
        option="VPDH_OPT_SHADOW_COLOR",
    ),
    Optimization(
        identifier="skip-unused-sky",
        summary="Do not render the reflected sky while reflections are off",
        option="VPDH_OPT_SKY_CAPTURE",
    ),
    Optimization(
        identifier="limit-exposure-passes",
        summary="Calculate exposure only for pixels that are read later",
        option="VPDH_OPT_EXPOSURE",
    ),
    Optimization(
        identifier="small-exposure-passes",
        summary="Draw the exposure passes only where a later pass reads them",
        option="VPDH_OPT_EXPOSURE_AREA",
    ),
    Optimization(
        identifier="upscaling-texture-reads",
        summary="Gather depths for temporal upscaling and read the exposure once",
        option="VPDH_OPT_TAAU",
    ),
    Optimization(
        identifier="cloud-texture-reads",
        summary="Skip repeated cloud reads and light steps outside of the clouds",
        option="VPDH_OPT_CLOUD_READS",
    ),
    Optimization(
        identifier="water-texture-reads",
        summary="Gather the noise of the water waves instead of reading texels",
        option="VPDH_OPT_WATER_READS",
    ),
    Optimization(
        identifier="skip-unused-work",
        summary="Skip invisible stars and lighting data that nothing reads",
        option="VPDH_OPT_UNUSED_WORK",
    ),
    Optimization(
        identifier="skip-small-blur",
        summary="Skip depth of field where it blurs by less than half a pixel",
        option="VPDH_OPT_SMALL_BLUR",
    ),
    Optimization(
        identifier="fast-depth-of-field",
        summary="Take 4 to 32 larger samples for depth of field instead of 30 to 60",
        option="VPDH_FAST_DOF",
    ),
)

_MODULE: str = "optimizations.glsl"
_INCLUDE: str = f'#include "/lib/vpdh/{_MODULE}"'

_PASSES: str = """
program.world0/deferred.enabled=ssaoEnabled || !VPDH_OPT_SKIP_COPIES
program.world1/deferred.enabled=ssaoEnabled || !VPDH_OPT_SKIP_COPIES
program.world-1/deferred.enabled=ssaoEnabled || !VPDH_OPT_SKIP_COPIES
program.world0/composite2.enabled=godraysEnabled || !VPDH_OPT_SKIP_COPIES
"""

# The passes for exposure use a corner of the screen. Each scale is a little larger than
# what the next one reads. Bloom needs all of the first pass, Two-Step Bloom the last.
_EXPOSURE_AREA: str = """
#ifdef VPDH_OPT_EXPOSURE_AREA
#ifndef bloomEnabled
scale.composite12=0.27
#endif
scale.composite13=0.14
#if !defined bloomEnabled || !defined VPDH_FAST_BLOOM
scale.composite14=0.03
#endif
#endif
"""

_SHADOW_COLOR: str = """
#ifdef VPDH_OPT_SHADOW_COLOR
if (all(greaterThanEqual(OcclusionSamples_T, OcclusionSamples))) {
    vec2 blend = fract(uv.xy * float(shadowMapResolution) - 0.5);
    vec2 rows = mix(OcclusionSamples.xz, OcclusionSamples.yw, blend.x);
    return vec3(mix(rows.x, rows.y, blend.y));
}
#endif
"""

# Where solid blocks stop all light, the colour of translucent ones does not matter. Do
# not judge by the first shadow map alone: Shadow Pause draws entities only into the
# second one.
_SHADOW_LIT: str = """
#ifdef VPDH_OPT_SHADOW_COLOR
if (all(equal(textureGather(shadowtex1, uv.xy, uv.z), vec4(0.0)))) return vec3(0.0);
#endif
"""

# Iris reads this texture without filtering, and the four samples are only a fraction of
# a texel apart. They can only differ next to the border of a texel.
_CLOUD_READS: str = """
#if defined VPDH_OPT_CLOUD_READS && cloudVolumeRounding >= 4
vec2 vpdhInside = fract(pos * vec2(textureSize(tex, 0)));
if (all(lessThan(vpdhInside, vec2(0.999 - 1.0 / float(cloudVolumeRounding))))) {
    return textureLod(tex, pos, 0.0).a;
}
#endif
"""

# The light ray is straight, so it never comes back once it has left the clouds.
_CLOUD_LIGHT_EXIT: str = """
#ifdef VPDH_OPT_CLOUD_READS
if (dir.y > 0.0 && pos.y > cloudVolMaxY) break;
#endif
"""

_WATER_OPTIONS: str = f"""
{_INCLUDE}
#ifdef VPDH_OPT_WATER_READS
// Same result as four texel reads per call, for the 256x256 noise texture.
vec2 vpdh_waveNoise(sampler2D tex, vec2 position) {{
    position *= 256.0;
    vec2 corner = vec2(ivec2(floor(position)) & 255);
    vec4 red = textureGather(tex, (corner + 1.0) / 256.0, 0);
    vec4 green = textureGather(tex, (corner + 1.0) / 256.0, 1);
    vec2 part = cubeSmooth(fract(position));
    vec2 low = mix(vec2(red.w, green.w), vec2(red.z, green.z), part.x);
    vec2 high = mix(vec2(red.x, green.x), vec2(red.y, green.y), part.x);
    return mix(low, high, part.y);
}}
#endif
"""

_WATER_REDIRECT: str = """
#ifdef VPDH_OPT_WATER_READS
#define waveNoiseCubic vpdh_waveNoise
#endif
"""

_STARS: str = """
#ifdef VPDH_OPT_UNUSED_WORK
if (daytime.w <= 0.0 || wetness >= 1.0) return vec3(0.0);
#endif
"""

_STAR_PRODUCT: str = """
#ifdef VPDH_OPT_UNUSED_WORK
if (star <= 0.25) return vec3(0.0);
#endif
"""

# In the Overworld only reflections read this buffer before it is overwritten.
_LIGHT_DATA: str = """
#if defined VPDH_OPT_UNUSED_WORK && !defined DIM && !defined reflectionsEnabled
#define packReflectionAux(light, albedo) vec4(0.0)
#endif
"""

# The settings of the pack are not loaded yet at this point.
_BLOOM_PASS_OUTPUT: str = f"""
{_INCLUDE}
#if defined VPDH_FAST_BLOOM && pass == 1
#define VPDH_BLOOM_PASS
/* RENDERTARGETS: 6,14 */
layout(location = 1) out vec3 vpdhBloom;
#endif
"""

_LIGHT_CACHE_PROPERTIES: str = """
size.buffer.colortex15=16 109
program.world0/prepare2.enabled=VPDH_LIGHT_CACHE
"""

_LIGHT_CACHE_PASS: str = """#version 400 compatibility
#include "/lib/vpdh/light_cache_pass.glsl"
"""

_LIGHT_CACHE_READ: str = f"""
{_INCLUDE}
#if defined VPDH_LIGHT_CACHE && !defined DIM
#include "/lib/vpdh/light_cache.glsl"
#endif
"""

_BLOOM_PASS_MODULE: str = """
#ifdef VPDH_BLOOM_PASS
uniform sampler2D colortex5;
#include "/lib/util/bicubic.glsl"
#include "/lib/vpdh/bloom_combine.glsl"
#endif
"""

_BLOOM_PASS_MAIN: str = """
#ifdef VPDH_BLOOM_PASS
#ifdef bloomEnabled
vpdhBloom = vpdh_combineBloom();
#else
vpdhBloom = vec3(0.0);
#endif
#endif
"""

_BLOOM_READ: str = f"""
{_INCLUDE}
#if defined VPDH_FAST_BLOOM && defined bloomEnabled
#include "/lib/vpdh/bloom_combine.glsl"
#endif
"""

_SKY: str = """
#if defined VPDH_OPT_SKY_CAPTURE && !defined reflectionsEnabled
if (uv.y >= 0.5) {
    skyCapture = vec3(0.0);
    return;
}
#endif
"""

_CLOUDS: str = f"""
{_INCLUDE}
#if VPDH_CLOUD_LIGHT_STEPS < 5
float vpdh_cloudLight(vec3 position, uint steps, vec3 direction) {{
    return cloudVolumeLightOD(position, uint(VPDH_CLOUD_LIGHT_STEPS), direction);
}}
#define cloudVolumeLightOD vpdh_cloudLight
#endif
"""

# Each level reads the quarter of the previous one that holds its data.
_EXPOSURE: str = """
#ifdef VPDH_OPT_EXPOSURE
if (any(greaterThan(gl_FragCoord.xy, viewSize * {limit} + 4.0))) return 0.0;
#endif
"""

# Only bloom reads smaller copies of the image.
_NO_MIPMAPS: str = f"""{_INCLUDE}
#if defined bloomEnabled || !defined VPDH_OPT_EXPOSURE_AREA"""

_BLOOM: str = """
#ifdef VPDH_OPT_EXPOSURE
if (uv.x > 0.52 || uv.y > 0.38) return vec3(0.0);
#endif
"""

# The pass runs the pack's own cloud code by including its main composite program.
_CLOUD_PASS_PROPERTIES: str = """
size.buffer.colortex12=0.5 0.5
size.buffer.colortex13=0.5 0.5
texture.deferred.colortex8=minecraft:textures/environment/clouds.png
program.world0/deferred1.enabled=VPDH_HALF_CLOUDS && cloudVolumeEnabled
"""

# Iris uses the last RENDERTARGETS comment, so this one comes after the included
# program and replaces the one in there.
_CLOUD_PASS_PROGRAM: str = """#define VPDH_CLOUD_PASS
#include "/world0/composite1.fsh"
/* RENDERTARGETS: 12,13 */
"""

_CLOUD_PASS_OUTPUTS: str = f"""
{_INCLUDE}
#ifdef VPDH_CLOUD_PASS
layout(location = 0) out vec4 vpdhCloudColor;
layout(location = 1) out vec2 vpdhCloudDistances;
vec3 sceneColor;
vec3 godrayMask;
#elif defined VPDH_TRACE_PASS
layout(location = 0) out vec4 vpdhRay;
vec3 sceneColor;
vec3 godrayMask;
#elif defined VPDH_CLOUD_MAP_PASS
layout(location = 0) out vec4 vpdhMapTexel;
vec3 sceneColor;
vec3 godrayMask;
#else
"""

_CLOUD_MAP_PROPERTIES: str = """
#if defined VPDH_CLOUD_MAP && !defined reflectionCaptureEnabled
size.buffer.colortex10=514 2560
program.world0/prepare3.enabled=cloudVolumeEnabled
#else
program.world0/prepare3.enabled=false
#endif
"""

_CLOUD_MAP_PROGRAM: str = """#define VPDH_CLOUD_MAP_PASS
#include "/world0/composite1.fsh"
/* RENDERTARGETS: 10 */
"""

_TRACE_PROPERTIES: str = """
#if defined VPDH_HALF_REFLECTIONS && !defined reflectionCaptureEnabled
size.buffer.colortex9=0.5 0.5
program.world0/composite.enabled=reflectionsEnabled && screenspaceReflectionsEnabled
#endif
"""

# The slot of this program is the only one between water and the main pass. This comes
# before the version directive, because the included program has its own.
_TRACE_BEGIN: str = f"""
{_INCLUDE}
#include "/settings.glsl"
#if defined VPDH_HALF_REFLECTIONS && !defined reflectionCaptureEnabled
#define VPDH_TRACE_PASS
#include "/world0/composite1.fsh"
/* RENDERTARGETS: 9 */
/*
    const bool colortex9Clear = false;
*/
#else
"""

_TRACE_VERTEX_BEGIN: str = f"""
{_INCLUDE}
#include "/settings.glsl"
#if defined VPDH_HALF_REFLECTIONS && !defined reflectionCaptureEnabled
#include "/world0/composite1.vsh"
#else
"""

_CLOUD_MAP_EXIT: str = """
#ifdef VPDH_TRACE_PASS
#if defined reflectionsEnabled && defined screenspaceReflectionsEnabled
vpdhRay = vpdh_traceWater();
#else
vpdhRay = vec4(0.0);
#endif
return;
#endif
#ifdef VPDH_CLOUD_MAP_PASS
#ifdef cloudVolumeEnabled
vpdhMapTexel = vpdh_drawMap();
#else
vpdhMapTexel = vec4(0.0);
#endif
return;
#endif
"""

_CLOUD_PASS_MODULE: str = """
#if defined VPDH_HALF_REFLECTIONS && !defined reflectionCaptureEnabled \
&& defined reflectionsEnabled && defined screenspaceReflectionsEnabled
#include "/lib/vpdh/reflection_trace.glsl"
#endif
#if defined cloudVolumeEnabled \\
&& ((defined VPDH_CLOUD_MAP && !defined reflectionCaptureEnabled) \\
|| defined VPDH_CLOUD_MAP_PASS)
#include "/lib/vpdh/clouds_map.glsl"
#endif
#if defined VPDH_OPT_CLOUD_READS && defined cloudVolumeEnabled \\
&& !defined VPDH_CLOUD_MAP_PASS
#include "/lib/vpdh/clouds_skip.glsl"
#endif
#if defined VPDH_CLOUD_PASS || (defined VPDH_HALF_CLOUDS && defined cloudVolumeEnabled \
&& !defined VPDH_CLOUD_MAP_PASS)
#include "/lib/vpdh/clouds_upscale.glsl"
#endif
#if defined VPDH_CLOUD_PASS && VPDH_CLOUD_INTERVAL > 1
#include "/lib/vpdh/clouds_cache.glsl"
#endif
"""

_CLOUD_PASS_EXIT: str = """
#ifdef VPDH_CLOUD_PASS
vpdhCloudColor = vec4(0.0, 0.0, 0.0, 1.0);
vpdhCloudDistances = vec2(2.0 * far, 0.0);
#ifdef cloudVolumeEnabled
if (vpdh_closeToClouds()) return;
bool vpdhLand = landMask(sceneDepth.y);
float vpdhOwn = vpdh_terrainDistance(scenePos[0], vpdhLand);
#if VPDH_CLOUD_INTERVAL > 1
vec4 vpdhOldColor;
vec2 vpdhOldDistances;
bool vpdhFound = vpdh_findOldClouds(worldDir, vpdhOwn, vpdhOldColor, vpdhOldDistances);
if (vpdhFound && !vpdh_isTileDue()) {
    vpdhCloudColor = vpdhOldColor;
    vpdhCloudDistances = vpdhOldDistances;
    return;
}
#endif
vpdhCloudColor = RSKY_VanillaClouds(worldDir, scenePos[0], ditherBluenoise(),
                                    vpdhLand, skyColor, vpdhCloudDistances.x);
vpdhCloudDistances.y = vpdhOwn;
#if VPDH_CLOUD_INTERVAL > 1
if (vpdhFound) vpdhCloudColor = mix(vpdhCloudColor, vpdhOldColor, vpdh_oldShare());
#endif
#endif
return;
#endif
"""

_SMALL_BLUR: str = """
#ifdef VPDH_OPT_SMALL_BLUR
// All samples would lie within half a pixel of this one. Both axes use the same scale.
if (max(pixelCoC.x, pixelCoC.y) * viewSize.x < 0.5) {
    #ifdef VPDH_FAST_DOF
    // Four reads between pixels keep the slight softness that the samples would give.
    vec2 vpdhCorner = 0.5 * pixelCoC * vec2(1.0, aspectRatio);
    return 0.25 * (textureLod(scene, coord + vpdhCorner, 0).rgb
        + textureLod(scene, coord - vpdhCorner, 0).rgb
        + textureLod(scene, coord + vpdhCorner * vec2(1.0, -1.0), 0).rgb
        + textureLod(scene, coord - vpdhCorner * vec2(1.0, -1.0), 0).rgb);
    #else
    return textureLod(scene, coord, 0).rgb;
    #endif
}
#endif
#ifdef VPDH_FAST_DOF
// The pack takes 30 to 60 samples of images that are already blurred for this. Fewer do
// if each one covers the space up to the next. They lie on a spiral with equal areas,
// 7 % wider so that the blur is as strong as with the samples of the pack.
float vpdhRadius = max(pixelCoC.x, pixelCoC.y) * viewSize.x;
int vpdhSamples = vpdhRadius < 3.0 ? 8 : vpdhRadius < 48.0 ? 16 : 32;
float vpdhSpacing = max(0.5 * viewSize.y / viewSize.x, sqrt(pi / float(vpdhSamples)));
const mat2 vpdhTurn = mat2(-0.737369, 0.675490, -0.675490, -0.737369);
vec2 vpdhDirection = vec2(1.0, 0.0);
vec3 vpdhSum = vec3(0.0);
for (int i = 0; i < vpdhSamples; i++) {
    float share = 1.07 * sqrt((float(i) + 0.5) / float(vpdhSamples));
    vec2 bokeh = share * vpdhDirection * vec2(1.0, aspectRatio);
    vpdhDirection = vpdhTurn * vpdhDirection;
    float depth = screenToViewSpace(texture(depthtex, coord + bokeh * pixelCoC).x);
    vec2 CoC = getCoC(depth, focusDist, aperture, fLength);
    float lod = log2(max(max(CoC.x, CoC.y) * viewSize.x * vpdhSpacing, 1.0));
    lod = min(lod, 5.0);
    vec2 place = coord + bokeh * CoC;
    vec3 color = textureLod(scene, place, lod).rgb;
    #ifdef DoFChromaDispersion
    vec2 chroma = (coord - 0.5) * vec2(anamorphStretch * aspectRatio, 1.0);
    chroma = clamp(normalize(chroma), -1.0, 1.0) * 0.4 * CoC * chromaOffsetScale;
    color.r = textureLod(scene, place + chroma, lod).r;
    color.b = textureLod(scene, place - chroma, lod).b;
    #endif
    vpdhSum += color;
}
return vpdhSum / float(vpdhSamples);
#endif
"""

_CAVE_SHADOWS: str = """
#if defined VPDH_SKIP_CAVE_SHADOWS && !defined DIM && !defined VPDH_LOD
#ifdef UseLightleakPrevention
// The pack removes direct light up to this value anyway.
bool vpdhCave = lightmapUV.y <= 0.1;
#else
bool vpdhCave = lightmapUV.y <= 0.0;
#endif
if (vpdhCave) {
    diffuse = 0.0;
    shadow = vec3(0.0);
}
#endif
"""

_SCREEN: str = """
screen.VPDH_PERFORMANCE=VPDH_UPSCALER VPDH_RENDER_SCALE <empty> \
VPDH_OPT_SKIP_COPIES VPDH_OPT_SHADOW_COLOR \
VPDH_OPT_SKY_CAPTURE VPDH_OPT_EXPOSURE VPDH_OPT_EXPOSURE_AREA VPDH_OPT_TAAU \
VPDH_OPT_CLOUD_READS VPDH_OPT_WATER_READS VPDH_OPT_UNUSED_WORK VPDH_OPT_SMALL_BLUR \
VPDH_FAST_DOF <empty> VPDH_FAST_BLOOM \
VPDH_HALF_CLOUDS VPDH_CLOUD_INTERVAL VPDH_CLOUD_MAP VPDH_CLOUD_MAP_FRAMES \
VPDH_HALF_REFLECTIONS VPDH_REFLECTION_REUSE VPDH_REFLECTION_FRAMES \
VPDH_SKIP_CAVE_SHADOWS VPDH_CLOUD_LIGHT_STEPS <empty> \
VPDH_LIGHT_CACHE VPDH_LOD_FACES VPDH_LIGHT_SECONDS VPDH_LIGHT_MAX_SECONDS \
VPDH_REFLECTION_STEPS
screen.VPDH_PERFORMANCE.columns=1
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


def build_module(enabled: frozenset[str]) -> str:
    """Build the option file with the requested defaults.

    Args:
        enabled: Identifiers of the optimizations that start switched on.

    Returns:
        GLSL source.

    Raises:
        EditError: If the file does not define a requested option.
    """
    text: str = _read_module(name=_MODULE)
    for optimization in OPTIMIZATIONS:
        if optimization.identifier in enabled:
            disabled: str = f"\n//#define {optimization.option}\n"
            if text.count(disabled) != 1:
                raise EditError(f"{_MODULE}: option {optimization.option} not found")
            text = text.replace(disabled, disabled.replace("//", "", 1))
    return text


def build_edits(enabled: frozenset[str]) -> tuple[Edit, ...]:
    """Build the edits that add all performance options.

    Args:
        enabled: Identifiers of the optimizations that start switched on.

    Returns:
        Edits in the order in which they are applied.
    """
    forward: str = "shaders/program/gbuffer/forward.fsh"
    sky: str = "shaders/program/deferred/skyboxPrep.fsh"
    bloom: str = "shaders/program/post/bloom.fsh"
    downscale: str = "shaders/program/post/exposureDownscale.fsh"
    properties: str = "shaders/shaders.properties"
    composite: str = "shaders/world0/composite1.fsh"
    waves: str = "shaders/lib/atmos/waterWaves.glsl"
    stars: str = "shaders/program/deferred/skyboxApply.fsh"
    exposure_function: str = r"^float getLuminance4x4\("

    return (
        NewFile(
            path=f"shaders/lib/vpdh/{_MODULE}",
            content=build_module(enabled=enabled),
            purpose="Performance options and their defaults",
        ),
        Insertion(
            identifier="opt-passes",
            path=properties,
            position=Position.END,
            payload=_PASSES,
            purpose="Tie SSAO and godray passes to their option",
            comment="#",
        ),
        Insertion(
            identifier="opt-exposure-area",
            path=properties,
            position=Position.END,
            payload=_EXPOSURE_AREA,
            purpose="Smaller exposure passes",
            comment="#",
        ),
        Insertion(
            identifier="opt-screen",
            path=properties,
            position=Position.END,
            payload=_SCREEN,
            purpose="Performance page in the shader settings",
            comment="#",
        ),
        Insertion(
            identifier="opt-forward-options",
            path=forward,
            position=Position.BEFORE,
            anchor=r"^vec3 GetShadowBilinear\(",
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-shadow-color",
            path=forward,
            position=Position.AFTER,
            anchor=r"^[ \t]*vec4 OcclusionSamples_T\s*=\s*textureGather\(",
            payload=_SHADOW_COLOR,
            purpose="Return the plain shadow when all four texels are untinted",
        ),
        Insertion(
            identifier="opt-sky-options",
            path=sky,
            position=Position.BEFORE,
            anchor=r"^void main\(\) \{",
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-sky-capture",
            path=sky,
            position=Position.AFTER,
            anchor=r"^void main\(\) \{",
            payload=_SKY,
            purpose="Skip the sky half that only reflections read",
        ),
        Insertion(
            identifier="opt-cloud-light",
            path="shaders/lib/atmos/clouds.glsl",
            position=Position.END,
            payload=_CLOUDS,
            purpose="Adjustable number of cloud light steps",
        ),
        Insertion(
            identifier="opt-bloom-mipmaps",
            path=bloom,
            position=Position.BEFORE,
            anchor=r"^const bool colortex0MipmapEnabled",
            payload=_NO_MIPMAPS,
            purpose="No smaller copies of the image without bloom",
        ),
        Insertion(
            identifier="opt-bloom-mipmaps-end",
            path=bloom,
            position=Position.AFTER,
            anchor=r"^const bool colortex0MipmapEnabled",
            payload="#endif",
            purpose="No smaller copies of the image without bloom",
        ),
        Insertion(
            identifier="opt-bloom-options",
            path=bloom,
            position=Position.BEFORE,
            anchor=r"^vec3 makeBloomBuffer\(\)",
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-bloom-area",
            path=bloom,
            position=Position.AFTER,
            anchor=r"^vec3 makeBloomBuffer\(\) \{",
            payload=_BLOOM,
            purpose="Skip the area outside of all bloom tiles",
        ),
        Insertion(
            identifier="opt-exposure-first",
            path=bloom,
            position=Position.AFTER,
            anchor=exposure_function,
            payload=_EXPOSURE.format(limit="0.25"),
            purpose="Skip luminance samples that nothing reads",
        ),
        Insertion(
            identifier="opt-exposure-options",
            path=downscale,
            position=Position.BEFORE,
            anchor=exposure_function,
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-exposure-next",
            path=downscale,
            position=Position.AFTER,
            anchor=exposure_function,
            payload=_EXPOSURE.format(limit="(pass == 0 ? 0.125 : 0.015625)"),
            purpose="Skip luminance samples that nothing reads",
        ),
        *(
            NewFile(
                path=f"shaders/lib/vpdh/{name}",
                content=_read_module(name=name),
                purpose=purpose,
            )
            for name, purpose in (
                ("reflection_trace.glsl", "Reflection rays for one of four pixels"),
                ("clouds_map.glsl", "Map of the clouds around the camera"),
                ("clouds_map_layout.glsl", "Layout of the cloud map"),
                ("clouds_map_vertex.glsl", "Picks the part of the map that is due"),
            )
        ),
        NewFile(
            path="shaders/world0/prepare3.vsh",
            content='#include "/lib/vpdh/clouds_map_vertex.glsl"\n',
            purpose="Cloud map pass, vertex stage",
        ),
        NewFile(
            path="shaders/world0/prepare3.fsh",
            content=_CLOUD_MAP_PROGRAM,
            purpose="Cloud map pass, reuses the pack's clouds",
        ),
        Insertion(
            identifier="opt-trace-pass",
            path=properties,
            position=Position.END,
            payload=_TRACE_PROPERTIES,
            purpose="Buffer and switch of the reflection pass",
            comment="#",
        ),
        *(
            Insertion(
                identifier=f"opt-trace-{name}",
                path=f"shaders/world0/composite.{suffix}",
                position=position,
                anchor=anchor,
                payload=payload,
                purpose="Trace reflections while the pass is free",
            )
            for suffix, begin in (("fsh", _TRACE_BEGIN), ("vsh", _TRACE_VERTEX_BEGIN))
            for name, position, anchor, payload in (
                (
                    f"{suffix}-begin",
                    Position.BEFORE,
                    r"^#version ",
                    begin,
                ),
                (f"{suffix}-end", Position.END, "", "#endif"),
            )
        ),
        Insertion(
            identifier="opt-cloud-map-pass",
            path=properties,
            position=Position.END,
            payload=_CLOUD_MAP_PROPERTIES,
            purpose="Buffer and switch of the cloud map",
            comment="#",
        ),
        Insertion(
            identifier="opt-cloud-map-exit",
            path=composite,
            position=Position.AFTER,
            anchor=r"^void main\(\) \{",
            payload=_CLOUD_MAP_EXIT,
            purpose="Draw the cloud map instead of the frame",
        ),
        NewFile(
            path="shaders/lib/vpdh/clouds_skip.glsl",
            content=_read_module(name="clouds_skip.glsl"),
            purpose="Skips pixels that cannot show a cloud",
        ),
        NewFile(
            path="shaders/lib/vpdh/clouds_upscale.glsl",
            content=_read_module(name="clouds_upscale.glsl"),
            purpose="Rebuilds clouds from half resolution",
        ),
        NewFile(
            path="shaders/world0/deferred1.vsh",
            content='#include "/world0/composite1.vsh"\n',
            purpose="Half-resolution cloud pass, vertex stage",
        ),
        NewFile(
            path="shaders/world0/deferred1.fsh",
            content=_CLOUD_PASS_PROGRAM,
            purpose="Half-resolution cloud pass, reuses the pack's clouds",
        ),
        Insertion(
            identifier="opt-cloud-pass",
            path=properties,
            position=Position.END,
            payload=_CLOUD_PASS_PROPERTIES,
            purpose="Buffers and switch of the cloud pass",
            comment="#",
        ),
        Insertion(
            identifier="opt-cloud-outputs",
            path=composite,
            position=Position.BEFORE,
            anchor=r"^/\* RENDERTARGETS: ",
            payload=_CLOUD_PASS_OUTPUTS,
            purpose="Other outputs for the cloud pass",
        ),
        Insertion(
            identifier="opt-cloud-outputs-end",
            path=composite,
            position=Position.AFTER,
            anchor=r"^layout\(location = 1\) out vec3 godrayMask;",
            payload="#endif",
            purpose="End of the output change",
        ),
        Insertion(
            identifier="opt-cloud-exit",
            path=composite,
            position=Position.AFTER,
            anchor=r"^[ \t]*vec3 skyColor\s*=\s*texture\(colortex3\b",
            payload=_CLOUD_PASS_EXIT,
            purpose="Stop the cloud pass after the clouds",
        ),
        Insertion(
            identifier="opt-cloud-module",
            path=composite,
            position=Position.BEFORE,
            anchor=r"^void main\(\) \{",
            payload=_CLOUD_PASS_MODULE,
            purpose="Skip hidden clouds, use half-resolution clouds",
        ),
        Insertion(
            identifier="opt-cave-shadows",
            path=forward,
            position=Position.BEFORE,
            anchor=r"^[ \t]*if \(diffuse > 1e-8\) shadow",
            payload=_CAVE_SHADOWS,
            purpose="No shadow lookup where no sky light arrives",
        ),
        Insertion(
            identifier="opt-shadow-lit",
            path=forward,
            position=Position.AFTER,
            anchor=r"^vec3 GetShadowBilinear\(vec3 uv\) \{",
            payload=_SHADOW_LIT,
            purpose="Read one shadow map instead of two in full shadow",
        ),
        Insertion(
            identifier="opt-cloud-options",
            path="shaders/lib/atmos/clouds.glsl",
            position=Position.BEFORE,
            anchor=r"^float cloudTextureCubic\(",
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-cloud-reads",
            path="shaders/lib/atmos/clouds.glsl",
            position=Position.AFTER,
            anchor=r"^float cloudTextureCubic\(",
            payload=_CLOUD_READS,
            purpose="One read where four would be the same",
        ),
        Insertion(
            identifier="opt-cloud-light-exit",
            path="shaders/lib/atmos/clouds.glsl",
            position=Position.BEFORE,
            anchor=r"^[ \t]*if\(pos\.y > cloudVolMaxY",
            payload=_CLOUD_LIGHT_EXIT,
            purpose="Leave the light loop above the clouds",
        ),
        Insertion(
            identifier="opt-water-reads",
            path=waves,
            position=Position.BEFORE,
            anchor=r"^vec2 waveNoiseCubic\(",
            payload=_WATER_OPTIONS,
            purpose="Noise lookup with gather operations",
        ),
        Insertion(
            identifier="opt-water-redirect",
            path=waves,
            position=Position.BEFORE,
            anchor=r"^float waterWaves\(",
            payload=_WATER_REDIRECT,
            purpose="Use it for the waves",
        ),
        Insertion(
            identifier="opt-star-options",
            path=stars,
            position=Position.BEFORE,
            anchor=r"^vec3 skyStars\(",
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-stars",
            path=stars,
            position=Position.AFTER,
            anchor=r"^vec3 skyStars\(",
            payload=_STARS,
            purpose="No star lookup while stars are invisible",
        ),
        Insertion(
            identifier="opt-star-product",
            path=stars,
            position=Position.AFTER,
            anchor=r"^[ \t]*star\s*\*= noise2D\(uv1\)",
            payload=_STAR_PRODUCT,
            purpose="Stop when the result cannot be a star",
        ),
        Insertion(
            identifier="opt-blur-options",
            path="shaders/program/post/lens0.fsh",
            position=Position.BEFORE,
            anchor=r"^float screenToViewSpace\(",
            payload=_INCLUDE,
            purpose="Load the performance options",
        ),
        Insertion(
            identifier="opt-small-blur",
            path="shaders/program/post/lens0.fsh",
            position=Position.AFTER,
            anchor=r"^[ \t]*vec2 pixelCoC\s*=",
            payload=_SMALL_BLUR,
            purpose="No samples where the blur cannot be seen",
        ),
        Insertion(
            identifier="opt-light-data",
            path=forward,
            position=Position.BEFORE,
            anchor=r"^void main\(\) \{",
            payload=_LIGHT_DATA,
            purpose="Do not encode data that nothing reads",
        ),
        NewFile(
            path="shaders/lib/vpdh/bloom_combine.glsl",
            content=_read_module(name="bloom_combine.glsl"),
            purpose="Combines wide bloom at a quarter of the resolution",
        ),
        Insertion(
            identifier="opt-bloom-output",
            path=downscale,
            position=Position.AFTER,
            anchor=r"^layout\(location = 0\) out float exposureImage;",
            payload=_BLOOM_PASS_OUTPUT,
            purpose="Second output for combined bloom",
        ),
        Insertion(
            identifier="opt-bloom-module",
            path=downscale,
            position=Position.BEFORE,
            anchor=r"^void main\(\) \{",
            payload=_BLOOM_PASS_MODULE,
            purpose="Load the code that combines bloom",
        ),
        Insertion(
            identifier="opt-bloom-main",
            path=downscale,
            position=Position.AFTER,
            anchor=r"^void main\(\) \{",
            payload=_BLOOM_PASS_MAIN,
            purpose="Combine the wide bloom images",
        ),
        Insertion(
            identifier="opt-bloom-read",
            path="shaders/program/grade/grading.fsh",
            position=Position.BEFORE,
            anchor=r"^void main\(\) \{",
            payload=_BLOOM_READ,
            purpose="Read the combined bloom",
        ),
        NewFile(
            path="shaders/lib/vpdh/light_cache.glsl",
            content=_read_module(name="light_cache.glsl"),
            purpose="Reads the light colours of the frame",
        ),
        NewFile(
            path="shaders/lib/vpdh/light_cache_pass.glsl",
            content=_read_module(name="light_cache_pass.glsl"),
            purpose="Stores the light colours of the frame",
        ),
        NewFile(
            path="shaders/world0/prepare2.vsh",
            content='#include "/world0/composite1.vsh"\n',
            purpose="Light colour pass, runs the pack's own palette",
        ),
        NewFile(
            path="shaders/world0/prepare2.fsh",
            content=_LIGHT_CACHE_PASS,
            purpose="Light colour pass, also fills the LOD light table",
        ),
        Insertion(
            identifier="opt-light-cache-pass",
            path=properties,
            position=Position.END,
            payload=_LIGHT_CACHE_PROPERTIES,
            purpose="Buffer and switch of the light colour pass",
            comment="#",
        ),
        Insertion(
            identifier="opt-light-cache",
            path="shaders/program/gbuffer/forward.vsh",
            position=Position.BEFORE,
            anchor=r"^void main\(\) \{",
            payload=_LIGHT_CACHE_READ,
            purpose="Read the light colours in terrain and entity programs",
        ),
        NewFile(
            path="shaders/lib/vpdh/clouds_cache.glsl",
            content=_read_module(name="clouds_cache.glsl"),
            purpose="Reuses clouds of the previous frame",
        ),
        *upscaling_v3_3.build_edits(),
    )
