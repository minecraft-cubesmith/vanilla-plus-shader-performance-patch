// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Upscalers need colours between 0 and 1. The curve uses the exposure of the last frame,
// so that dark caves and bright days are treated alike, and it can be reverted.

#ifndef VPDH_EXPOSURE_SOURCE
#define VPDH_EXPOSURE_SOURCE texelFetch(colortex4, ivec2(0), 0).a
#endif
float vpdhExposure = clamp(VPDH_EXPOSURE_SOURCE, 1e-3, 1e3);

vec3 vpdh_compress(vec3 color) {
    color = clamp(color, 0.0, 65000.0) * vpdhExposure;
    return color / (1.0 + max(color.r, max(color.g, color.b)));
}

vec3 vpdh_expand(vec3 color) {
    color = max(color, 0.0);
    float peak = max(color.r, max(color.g, color.b));
    return min(color / (max(1.0 - peak, 1e-4) * vpdhExposure), 65000.0);
}
