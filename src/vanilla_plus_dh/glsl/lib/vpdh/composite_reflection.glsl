// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Screen-space reflections of LODs, used when the pack's own trace finds nothing.
// Needs composite_depth.glsl and the pack's reflection.glsl to be included first.

#include "/lib/vpdh/optimizations.glsl"

#if defined VPDH_REFLECTIONS && defined reflectionsEnabled && defined screenspaceReflectionsEnabled

#define VPDH_REFINE_STEPS 5

// Distance along the view axis of the opaque LOD at a pixel, or -1 without one.
float vpdh_lodDistance(ivec2 pixel) {
    float depth = texelFetch(dhDepthTex1, pixel, 0).x;
    if (depth >= 1.0) return -1.0;
    return -screenToViewSpace(vec3(0.5, 0.5, depth), dhProjectionInverse).z;
}

// Returns screen coordinates with z below 1 on a hit, like the pack's tracer does.
vec3 vpdh_traceLod(vec3 origin, vec3 direction, float noise) {
    const vec3 miss = vec3(1.1);

    // DH allows distances of many thousand chunks, too far for a few dozen steps.
    float reach = min(float(dhRenderDistance), 8192.0);
    if (direction.z > 0.0) {
        reach = min(reach, (-origin.z - dhNearPlane) / direction.z);
    }
    if (reach <= 0.0) return miss;

    float bias = 0.01 * length(origin) + 1.0;
    float before = 0.0;

    for (int i = 0; i < VPDH_REFLECTION_STEPS; ++i) {
        // Quadratic spacing: short steps near the surface, long ones far away.
        float progress = (float(i) + noise) / float(VPDH_REFLECTION_STEPS);
        float now = min(bias + reach * progress * progress, reach);
        vec3 point = origin + direction * now;
        if (-point.z <= dhNearPlane) break;

        vec3 screen = viewToScreenSpace(point, dhProjection, true);
        if (saturate(screen.xy) != screen.xy) break;

        float surface = vpdh_lodDistance(ivec2(screen.xy * viewSize));
        float behind = -point.z - surface;
        float thickness = 2.0 * (now - before) + 8.0;

        if (surface > 0.0 && behind > 0.0 && behind < thickness) {
            float low = before;
            float high = now;
            for (int j = 0; j < VPDH_REFINE_STEPS; ++j) {
                float middle = 0.5 * (low + high);
                vec3 candidate = origin + direction * middle;
                vec3 position = viewToScreenSpace(candidate, dhProjection, true);
                float depth = vpdh_lodDistance(ivec2(position.xy * viewSize));
                if (depth > 0.0 && -candidate.z > depth) {
                    high = middle;
                    screen = position;
                } else {
                    low = middle;
                }
            }
            // A real block in front of the LOD would show the wrong colour.
            ivec2 hit = ivec2(screen.xy * viewSize);
            if (texelFetch(depthtex1, hit, 0).x < 1.0) return miss;
            return vec3(screen.xy, 0.5);
        }
        before = now;
    }
    return miss;
}

vec3 vpdh_screenspaceRT(vec3 origin, vec3 direction, float noise) {
    if (!vpdhLodInFront) {
        vec3 hit = screenspaceRT(origin, direction, noise);
        if (hit.z < 1.0) return hit;
    }
    return vpdh_traceLod(origin, direction, noise);
}

// From here on, calls in main() go through the wrapper.
#define screenspaceRT vpdh_screenspaceRT

#endif
