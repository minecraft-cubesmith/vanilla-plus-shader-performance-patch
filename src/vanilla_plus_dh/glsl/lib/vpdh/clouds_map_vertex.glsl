// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Vertex stage of the pass "prepare3", which updates the cloud map. It shrinks the
// full-screen quad to the strip that is due, so nothing else costs anything.

#define main vpdh_fullScreen
#include "/world0/composite1.vsh"
#undef main
#include "/lib/vpdh/clouds_map_layout.glsl"

uniform int frameCounter;

void main() {
    vpdh_fullScreen();
    ivec2 strip = vpdh_stripOfFrame(frameCounter);
    if (strip.x < 0) {
        gl_Position = vec4(2.0, 2.0, 0.0, 1.0);
        return;
    }
    float row = float(strip.x * vpdhMapSize + strip.y * vpdhStripSize);
    float inside = gl_Position.y * 0.5 + 0.5;
    float height = float(vpdhMapSize * vpdhMapLevels);
    gl_Position.y = (row + inside * float(vpdhStripSize)) / height * 2.0 - 1.0;
}
