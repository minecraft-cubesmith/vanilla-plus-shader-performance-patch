// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Used by real translucent blocks. LODs are drawn first, so in the overlap ring the
// same water would be blended twice and form a visible band. Whoever drew it first
// keeps it.

uniform sampler2D dhDepthTex0;
uniform sampler2D dhDepthTex1;
uniform mat4 dhProjectionInverse;

void vpdh_yieldToLod() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    float lod = texelFetch(dhDepthTex0, pixel, 0).x;

    // Equal depths mean that no translucent LOD was drawn here.
    if (lod >= texelFetch(dhDepthTex1, pixel, 0).x) return;

    float ndc = lod * 2.0 - 1.0;
    float lodDistance = -dhProjectionInverse[3].z
                      / (dhProjectionInverse[2].w * ndc + dhProjectionInverse[3].w);
    float ownDistance = 1.0 / gl_FragCoord.w;

    // At grazing angles a small height difference becomes a large distance.
    if (abs(lodDistance - ownDistance) < max(8.0, 0.15 * ownDistance)) discard;
}
