// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Lighting per LOD face instead of per pixel, fragment stage. All that is left to do for
// a pixel is the clipping near the camera and the texture.

/* RENDERTARGETS: 0,1,2 */
layout(location = 0) out vec4 sceneColor;
layout(location = 1) out vec4 GData;
layout(location = 2) out vec4 lightingData;

#include "/lib/head.glsl"
#include "/lib/util/colorspace.glsl"
#include "/lib/vpdh/settings.glsl"

in vec3 vpdhScenePos;
flat in vec3 vpdhFaceColor;
flat in vec3 vpdhFaceLight;
flat in vec4 vpdhFaceGeometry;
flat in vec4 vpdhFaceLighting;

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

    vec3 color = vpdhFaceColor;
    #if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
        if (dh_hasTexture()) {
            vec4 tile = vpdh_sampleTile(vpdhScenePos);
            color = saturate(color * mix(vec3(1.0), 2.0 * tile.rgb, tile.a));
        }
    #endif

    sceneColor = vec4(toLinear(color) * vpdhFaceLight, 1.0);
    GData = vpdhFaceGeometry;
    lightingData = vpdhFaceLighting;
}
