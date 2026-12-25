// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// The pack enlarges seven blurred images smoothly for every pixel of the screen, which
// takes 28 texture reads. Six of them have at most an eighth of the resolution. Their
// sum has no fine detail, so it is enough to build it at a quarter of the resolution.
// The screen then needs 5 reads: 4 for the sharpest image and 1 for this sum.

/*
    const int colortex14Format = RGBA16F;
*/

// Position of an image in the bloom buffer. Image 1 has a quarter of the resolution.
vec2 vpdh_bloomOffset(int image) {
    if (image == 1) return vec2(0.0);
    if (image == 2) return vec2(0.3, 0.0);
    return vec2(0.1 * float(image - 3), 0.3);
}

vec3 vpdh_bloomImage(vec2 coord, int image) {
    vec2 position = coord * exp2(-float(image + 1)) + vpdh_bloomOffset(image);
    return textureBicubic(colortex5, position).rgb * (1.05 - 0.05 * float(image));
}

#ifdef VPDH_BLOOM_PASS
// Only the lower left quarter of the buffer is used, plus a border for filtering.
vec3 vpdh_combineBloom() {
    vec2 coord = uv * 4.0;
    if (any(greaterThan(gl_FragCoord.xy, viewSize * 0.25 + 4.0))) return vec3(0.0);
    vec3 total = vec3(0.0);
    for (int image = 2; image <= 7; ++image) total += vpdh_bloomImage(coord, image);
    return total;
}
#else
uniform sampler2D colortex14;

vec3 vpdh_bloom(vec2 coord) {
    vec3 wide = textureLod(colortex14, coord * 0.25, 0.0).rgb;
    return (vpdh_bloomImage(coord, 1) + wide) / 7.0;
}
#define getBloom vpdh_bloom
#endif
