// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Gives temporal passes a usable depth for LOD pixels. Real distance is preserved by
// expressing it in the main projection, where it lands slightly above 1.0.

uniform sampler2D dhDepthTex0;
uniform sampler2D dhDepthTex1;
uniform mat4 dhProjectionInverse;

float vpdh_equivalentDepthAt(float depth, ivec2 pixel) {
    if (depth < 1.0) return depth;

    float lod = texelFetch(dhDepthTex1, pixel, 0).x;
    if (lod >= 1.0) lod = texelFetch(dhDepthTex0, pixel, 0).x;
    if (lod >= 1.0) return depth;

    float ndc = lod * 2.0 - 1.0;
    float viewZ = dhProjectionInverse[3].z
                / (dhProjectionInverse[2].w * ndc + dhProjectionInverse[3].w);

    // Beyond this, 32-bit depth cannot express the distance in the main projection.
    // Camera movement is no longer visible there anyway.
    viewZ = max(viewZ, -32768.0);

    // Solve the main inverse projection for the depth that yields the same view Z.
    float w = gbufferProjectionInverse[3].z / viewZ;
    ndc = (w - gbufferProjectionInverse[3].w) / gbufferProjectionInverse[2].w;
    return ndc * 0.5 + 0.5;
}

float vpdh_equivalentDepth(float depth) {
    #if defined VPDH_UPSCALER && VPDH_UPSCALER > 0
        return vpdh_equivalentDepthAt(depth, ivec2(uv * vpdhRenderSize));
    #else
        return vpdh_equivalentDepthAt(depth, ivec2(gl_FragCoord.xy));
    #endif
}
