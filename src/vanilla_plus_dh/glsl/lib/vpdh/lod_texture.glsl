// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Block textures of LODs without flicker.
//
// Iris takes the fractional part of the block position before it calculates how fast the
// texture moves from pixel to pixel. At every border between two blocks that speed is
// wrong, and once a pixel is about as wide as a block it is random. Each frame has another
// anti-aliasing offset, so each frame picked other texels at another sharpness.
//
// The position on the LOD itself has no such jumps. It tells how many blocks a pixel
// covers, and the texture fades into the plain LOD colour before the error can be seen.
// That colour is the average of the texture, so a correct reading would end there too.

vec4 vpdh_sampleTile(vec3 scenePos) {
    vec3 right = dFdx(scenePos);
    vec3 up = dFdy(scenePos);
    float blocks = sqrt(max(dot(right, right), dot(up, up)));

    vec4 tile = dh_sampleTexture();
    #if VPDH_TEXTURE_FADE == 2
        tile.a *= 1.0 - smoothstep(0.125, 0.5, blocks);
    #elif VPDH_TEXTURE_FADE == 1
        tile.a *= 1.0 - smoothstep(0.25, 0.75, blocks);
    #endif
    return tile;
}
