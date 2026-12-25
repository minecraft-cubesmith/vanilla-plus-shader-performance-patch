// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Fragment-stage additions for LOD programs. The patcher includes this file in the
// pack's forward programs right before main(), and only when VPDH_LOD is defined.

// The shadow map only covers loaded chunks, so LODs skip it. The pack defined the
// real function above this point; this macro only redirects the call in main().
#define shadowFiltered(position) vec3(1.0)

#ifdef VPDH_FACE_LIGHT

// Runs per vertex, see lod_face_light.glsl. Clipping and texture are left to the pixel.
void vpdh_prepareSurface(vec4 color) {}

#else

#include "/lib/vpdh/settings.glsl"

in vec3 vpdhScenePos;
flat in float vpdhAlpha;

uniform float far;

#ifdef gTRANSLUCENT
    uniform sampler2D depthtex1;
#endif

#if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
    #include "/lib/vpdh/lod_texture.glsl"
#endif

// Discards fragments that real chunks cover, then prepares the LOD base colour.
// The colour is still sRGB here: the pack linearises it afterwards.
void vpdh_prepareSurface(inout vec4 color) {
    if (length(vpdhScenePos.xz) < far - float(VPDH_OVERLAP)
        && abs(vpdhScenePos.y) < far) discard;

    #ifdef gTRANSLUCENT
        // DH tests against its own depth buffer, which has no real chunks in it.
        if (texelFetch(depthtex1, ivec2(gl_FragCoord.xy), 0).x < 1.0) discard;
    #endif

    #if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
        // Tiles are stored relative to mid grey, as described in the Iris docs.
        if (dh_hasTexture()) {
            vec4 tile = vpdh_sampleTile(vpdhScenePos);
            color.rgb *= mix(vec3(1.0), 2.0 * tile.rgb, tile.a);
            color.rgb = saturate(color.rgb);
        }
    #endif

    #ifdef gTRANSLUCENT
        // Same opacity response that the pack gives to textured translucent blocks.
        float opacity = linStep(vpdhAlpha, 0.1, 1.0);
        color.a = mix(0.1, 1.0, opacity * opacity);
    #endif
}

#endif
