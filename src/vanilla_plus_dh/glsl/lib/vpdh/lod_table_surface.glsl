// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Fragment stage that belongs to lod_table_vertex.glsl. A pixel is clipped near the camera
// and gets its texture. Everything else is ready.

/* RENDERTARGETS: 0,1,2 */
layout(location = 0) out vec4 sceneColor;
layout(location = 1) out vec4 GData;
layout(location = 2) out vec4 lightingData;

#include "/lib/head.glsl"
#include "/lib/util/colorspace.glsl"
#include "/lib/vpdh/settings.glsl"

in vec3 vpdhScenePos;
flat in vec3 vpdhFaceColor;
flat in vec3 vpdhGeometry;
#if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
    flat in vec3 vpdhPlainColor;
    flat in vec3 vpdhFaceLight;
#endif
#ifdef reflectionsEnabled
    flat in vec4 vpdhLightData;
#endif

uniform float far;

#if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
    #include "/lib/vpdh/lod_texture.glsl"
#endif

void main() {
    #if VPDH_UPSCALER > 0
        if (vpdh_isUnused()) return;
    #endif
    float clipDistance = far - float(VPDH_OVERLAP);
    if (dot(vpdhScenePos.xz, vpdhScenePos.xz) < clipDistance * clipDistance
        && clipDistance > 0.0 && abs(vpdhScenePos.y) < far) discard;

    sceneColor = vec4(vpdhFaceColor, 1.0);
    #if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
        if (dh_hasTexture()) {
            vec4 tile = vpdh_sampleTile(vpdhScenePos);
            vec3 color = vpdhPlainColor * mix(vec3(1.0), 2.0 * tile.rgb, tile.a);
            sceneColor.rgb = toLinear(saturate(color)) * vpdhFaceLight;
        }
    #endif

    GData = vec4(vpdhGeometry, 0.0);
    #ifdef reflectionsEnabled
        lightingData = vpdhLightData;
    #else
        lightingData = vec4(0.0);   // Only reflections read it
    #endif
}
