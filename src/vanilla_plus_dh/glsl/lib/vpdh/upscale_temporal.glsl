// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Temporal upscaling. Each frame samples the scene at slightly different places. This pass
// takes the place of the anti-aliasing and collects them in a history that has the
// resolution of the screen. The pack only knows how the camera moved, so mobs rely on the
// limits that the neighbouring pixels set for old colours.

/* RENDERTARGETS: 0,4 */
layout(location = 0) out vec3 sceneColor;
layout(location = 1) out vec4 temporal;

const bool colortex4Clear = false;

in vec2 uv;

uniform sampler2D colortex0;
uniform sampler2D colortex4;
uniform sampler2D depthtex1;

uniform vec2 taaOffset;
uniform vec3 cameraPosition, previousCameraPosition;
uniform mat4 gbufferPreviousProjection, gbufferProjectionInverse;
uniform mat4 gbufferPreviousModelView, gbufferModelViewInverse;

#ifdef VPDH_OPT_TAAU
    // Read once per frame in the vertex stage instead of twice per pixel. The pack gives
    // all pixels of the history the same alpha.
    flat in float vpdhHistoryAlpha;
    #define VPDH_EXPOSURE_SOURCE vpdhHistoryAlpha
#endif
#include "/lib/vpdh/upscale_common.glsl"

#ifdef DISTANT_HORIZONS
#include "/lib/vpdh/reprojection.glsl"
#endif

// Brightness and two colour differences. Limits fit tighter in this space.
vec3 vpdh_split(vec3 color) {
    return vec3(0.25 * color.r + 0.5 * color.g + 0.25 * color.b,
                0.5 * (color.r - color.b),
                0.5 * color.g - 0.25 * (color.r + color.b));
}

vec3 vpdh_join(vec3 color) {
    float base = color.x - color.z;
    return vec3(base + color.y, color.x + color.z, base - color.y);
}

// Sharp lookup of the history with five filtered reads instead of 16 texel reads.
vec3 vpdh_readHistory(vec2 place) {
    vec2 size = vec2(textureSize(colortex4, 0));
    vec2 position = place * size;
    vec2 middle = floor(position - 0.5) + 0.5;
    vec2 f = position - middle;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2;
    vec2 p0 = (middle - 1.0) / size;
    vec2 p12 = (middle + w2 / w12) / size;
    vec2 p3 = (middle + 2.0) / size;

    vec4 total = vec4(vpdh_compress(textureLod(colortex4, p12, 0.0).rgb), 1.0)
               * w12.x * w12.y;
    total += vec4(vpdh_compress(textureLod(colortex4, vec2(p12.x, p0.y), 0.0).rgb), 1.0)
           * w12.x * w0.y;
    total += vec4(vpdh_compress(textureLod(colortex4, vec2(p0.x, p12.y), 0.0).rgb), 1.0)
           * w0.x * w12.y;
    total += vec4(vpdh_compress(textureLod(colortex4, vec2(p3.x, p12.y), 0.0).rgb), 1.0)
           * w3.x * w12.y;
    total += vec4(vpdh_compress(textureLod(colortex4, vec2(p12.x, p3.y), 0.0).rgb), 1.0)
           * w12.x * w3.y;
    return max(total.rgb / total.a, 0.0);
}

// Where this piece of the scene was on the screen in the last frame.
vec2 vpdh_before(vec2 screen, float depth) {
    if (depth < 0.56) return screen;    // the hand moves with the camera
    vec4 position = gbufferProjectionInverse * vec4(vec3(screen, depth) * 2.0 - 1.0, 1.0);
    position = gbufferModelViewInverse * (position / position.w);
    position.xyz += cameraPosition - previousCameraPosition;
    position = gbufferPreviousProjection * (gbufferPreviousModelView * position);
    return position.w <= 0.0 ? vec2(-1.0) : position.xy / position.w * 0.5 + 0.5;
}

void main() {
    ivec2 last = ivec2(vpdhRenderSize + 0.5) - 1;
    vec2 spot = (uv + 0.5 * taaOffset) * vpdhRenderSize;
    ivec2 middle = clamp(ivec2(spot), ivec2(0), last);

    vec3 total = vec3(0.0), mean = vec3(0.0), squares = vec3(0.0);
    vec3 low = vec3(1e3), high = vec3(-1e3);
    float weights = 0.0;
    float depth = 2.0;
    ivec2 nearest = middle;

    #ifdef VPDH_OPT_TAAU
        // The weights of a Gauss curve are products of one factor per direction.
        vec3 column = (vec3(clamp(ivec3(middle.x) + ivec3(-1, 0, 1), 0, last.x))
                       + 0.5 - spot.x) / vpdhRenderShare.x;
        vec3 row = (vec3(clamp(ivec3(middle.y) + ivec3(-1, 0, 1), 0, last.y))
                    + 0.5 - spot.y) / vpdhRenderShare.y;
        column = exp(-3.0 * column * column);
        row = exp(-3.0 * row * row);

        // Four reads return all neighbours, some of them twice. Only the smallest depth is
        // needed: its place is only used if there is no depth, and then all are the same.
        vec2 texel = 1.0 / vec2(textureSize(depthtex1, 0));
        vec4 corner = vec4(max(middle, ivec2(1)), min(middle + 1, last)) * texel.xyxy;
        vec4 closest = min(min(textureGather(depthtex1, corner.xy),
                               textureGather(depthtex1, corner.zy)),
                           min(textureGather(depthtex1, corner.xw),
                               textureGather(depthtex1, corner.zw)));
        depth = min(min(closest.x, closest.y), min(closest.z, closest.w));
        nearest = max(middle - 1, ivec2(0));
    #endif

    for (int i = 0; i < 9; ++i) {
        ivec2 pixel = clamp(middle + ivec2(i % 3, i / 3) - 1, ivec2(0), last);
        vec3 color = vpdh_split(vpdh_compress(texelFetch(colortex0, pixel, 0).rgb));
        #ifdef VPDH_OPT_TAAU
            float weight = column[i % 3] * row[i / 3];
        #else
            // In output pixels: a wider filter would blur what the history has gathered.
            vec2 away = (vec2(pixel) + 0.5 - spot) / vpdhRenderShare;
            float weight = exp(-3.0 * dot(away, away));
        #endif
        total += color * weight;
        weights += weight;
        mean += color;
        squares += color * color;
        low = min(low, color);
        high = max(high, color);

        #ifndef VPDH_OPT_TAAU
            // Edges move along with the surface in front.
            float here = texelFetch(depthtex1, pixel, 0).x;
            if (here < depth) {
                depth = here;
                nearest = pixel;
            }
        #endif
    }
    vec3 current = total / weights;

    #ifdef DISTANT_HORIZONS
        depth = vpdh_equivalentDepthAt(depth, nearest);
    #endif
    vec2 place = vpdh_before(uv, depth);
    vec3 result = current;

    if (clamp(place, 0.0, 1.0) == place) {
        vec2 moved = (uv - place) * vec2(textureSize(colortex4, 0));
        float speed = clamp(length(moved) * 0.5, 0.0, 1.0);

        // Old colours have to be plausible next to the new ones. A still image gets more
        // room, because otherwise thin lines would flicker.
        mean /= 9.0;
        vec3 spread = sqrt(max(squares / 9.0 - mean * mean, 0.0)) * mix(1.75, 1.0, speed);
        vec3 history = vpdh_split(vpdh_readHistory(place));
        history = clamp(history, max(low, mean - spread), min(high, mean + spread));

        // A new sample counts most for the screen pixel that it lies in.
        vec2 away = (vec2(middle) + 0.5 - spot) / vpdhRenderShare;
        float share = mix(0.12, 0.2, speed) * exp(-0.8 * dot(away, away));
        result = mix(history, current, max(share, mix(0.02, 0.06, speed)));
    }

    sceneColor = vpdh_expand(vpdh_join(result));
    if (any(isnan(sceneColor))) sceneColor = vec3(0.0);
    #ifdef VPDH_OPT_TAAU
        temporal = vec4(sceneColor, vpdhHistoryAlpha);
    #else
        temporal = vec4(sceneColor, texelFetch(colortex4, ivec2(gl_FragCoord.xy), 0).a);
    #endif
}
