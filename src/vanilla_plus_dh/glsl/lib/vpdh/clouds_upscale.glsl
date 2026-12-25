// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Rebuilds full-resolution clouds from the half-resolution pass "deferred1". The four
// nearest results are weighted by distance on screen and by how well the terrain
// distance matches, so clouds do not bleed over the edges of mountains.

/*
    const int colortex12Format = RGBA16F;
    const int colortex13Format = RG16F;
*/

uniform sampler2D colortex12;   // cloud light and transmittance
uniform sampler2D colortex13;   // distance to the cloud, distance to the terrain

// Stands for "no terrain" and still fits into a 16-bit float.
const float vpdhSkyDistance = 60000.0;

float vpdh_terrainDistance(vec3 position, bool isTerrain) {
    return isTerrain ? min(length(position), 0.5 * vpdhSkyDistance) : vpdhSkyDistance;
}

// Close to the clouds and inside of them neighbouring pixels differ too much.
bool vpdh_closeToClouds() {
    return eyeAltitude > float(RSKY_Volume_Limits.x) - 16.0
        && eyeAltitude < float(RSKY_Volume_Limits.y) + 16.0;
}

// Has the parameters of the pack's cloud function, so that it can take its place.
vec4 vpdh_upscaleClouds(vec3 direction, vec3 position, float dither, bool isTerrain,
                        vec3 skyColor, out float hitDistance) {
    if (vpdh_closeToClouds()) {
        return RSKY_VanillaClouds(direction, position, dither, isTerrain, skyColor,
                                  hitDistance);
    }

    #if defined VPDH_OPT_CLOUD_READS && defined cloudVolumeEnabled
        if (vpdh_cloudsHidden(direction, position, isTerrain)) {
            hitDistance = 2.0 * far;
            return vec4(0.0, 0.0, 0.0, 1.0);
        }
    #endif

    ivec2 size = textureSize(colortex12, 0);
    vec2 texel = uv * vec2(size) - 0.5;
    ivec2 corner = ivec2(floor(texel));
    vec2 part = fract(texel);
    float own = vpdh_terrainDistance(position, isTerrain);

    vec4 result = vec4(0.0);
    float total = 0.0;
    hitDistance = 2.0 * far;

    for (int i = 0; i < 4; ++i) {
        ivec2 offset = ivec2(i & 1, i >> 1);
        ivec2 source = clamp(corner + offset, ivec2(0), size - 1);
        vec2 distances = texelFetch(colortex13, source, 0).xy;
        vec2 near = mix(1.0 - part, part, vec2(offset));

        float mismatch = abs(distances.y - own) / own;
        float weight = (near.x * near.y + 1e-3) * (exp2(-32.0 * mismatch) + 1e-5);

        result += texelFetch(colortex12, source, 0) * weight;
        total += weight;

        // Samples without a cloud hold a large distance, so any hit nearby counts.
        hitDistance = min(hitDistance, distances.x);
    }
    return result / total;
}

// The half-resolution pass itself has to call the pack's function.
#ifndef VPDH_CLOUD_PASS
#undef RSKY_VanillaClouds
#define RSKY_VanillaClouds vpdh_upscaleClouds
#endif
