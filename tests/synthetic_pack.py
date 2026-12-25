"""A tiny shader pack, written from scratch, with the structure the patch expects.

It shares file names, function names and variable names with Vanilla Plus, because the
patch refers to them, but none of its code. It compiles, so that continuous integration
can check the GLSL of this project without the real shader.
"""

import io
import sys
import tempfile
import zipfile
from pathlib import Path

from vanilla_plus_dh.optimizations import v3_3 as optimizations_v3_3
from vanilla_plus_dh.patcher import PatchRequest, run
from vanilla_plus_dh.patches import VersionPatch, v3_3
from vanilla_plus_dh.validation import SupportedVersion, content_sha256

_HEAD: str = """
#define taaEnabled
#define reflectionsEnabled
#define screenspaceReflectionsEnabled
#define shadowMapResolution 1024
#define shadowFilterIterations 4

float linStep(float x, float a, float b) { return clamp((x - a) / (b - a), 0.0, 1.0); }
vec2 saturate(vec2 x) { return clamp(x, vec2(0.0), vec2(1.0)); }
vec3 saturate(vec3 x) { return clamp(x, vec3(0.0), vec3(1.0)); }

vec2 cubeSmooth(vec2 x) {
    return x * x * (3.0 - 2.0 * x);
}
"""

_COLORSPACE: str = """
vec3 toLinear(vec3 x) { return x * x; }
"""

_ENCODERS: str = """
vec2 encodeNormal(vec3 normal) { return normal.xy * 0.5 + 0.5; }
vec4 encodeRGBE8(vec3 color) { return vec4(color, 1.0); }
float pack2x8(vec2 value) { return dot(value, vec2(0.5)); }
"""

_PALETTE: str = """
#include "/lib/util/colorspace.glsl"
flat out mat4x3 lightColor;

void getColorPalette() { lightColor = mat4x3(1.0); }
"""

_NETHER_PALETTE: str = """
#include "/lib/util/colorspace.glsl"
flat out mat3 colorPalette;

void getColorPalette() { colorPalette = mat3(1.0); }
"""

_TRANSFORMS: str = """
vec3 screenToViewSpace(vec3 screen, mat4 inverseProjection) {
    vec4 view = inverseProjection * vec4(screen * 2.0 - 1.0, 1.0);
    return view.xyz / view.w;
}

vec3 screenToViewSpace(vec3 screen) {
    return screenToViewSpace(screen, gbufferProjectionInverse);
}

vec3 viewToScreenSpace(vec3 view, mat4 projection, const bool jitter) {
    vec4 clip = projection * vec4(view, 1.0);
    return clip.xyz / clip.w * 0.5 + 0.5;
}
"""

_FORWARD: str = """
#ifdef gTRANSLUCENT
/* RENDERTARGETS: 5,1 */
#else
/* RENDERTARGETS: 0,1,2 */
#endif
layout(location = 0) out vec4 sceneColor;
layout(location = 1) out vec4 GData;
#ifndef gTRANSLUCENT
layout(location = 2) out vec4 lightingData;
#endif

#include "/lib/head.glsl"
#include "/lib/util/colorspace.glsl"

in vec2 uv;
in vec4 tint;
in vec3 shadowPosition;
flat in vec3 vertexNormal;
flat in int matID;
in vec2 lightmapUV;
@INPUTS@

uniform sampler2DShadow shadowtex0;
uniform sampler2DShadow shadowtex1;

vec3 GetShadowBilinear(vec3 uv) {
    vec4 OcclusionSamples = textureGather(shadowtex1, uv.xy, 0.5);
    vec4 OcclusionSamples_T = textureGather(shadowtex0, uv.xy, 0.5);
    return vec3(min(OcclusionSamples.x, OcclusionSamples_T.x));
}

vec3 shadowFiltered(vec3 position) {
    vec3 total = vec3(0.0);
    for (uint i = 0; i < shadowFilterIterations; ++i) {
        total += GetShadowBilinear(position);
    }
    return total / float(shadowFilterIterations);
}

void main() {
    sceneColor = tint;
    sceneColor.rgb = toLinear(tint.rgb);
    float diffuse = max(vertexNormal.y, 0.0);
    vec3 shadow = vec3(diffuse);
    if (diffuse > 1e-8) shadow *= shadowFiltered(vec3(0.5));
    sceneColor.rgb *= shadow * float(matID);
    GData = vec4(vertexNormal, 1.0);
    #ifndef gTRANSLUCENT
    lightingData = vec4(0.0);
    #endif
}
"""

_COMPOSITE_VERTEX: str = """#version 400 compatibility
out vec2 uv;

#include "/lib/atmos/colorsDefault.glsl"

void main() {
    gl_Position = vec4(gl_Vertex.xy, 0.0, 1.0);
    uv = gl_Vertex.xy;
    getColorPalette();
}
"""

_FORWARD_VERTEX: str = """
#include "/lib/atmos/colorsDefault.glsl"

void main() {
    gl_Position = gl_Vertex;
    getColorPalette();
}
"""

_COMPOSITE: str = """#version 400 compatibility
/* RENDERTARGETS: 0,2 */
layout(location = 0) out vec3 sceneColor;
layout(location = 1) out vec3 godrayMask;

#define cloudVolumeEnabled

#include "/lib/head.glsl"

in vec2 uv;

uniform sampler2D colortex0;
uniform sampler2D colortex3;
uniform sampler2D depthtex0;
uniform sampler2D depthtex1;
uniform float far, near;
uniform float eyeAltitude;
uniform int frameCounter;
uniform vec3 cameraPosition;
uniform vec2 viewSize;
uniform mat4 gbufferProjectionInverse;

#include "/lib/util/transforms.glsl"
#include "/lib/atmos/project.glsl"

vec3 getFog(vec3 color, float dist) {
    return mix(color, vec3(0.5), clamp(dist / far, 0.0, 1.0));
}

vec3 getWaterFog(vec3 color, float dist) {
    return color * exp(-dist / near);
}

#include "/lib/frag/reflection.glsl"

const vec2 RSKY_Volume_Limits = vec2(100.0, 110.0);
const float cloudVolMidY = 105.0;

bool landMask(float depth) {
    return depth < 1.0;
}

float ditherBluenoise() {
    return 0.5;
}

vec4 RSKY_VanillaClouds(vec3 direction, vec3 position, float dither, bool land,
                        vec3 sky, out float hit) {
    hit = land ? length(position) : far;
    return vec4(sky * dither, max(direction.y, 0.0));
}

void main() {
    vec2 sceneDepth = texture(depthtex0, uv).xx;
    sceneDepth.y = texture(depthtex1, uv).x;
    vec3 position0 = screenToViewSpace(vec3(uv, sceneDepth.x));
    vec3 position1;
    position1 = screenToViewSpace(vec3(uv, sceneDepth.y));
    mat2x3 scenePos = mat2x3(position0, position1);
    vec3 worldDir = normalize(position0);
    vec3 skyColor = texture(colortex3, uv).rgb;
    float cloudDistance;
    godrayMask = RSKY_VanillaClouds(worldDir, scenePos[0], ditherBluenoise(),
                                    landMask(sceneDepth.y), skyColor,
                                    cloudDistance).rgb;
    vec3 hit = screenspaceRT(position0, vec3(0.0, 1.0, 0.0), 0.5);
    sceneColor = getFog(texture(colortex0, hit.xy).rgb, length(position0));
    sceneColor = getWaterFog(sceneColor, distance(position0, position1));
}
"""

_TEMPORAL: str = """
layout(location = 0) out vec3 sceneColor;

in vec2 uv;

uniform sampler2D depthtex1;
uniform mat4 gbufferProjectionInverse;

void main() {
    float @DEPTH@ = texture(depthtex1, uv).x;
    vec4 view = gbufferProjectionInverse * vec4(uv, @DEPTH@, 1.0);
    sceneColor = view.xyz / view.w;
}
"""

_SKY: str = """#version 400 compatibility
layout(location = 0) out vec3 skyCapture;

#include "/lib/head.glsl"

in vec2 uv;

#include "/lib/atmos/clouds.glsl"

void main() {
    skyCapture = vec3(cloudVolumeLightOD(vec3(uv, 0.0), 5, vec3(1.0)));
}
"""

_CLOUDS: str = """
#define cloudVolumeRounding 16

uniform sampler2D colortex8;

const float cloudVolMaxY = 110.0;

float cloudTextureCubic(sampler2D tex, vec2 pos) {
    return texture(tex, pos).a;
}

float cloudVolumeLightOD(vec3 pos, const uint steps, vec3 dir) {
    float sum = 0.0;
    for (uint i = 0; i < steps; ++i, pos += dir) {
        if(pos.y > cloudVolMaxY) continue;
        sum += cloudTextureCubic(colortex8, pos.xz);
    }
    return sum;
}"""

_STARS: str = """#version 400 compatibility
layout(location = 0) out vec3 sceneColor;

#include "/lib/head.glsl"

in vec2 uv;

uniform sampler2D noisetex;
uniform float wetness;
uniform vec4 daytime;

vec3 noise2D(vec2 position) {
    return texture(noisetex, position).xyz;
}

vec3 skyStars(vec3 direction) {
    vec2 uv1 = direction.xz;
    float star = 1.0;
        star *= noise2D(uv1).x;
        star *= noise2D(uv1 + 0.5).x;
    return vec3(max(star - 0.25, 0.0)) * daytime.w * (1.0 - wetness);
}

void main() {
    sceneColor = skyStars(vec3(uv, 1.0));
}
"""

_WAVES: str = """
vec2 waveNoiseCubic(sampler2D tex, vec2 pos) {
    return texture(tex, pos).xy;
}

float waterWaves(vec3 pos) {
    return waveNoiseCubic(noisetex, pos.xz).r;
}
"""

_BICUBIC: str = """
vec4 textureBicubic(sampler2D tex, vec2 coord) {
    return texture(tex, coord);
}
"""

_GRADING: str = """#version 400 compatibility
layout(location = 0) out vec3 sceneImage;

#include "/lib/head.glsl"

in vec2 uv;

uniform sampler2D colortex5;

#include "/lib/util/bicubic.glsl"

vec3 getBloom(vec2 coord) {
    return textureBicubic(colortex5, coord).rgb;
}

void main() {
    sceneImage = getBloom(uv);
}
"""

_BLOOM: str = """#version 400 compatibility
#define pass @PASS@
layout(location = 0) out float exposureImage;

in vec2 uv;

uniform sampler2D colortex0;
uniform vec2 viewSize;

vec3 makeBloomBuffer() {
    return texture(colortex0, uv).rgb;
}

float getLuminance4x4(sampler2D tex) {
    return texelFetch(tex, ivec2(gl_FragCoord.xy), 0).r;
}

void main() {
    exposureImage = getLuminance4x4(colortex0) + makeBloomBuffer().r;
}
"""

_FULL_SCREEN: str = """#version 400 compatibility
out vec2 uv;

void main() {
    gl_Position = vec4(gl_Vertex.xy, 0.0, 1.0);
    uv = gl_Vertex.xy;
}
"""


def synthetic_files() -> dict[str, str]:
    """Build the files of the synthetic pack.

    Returns:
        Text keyed by archive path.
    """
    files: dict[str, str] = {
        "LICENSE": "Synthetic fixture of vanilla-plus-dh-patcher, MIT license.\n",
        "shaders/shaders.properties": (
            "screen=<profile> [ATMOS]\nscreen.ATMOS=fogStart\nclouds=off"
        ),
        "shaders/lang/en_US.lang": "screen.ATMOS=Atmosphere",
        "shaders/lib/head.glsl": _HEAD,
        "shaders/settings.glsl": "#define bloomEnabled\n",
        "shaders/lib/util/colorspace.glsl": _COLORSPACE,
        "shaders/lib/util/encoders.glsl": _ENCODERS,
        "shaders/lib/util/transforms.glsl": _TRANSFORMS,
        "shaders/lib/atmos/project.glsl": "const float projectionScale = 1.0;\n",
        "shaders/lib/atmos/colorsDefault.glsl": _PALETTE,
        "shaders/lib/atmos/colorsEnd.glsl": _PALETTE,
        "shaders/lib/atmos/colorsNether.glsl": _NETHER_PALETTE,
        "shaders/lib/frag/reflection.glsl": (
            "vec3 screenspaceRT(vec3 origin, vec3 direction, float noise) {\n"
            "    return vec3(uv, noise + direction.z + origin.z * 0.0);\n"
            "}\n"
        ),
        "shaders/program/gbuffer/forward.fsh": _FORWARD.replace(
            "@INPUTS@",
            "flat in mat4x3 lightColor;\n"
            "flat in vec3 directColor;\n"
            "#ifdef gTRANSLUCENT\n"
            "in float viewDist;\n"
            "uniform sampler2D noisetex;\n"
            '#include "/lib/atmos/waterWaves.glsl"\n'
            "vec3 waterNormal() {\n"
            "    return vec3(waterWaves(vec3(0.0)), viewDist, 0.0);\n"
            "}\n"
            "#endif",
        ),
        "shaders/program/gbuffer/forward.vsh": _FORWARD_VERTEX,
        "shaders/program/gbuffer/DIM/forward.fsh": _FORWARD.replace(
            "@INPUTS@", "flat in mat3 colorPalette;"
        ),
        "shaders/program/post/temporal.fsh": _TEMPORAL.replace("@DEPTH@", "depth"),
        "shaders/program/post/lens1.fsh": _TEMPORAL.replace("@DEPTH@", "sceneDepth"),
        "shaders/lib/atmos/clouds.glsl": _CLOUDS,
        "shaders/lib/atmos/waterWaves.glsl": _WAVES,
        "shaders/lib/util/bicubic.glsl": _BICUBIC,
        "shaders/program/deferred/skyboxApply.fsh": _STARS,
        "shaders/program/grade/grading.fsh": _GRADING,
        "shaders/world0/prepare1.vsh": _FULL_SCREEN,
        "shaders/world0/composite.fsh": (
            '#version 400 compatibility\n#include "/program/post/bloom.fsh"\n'
        ),
        "shaders/world0/composite.vsh": (
            '#version 400 compatibility\n#include "/lib/head.glsl"\n'
        ),
        "shaders/world0/prepare1.fsh": '#include "/program/deferred/skyboxApply.fsh"\n',
        "shaders/world0/composite15.vsh": _FULL_SCREEN,
        "shaders/world0/composite15.fsh": '#include "/program/grade/grading.fsh"\n',
        "shaders/program/deferred/skyboxPrep.fsh": _SKY,
        "shaders/program/post/bloom.fsh": _BLOOM.replace("@PASS@", "0"),
        "shaders/program/post/exposureDownscale.fsh": _BLOOM.replace("@PASS@", "1"),
        "shaders/world0/prepare.vsh": _FULL_SCREEN,
        "shaders/world0/prepare.fsh": '#include "/program/deferred/skyboxPrep.fsh"\n',
        "shaders/world0/composite12.vsh": _FULL_SCREEN,
        "shaders/world0/composite12.fsh": '#include "/program/post/bloom.fsh"\n',
        "shaders/world0/composite13.vsh": _FULL_SCREEN,
        "shaders/world0/composite13.fsh": (
            '#include "/program/post/exposureDownscale.fsh"\n'
        ),
    }
    for world in ("world0", "world1", "world-1"):
        files[f"shaders/{world}/composite1.vsh"] = _COMPOSITE_VERTEX
        files[f"shaders/{world}/composite1.fsh"] = _COMPOSITE
        for name, program in (("composite9", "temporal"), ("composite11", "lens1")):
            files[f"shaders/{world}/{name}.vsh"] = _FULL_SCREEN
            files[f"shaders/{world}/{name}.fsh"] = (
                f'#version 400 compatibility\n#include "/program/post/{program}.fsh"\n'
            )
    # The real pack uses CRLF line endings, and the patch has to keep them.
    return {name: text.replace("\n", "\r\n") for name, text in files.items()}


def build_archive(files: dict[str, str]) -> bytes:
    """Zip the files of a pack.

    Args:
        files: Text keyed by archive path.

    Returns:
        Content of the archive.
    """
    buffer: io.BytesIO = io.BytesIO()
    with zipfile.ZipFile(file=buffer, mode="w") as archive:
        for name, text in files.items():
            archive.writestr(zinfo_or_arcname=name, data=text.encode())
    return buffer.getvalue()


def synthetic_version(content_hash: str) -> VersionPatch:
    """Describe the synthetic pack as if it were a supported release.

    Args:
        content_hash: Content hash of the synthetic pack.

    Returns:
        The real 3.3 edits, bound to the synthetic pack.
    """
    return VersionPatch(
        version=SupportedVersion(
            name="synthetic", archive_sha256="0" * 64, content_sha256=content_hash
        ),
        build_edits=v3_3.build_edits,
        optimizations=optimizations_v3_3.OPTIMIZATIONS,
        build_performance_edits=optimizations_v3_3.build_edits,
    )


def content_hash_of(files: dict[str, str]) -> str:
    """Compute the content hash of a pack that only exists in memory.

    Args:
        files: Text keyed by archive path.

    Returns:
        Hexadecimal SHA-256 digest.
    """
    with tempfile.TemporaryDirectory() as folder:
        root: Path = Path(folder)
        for name, text in files.items():
            path: Path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
        return content_sha256(root=root)


def main() -> None:
    """Write the synthetic pack and its patched form for the GLSL checks."""
    folder: Path = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = synthetic_files()
    source: Path = folder / "synthetic.zip"
    source.write_bytes(build_archive(files=files))
    run(
        request=PatchRequest(
            source=source, output=folder / "synthetic-dh.zip", optimize=True
        ),
        version_patches=(synthetic_version(content_hash=content_hash_of(files=files)),),
    )


if __name__ == "__main__":
    main()
