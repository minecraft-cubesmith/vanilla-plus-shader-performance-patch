// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Traces reflections on water for one of four pixels. The pass "composite" stores which
// place on the screen each ray has hit. The main pass moves that place by the distance
// between both pixels and reads the colour in full resolution, so reflections stay sharp.
// Pixels without a fitting neighbour, for example at a shore, trace their own ray.
//
// The buffer belongs to the reflection capture of the pack, so only one can be on.

#ifdef VPDH_TRACE_PASS

// The buffer holds, for each ray:
//   xy  way on the screen from the pixel to the place that was hit
//   z   length of the ray in blocks, -1 if it hit nothing, 0 without water
//   w   distance of the water along the view axis

// Position of the surface that a ray can hit at a place on the screen.
vec3 vpdh_surfaceAt(vec2 place) {
    ivec2 pixel = ivec2(place * viewSize);
    float depth = texelFetch(depthtex0, pixel, 0).x;
    #ifdef DISTANT_HORIZONS
        if (depth >= 1.0) {
            float lod = texelFetch(dhDepthTex1, pixel, 0).x;
            return screenToViewSpace(vec3(place, lod), dhProjectionInverse);
        }
    #endif
    return screenToViewSpace(vec3(place, depth));
}

#ifdef VPDH_REFLECTION_REUSE

uniform vec3 previousCameraPosition;
uniform mat4 gbufferPreviousModelView, gbufferPreviousProjection;

// Whether a pixel has to trace its ray again. Distant water does it less often.
bool vpdh_isRayDue(float away) {
    int doublings = clamp(findMSB(int(away) >> 4), 0, 3);
    int wait = VPDH_REFLECTION_FRAMES << doublings;
    ivec2 tile = ivec2(gl_FragCoord.xy) >> 3;
    return (frameCounter + tile.x * 5 + tile.y * 3) % wait == 0;
}

// Takes the ray that this piece of water had in the last frame. Its length hardly changes
// from one frame to the next, so the end of the new ray is known almost exactly. One look
// at the depth there tells whether it is right, and one more corrects it.
bool vpdh_reuseRay(vec3 origin, vec3 direction, vec2 place, out vec4 ray) {
    ray = vec4(0.0);
    vec3 before = viewToSceneSpace(origin) + cameraPosition - previousCameraPosition;
    vec4 view = gbufferPreviousModelView * vec4(before, 1.0);
    vec4 clip = gbufferPreviousProjection * view;
    if (clip.w <= 0.0) return false;
    vec2 old = clip.xy / clip.w * 0.5 + 0.5;
    if (saturate(old) != old) return false;

    vec4 last = texelFetch(colortex9, ivec2(old * vec2(textureSize(colortex9, 0))), 0);
    if (last.z == 0.0 || abs(last.w + view.z) > 0.05 * last.w) return false;
    if (last.z < 0.0) {
        // While the camera turns, new things come into view that this ray may hit.
        vec3 turn = vec3(gbufferModelView[0].z - gbufferPreviousModelView[0].z,
                         gbufferModelView[1].z - gbufferPreviousModelView[1].z,
                         gbufferModelView[2].z - gbufferPreviousModelView[2].z);
        if (dot(turn, turn) > 2.5e-5) return false;     // about 0.3 degrees per frame
        ray = vec4(0.0, 0.0, -1.0, -origin.z);
        return true;
    }

    float travelled = last.z;
    for (int i = 0; i < 2; ++i) {
        vec3 end = origin + direction * travelled;
        if (end.z > -near) return false;
        vec2 screen = viewToScreenSpace(end).xy;
        if (saturate(screen) != screen) return false;
        vec3 surface = vpdh_surfaceAt(screen);
        if (abs(surface.z - end.z) < 0.1 - 0.01 * end.z) {
            ray = vec4(screen - place, travelled, -origin.z);
            return true;
        }
        travelled = dot(surface - origin, direction);
        if (travelled <= 0.0) return false;
    }
    return false;
}

#endif

vec4 vpdh_traceWater() {
    ivec2 pixel = ivec2(gl_FragCoord.xy) * 2;
    vec2 place = (vec2(pixel) + 0.5) * pixelSize;
    vec4 data = texelFetch(colortex1, pixel, 0);
    if (int(unpack2x8(data.z).y * 255.0) != 102) return vec4(0.0);

    float depth = texelFetch(depthtex0, pixel, 0).x;
    vec3 origin = screenToViewSpace(vec3(place, depth));
    #ifdef DISTANT_HORIZONS
        if (depth >= 1.0) {
            float lod = texelFetch(dhDepthTex0, pixel, 0).x;
            if (lod >= 1.0) return vec4(0.0);
            origin = screenToViewSpace(vec3(place, lod), dhProjectionInverse);
            vpdhLodInFront = true;
        }
    #else
        if (depth >= 1.0) return vec4(0.0);
    #endif

    vec3 direction = normalize(origin);
    vec3 normal = mat3(gbufferModelView) * decodeNormal(data.xy);
    if (dot(direction, normal) > 0.0) normal = -normal;

    vec3 mirrored = reflect(direction, normal);

    #ifdef VPDH_REFLECTION_REUSE
        vec4 ray;
        if (!vpdh_isRayDue(length(origin)) && vpdh_reuseRay(origin, mirrored, place, ray)) {
            return ray;
        }
    #endif

    vec3 hit = screenspaceRT(origin, mirrored, ditherBluenoise());
    if (hit.z >= 1.0) return vec4(0.0, 0.0, -1.0, -origin.z);
    float travelled = max(distance(vpdh_surfaceAt(hit.xy), origin), 0.01);
    return vec4(hit.xy - place, travelled, -origin.z);
}

#else

vec3 vpdh_reflectionHit(vec3 origin, vec3 direction, float noise) {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    ivec2 corner = (pixel - 1) >> 1;
    ivec2 last = textureSize(colortex9, 0) - 1;
    vec4 best = vec4(0.0);
    ivec2 source = pixel;
    int nearest = 100;

    for (int i = 0; i < 4; ++i) {
        ivec2 cell = clamp(corner + ivec2(i & 1, i >> 1), ivec2(0), last);
        ivec2 apart = pixel - cell * 2;
        int away = apart.x * apart.x + apart.y * apart.y;
        vec4 ray = texelFetch(colortex9, cell, 0);
        if (away < nearest && ray.z != 0.0 && abs(ray.w + origin.z) < -0.05 * origin.z) {
            nearest = away;
            best = ray;
            source = cell * 2;
        }
    }
    if (best.z == 0.0) return screenspaceRT(origin, direction, noise);
    if (best.z < 0.0) return vec3(1.1);

    // A mirror image moves along sideways, but up when the pixel moves down.
    vec2 apart = vec2(pixel - source) * pixelSize * vec2(1.0, -1.0);
    vec2 hit = (vec2(source) + 0.5) * pixelSize + best.xy + apart;
    return vec3(clamp(hit, vec2(0.0), 1.0 - 0.5 * pixelSize), 0.5);
}

#undef screenspaceRT
#define screenspaceRT vpdh_reflectionHit

#endif
