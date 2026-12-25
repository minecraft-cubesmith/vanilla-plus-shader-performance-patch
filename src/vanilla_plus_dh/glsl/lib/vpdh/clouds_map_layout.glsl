// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Layout of the cloud map, see clouds_map.glsl. The texture holds 5 maps on top of each
// other. The first one reaches 64 blocks from the camera, and each other one twice as far
// as the one before. Every frame draws one strip of one map.

#include "/lib/vpdh/optimizations.glsl"

const int vpdhMapSize = 512;
const int vpdhMapLevels = 5;
// The nearest map is drawn in every second frame.
const int vpdhStripSize = 2 * vpdhMapSize / VPDH_CLOUD_MAP_FRAMES;

// Map and strip of a frame, or -1 if nothing is due. Each map is drawn half as often as
// the one before.
ivec2 vpdh_stripOfFrame(int frame) {
    int level = findLSB(frame + 1);
    if (level < 0 || level >= vpdhMapLevels) return ivec2(-1);
    return ivec2(level, ((frame + 1) >> (level + 1)) % (vpdhMapSize / vpdhStripSize));
}
