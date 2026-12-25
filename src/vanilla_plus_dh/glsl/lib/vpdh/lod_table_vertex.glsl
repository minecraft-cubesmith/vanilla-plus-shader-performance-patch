// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Vertex stage of opaque LODs with light from a table. The light of a face depends on its
// sky light, its block light and its angle to the sun. light_cache_pass.glsl calculates
// all levels every few seconds, so a vertex only has to look them up.

#include "/lib/head.glsl"
#include "/lib/util/colorspace.glsl"
#include "/lib/util/encoders.glsl"
#include "/lib/vpdh/settings.glsl"

out vec3 vpdhScenePos;
flat out vec3 vpdhFaceColor;
flat out vec3 vpdhGeometry;
#if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
    flat out vec3 vpdhPlainColor;
    flat out vec3 vpdhFaceLight;
#endif
#ifdef reflectionsEnabled
    flat out vec4 vpdhLightData;
#endif

uniform sampler2D colortex15;
uniform vec2 taaOffset;
uniform vec3 lightDir;
uniform mat4 gbufferModelViewInverse;

void main() {
    vec4 viewPos = gl_ModelViewMatrix * gl_Vertex;
    vpdhScenePos = (gbufferModelViewInverse * viewPos).xyz;
    vec3 normal = mat3(gbufferModelViewInverse) * normalize(gl_NormalMatrix * gl_Normal);

    bool glows = dhMaterialId == DH_BLOCK_LAVA || dhMaterialId == DH_BLOCK_ILLUMINATED;
    int material = dhMaterialId == DH_BLOCK_WATER ? 102
                 : dhMaterialId == DH_BLOCK_LEAVES ? 4 : glows ? 5 : 1;

    // x is block light and y is sky light, both from 0 to 15.
    ivec2 level = clamp(ivec2(gl_MultiTexCoord2.xy * 16.0), 0, 15);
    vec2 away = abs(vpdhScenePos.xz);
    int table = clamp(findMSB(int(max(away.x, away.y)) >> 7), 0, 5) * 18 + 1;
    vec3 albedo = toLinear(gl_Color.rgb);
    vec3 sun = texelFetch(colortex15, ivec2(level.y, table), 0).rgb
             * saturate(dot(normal, lightDir));
    vec3 light = sun + texelFetch(colortex15, ivec2(level.y, table + 2 + level.x), 0).rgb;

    if (glows || level.x == 15) {
        float position = saturate(getLuma(albedo)) * 15.0;
        int entry = min(int(position), 14);
        light += mix(texelFetch(colortex15, ivec2(entry, table + 1), 0).rgb,
                     texelFetch(colortex15, ivec2(entry + 1, table + 1), 0).rgb,
                     position - float(entry));
    }

    vpdhFaceColor = albedo * light;
    #if defined DISTANT_HORIZONS_TEXTURES && defined VPDH_TEXTURES
        vpdhPlainColor = gl_Color.rgb;
        vpdhFaceLight = light;
    #endif

    float sky = linStep((float(level.y) + 0.5) / 16.0, 1.0 / 16.0, 1.0);
    vpdhGeometry = vec3(encodeNormal(normal),
                        pack2x8(vec2(sky, float(material) / 255.0)));

    #ifdef reflectionsEnabled
        vec4 sunCode = encodeRGBE8(sun);
        vec4 colorCode = encodeRGBE8(albedo);
        vpdhLightData = vec4(pack2x8(sunCode.xy), pack2x8(sunCode.zw),
                             pack2x8(colorCode.xy), pack2x8(colorCode.zw));
    #endif

    gl_Position = gl_ProjectionMatrix * viewPos;
    #ifdef taaEnabled
        gl_Position.xy += gl_Position.w * taaOffset;
    #endif
    #if VPDH_UPSCALER > 0
        vpdh_toCorner(gl_Position);
    #endif
}
