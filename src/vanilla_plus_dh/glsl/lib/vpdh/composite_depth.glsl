// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Merges the Distant Horizons depth buffers into the main composite pass.
// Needs the pack's transforms.glsl to be included first.

#include "/lib/vpdh/settings.glsl"

uniform sampler2D dhDepthTex0;
uniform sampler2D dhDepthTex1;
uniform int dhRenderDistance;
uniform float dhNearPlane;
uniform float dhFarPlane;
uniform mat4 dhProjection;
uniform mat4 dhProjectionInverse;

// True when the front-most surface of this pixel is an LOD.
bool vpdhLodInFront = false;

// Distance at which fog has to hide the end of the world.
float vpdh_fogFar() {
    #if defined VPDH_NETHER && !defined VPDH_NETHER_CLEAR_FOG
        return far;
    #else
        return max(far, float(dhRenderDistance));
    #endif
}

// Replaces "sky" depths by LOD surfaces. Afterwards the depth values are only good
// for the pack's "is this land?" test, which is all that it uses them for.
void vpdh_resolveDepth(inout vec2 depth, inout vec3 front, inout vec3 back) {
    if (depth.y < 1.0) return;          // an opaque real block hides every LOD

    #ifdef VPDH_CLOUD_PASS
        // This pass has half the resolution and runs before any water is drawn.
        #if VPDH_UPSCALER > 0
            ivec2 pixel = ivec2(uv * vpdhRenderSize);
        #else
            ivec2 pixel = ivec2(uv * vec2(textureSize(dhDepthTex0, 0)));
        #endif
        float lodFront = texelFetch(dhDepthTex0, pixel, 0).x;
        float lodBack = lodFront;
    #else
        ivec2 pixel = ivec2(gl_FragCoord.xy);
        float lodBack = texelFetch(dhDepthTex1, pixel, 0).x;
        float lodFront = texelFetch(dhDepthTex0, pixel, 0).x;
    #endif

    if (depth.x == 1.0 && lodFront < 1.0) {
        front = screenToViewSpace(vec3(uv, lodFront), dhProjectionInverse);
        // Without anything behind it, treat LOD water as very deep.
        back = front * (dhFarPlane / max(-front.z, 1.0));
        depth.x = 0.0;
        vpdhLodInFront = true;
    }

    if (lodBack < 1.0) {
        back = screenToViewSpace(vec3(uv, lodBack), dhProjectionInverse);
        depth.y = 0.0;
    }
}
