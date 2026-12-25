// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// The colours of sun, moon, sky and block light are the same in the whole frame, but the
// pack calculates them for every vertex. The pass "prepare2" does it once and stores the
// result in four texels. Vertex programs then only read them.

uniform sampler2D colortex15;

void vpdh_readLight() {
    lightColor[0] = texelFetch(colortex15, ivec2(0, 0), 0).rgb;
    lightColor[1] = texelFetch(colortex15, ivec2(1, 0), 0).rgb;
    lightColor[2] = texelFetch(colortex15, ivec2(2, 0), 0).rgb;
    lightColor[3] = texelFetch(colortex15, ivec2(3, 0), 0).rgb;
}

#define getColorPalette vpdh_readLight
