// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Finds pixels whose view ray cannot reach a cloud. The pack walks through all steps of
// the ray for many of them, for example on every mountain above the horizon, and gets
// "no cloud" in the end.

bool vpdh_cloudsHidden(vec3 direction, vec3 position, bool isTerrain) {
    float low = float(RSKY_Volume_Limits.x) - eyeAltitude;
    float high = float(RSKY_Volume_Limits.y) - eyeAltitude;

    // Distance in height to the near side of the clouds, and which way they are.
    float gap = low > 16.0 ? low : -high;
    float side = low > 16.0 ? 1.0 : -1.0;
    if (gap <= 16.0) return false;      // inside of the clouds or close to them

    float climb = direction.y * side;
    if (climb <= 0.0) return true;      // looking away from them
    if (gap > climb * float(cloudVolumeClip) * 1.01) return true;       // too far away
    return isTerrain && position.y * side < gap - 1.0;      // something is in front
}

// Has the parameters of the pack's cloud function, so that it can take its place.
vec4 vpdh_visibleClouds(vec3 direction, vec3 position, float dither, bool isTerrain,
                        vec3 skyColor, out float hitDistance) {
    if (vpdh_cloudsHidden(direction, position, isTerrain)) {
        hitDistance = far * 2.0;
        return vec4(0.0, 0.0, 0.0, 1.0);
    }
    return RSKY_VanillaClouds(direction, position, dither, isTerrain, skyColor,
                              hitDistance);
}

#undef RSKY_VanillaClouds
#define RSKY_VanillaClouds vpdh_visibleClouds
