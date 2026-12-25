// SPDX-License-Identifier: MIT
// Based on MIT-licensed code by AMD, not written by RRe36.
//
// Spatial upscaling: the EASU pass of AMD FidelityFX Super Resolution 1.0, rewritten as a
// GLSL fragment program for vanilla-plus-dh-patcher. The sharpening of the pack takes the
// place of the RCAS pass.
//
// Copyright (c) 2021 Advanced Micro Devices, Inc. All rights reserved.
//
// Permission is hereby granted, free of charge, to any person obtaining a copy of this
// software and associated documentation files (the "Software"), to deal in the Software
// without restriction, including without limitation the rights to use, copy, modify, merge,
// publish, distribute, sublicense, and/or sell copies of the Software, and to permit
// persons to whom the Software is furnished to do so, subject to the following conditions:
//
// The above copyright notice and this permission notice shall be included in all copies or
// substantial portions of the Software.
//
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
// INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
// PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE
// FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
// OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
// DEALINGS IN THE SOFTWARE.

/* RENDERTARGETS: 0 */
layout(location = 0) out vec3 sceneColor;

in vec2 uv;

uniform sampler2D colortex0;
uniform sampler2D colortex4;

#include "/lib/vpdh/upscale_common.glsl"

vec3 vpdh_read(ivec2 pixel) {
    pixel = clamp(pixel, ivec2(0), ivec2(vpdhRenderSize + 0.5) - 1);
    return sqrt(vpdh_compress(texelFetch(colortex0, pixel, 0).rgb));
}

float vpdh_luma(vec3 color) {
    return 0.5 * color.r + color.g + 0.5 * color.b;
}

// Adds direction and strength of the edge around one of the four nearest pixels.
void vpdh_addEdge(inout vec2 direction, inout float strength, float weight,
                  float above, float left, float middle, float right, float below) {
    vec2 slope = vec2(right - left, below - above);
    vec2 steepest = max(abs(vec2(right, below) - middle), abs(middle - vec2(left, above)));
    vec2 straight = clamp(abs(slope) / max(steepest, 1e-6), 0.0, 1.0);
    direction += slope * weight;
    strength += dot(straight, straight) * weight;
}

void vpdh_addTap(inout vec3 total, inout float weights, vec2 offset, vec2 direction,
                 vec2 size, float lobe, float limit, vec3 color) {
    vec2 turned = vec2(dot(offset, direction),
                       dot(offset, vec2(-direction.y, direction.x))) * size;
    float away = min(dot(turned, turned), limit);
    float base = 0.4 * away - 1.0;
    float window = lobe * away - 1.0;
    float weight = (1.5625 * base * base - 0.5625) * window * window;
    total += color * weight;
    weights += weight;
}

void main() {
    //      b c
    //    e f g h
    //    i j k l
    //      n o
    vec2 position = uv * vpdhRenderSize - 0.5;
    ivec2 corner = ivec2(floor(position));
    vec2 part = position - vec2(corner);

    vec3 b = vpdh_read(corner + ivec2(0, -1)), c = vpdh_read(corner + ivec2(1, -1));
    vec3 e = vpdh_read(corner + ivec2(-1, 0)), f = vpdh_read(corner);
    vec3 g = vpdh_read(corner + ivec2(1, 0)), h = vpdh_read(corner + ivec2(2, 0));
    vec3 i = vpdh_read(corner + ivec2(-1, 1)), j = vpdh_read(corner + ivec2(0, 1));
    vec3 k = vpdh_read(corner + ivec2(1, 1)), l = vpdh_read(corner + ivec2(2, 1));
    vec3 n = vpdh_read(corner + ivec2(0, 2)), o = vpdh_read(corner + ivec2(1, 2));

    float bL = vpdh_luma(b), cL = vpdh_luma(c), eL = vpdh_luma(e), fL = vpdh_luma(f);
    float gL = vpdh_luma(g), hL = vpdh_luma(h), iL = vpdh_luma(i), jL = vpdh_luma(j);
    float kL = vpdh_luma(k), lL = vpdh_luma(l), nL = vpdh_luma(n), oL = vpdh_luma(o);

    vec2 direction = vec2(0.0);
    float strength = 0.0;
    vec2 rest = 1.0 - part;
    vpdh_addEdge(direction, strength, rest.x * rest.y, bL, eL, fL, gL, jL);
    vpdh_addEdge(direction, strength, part.x * rest.y, cL, fL, gL, hL, kL);
    vpdh_addEdge(direction, strength, rest.x * part.y, fL, iL, jL, kL, nL);
    vpdh_addEdge(direction, strength, part.x * part.y, gL, jL, kL, lL, oL);

    float squared = dot(direction, direction);
    direction = squared < 1.0 / 32768.0 ? vec2(1.0, 0.0)
                                        : direction * inversesqrt(squared);

    // The kernel gets long along edges and stays round everywhere else.
    strength *= 0.5;
    strength *= strength;
    float stretch = 1.0 / max(abs(direction.x), abs(direction.y));
    vec2 size = vec2(1.0 + (stretch - 1.0) * strength, 1.0 - 0.5 * strength);
    float lobe = 0.5 - 0.29 * strength;
    float limit = 1.0 / lobe;

    vec3 total = vec3(0.0);
    float weights = 0.0;
    #define TAP(x, y, color) vpdh_addTap(total, weights, vec2(x, y) - part, direction, \
                                         size, lobe, limit, color)
    TAP(0.0, -1.0, b); TAP(1.0, -1.0, c);
    TAP(-1.0, 0.0, e); TAP(0.0, 0.0, f); TAP(1.0, 0.0, g); TAP(2.0, 0.0, h);
    TAP(-1.0, 1.0, i); TAP(0.0, 1.0, j); TAP(1.0, 1.0, k); TAP(2.0, 1.0, l);
    TAP(0.0, 2.0, n); TAP(1.0, 2.0, o);
    #undef TAP

    // No ringing: stay within the four nearest pixels.
    vec3 color = clamp(total / weights, min(min(f, g), min(j, k)), max(max(f, g), max(j, k)));
    sceneColor = vpdh_expand(color * color);
}
