// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Vertex stage of every LOD program. It supplies the inputs that the shader pack's
// own forward fragment program expects, using the attributes that Iris documents for
// Distant Horizons programs. VPDH_DIM is 0 (Overworld), 1 (End) or -1 (Nether).

#ifdef VPDH_FACE_LIGHT
    #include "/lib/vpdh/lod_face_light.glsl"

    flat out vec3 vpdhFaceColor;
    flat out vec3 vpdhFaceLight;
    flat out vec4 vpdhFaceGeometry;
    flat out vec4 vpdhFaceLighting;

    // The palette loads these functions and declares its result a second time.
    #define toLinear vpdh_toLinear
    #define LinearToSRGB vpdh_LinearToSRGB
    #define convertToPipelineColor vpdh_convertToPipelineColor
    #define convertToPipelineAlbedo vpdh_convertToPipelineAlbedo
    #define convertToDisplayColor vpdh_convertToDisplayColor
    #define lightColor vpdhPalette
    #define colorPalette vpdhPalette
#else
    #include "/lib/head.glsl"

    out vec2 uv;
    out vec2 lightmapUV;
    out vec4 tint;
    flat out vec3 vertexNormal;
    flat out int matID;
#endif

out vec3 vpdhScenePos;
flat out float vpdhAlpha;

uniform vec2 taaOffset;
uniform vec3 cameraPosition;
uniform mat4 gbufferModelViewInverse;

#if VPDH_DIM == -1
    #include "/lib/atmos/colorsNether.glsl"
#else
    #ifndef VPDH_FACE_LIGHT
        out vec3 shadowPosition;
        flat out vec3 directColor;
    #endif

    #if VPDH_DIM == 1
        #include "/lib/atmos/colorsEnd.glsl"
    #else
        uniform float sunAngle;
        uniform float lightFlip;

        #include "/lib/atmos/colorsDefault.glsl"
        #include "/lib/vpdh/optimizations.glsl"
        #ifdef VPDH_LIGHT_CACHE
            #include "/lib/vpdh/light_cache.glsl"
        #endif
    #endif

    #ifdef gTRANSLUCENT
        uniform float far;

        out float viewDist;
        out vec3 worldPos;
    #endif
#endif

// Maps a Distant Horizons material to the pack's internal material numbers.
#ifdef VPDH_FACE_LIGHT
    #undef toLinear
    #undef lightColor
    #undef colorPalette
#endif

int vpdh_packMaterial(int material) {
    if (material == DH_BLOCK_WATER) return 102;
    #ifdef gTRANSLUCENT
        return 101;
    #else
        if (material == DH_BLOCK_LEAVES) return 4;
        if (material == DH_BLOCK_LAVA) return 5;
        if (material == DH_BLOCK_ILLUMINATED) return 5;
        return 1;
    #endif
}

void main() {
    vec4 viewPos = gl_ModelViewMatrix * gl_Vertex;
    vpdhScenePos = (gbufferModelViewInverse * viewPos).xyz;

    // The pack remaps block and sky light so that light level 0 reaches zero.
    vec2 light = gl_MultiTexCoord2.xy;
    lightmapUV = vec2(linStep(light.x, 1.0 / 24.0, 1.0),
                      linStep(light.y, 1.0 / 16.0, 1.0));

    // The pack stores ambient occlusion in tint.a. LODs have none, so it stays at 1
    // and the opacity travels separately.
    tint = vec4(gl_Color.rgb, 1.0);
    vpdhAlpha = gl_Color.a;

    uv = vec2(0.0);
    vertexNormal = mat3(gbufferModelViewInverse) * normalize(gl_NormalMatrix * gl_Normal);
    matID = vpdh_packMaterial(dhMaterialId);

    getColorPalette();
    #ifdef VPDH_FACE_LIGHT
        #if VPDH_DIM == -1
            colorPalette = vpdhPalette;
        #else
            lightColor = vpdhPalette;
        #endif
    #endif

    #if VPDH_DIM != -1
        shadowPosition = vec3(0.0);     // LODs do not sample the shadow map

        #if VPDH_DIM == 1
            directColor = lightColor[0];
        #else
            directColor = lightFlip * (sunAngle < 0.5 ? lightColor[0] : lightColor[1]);
        #endif

        #ifdef gTRANSLUCENT
            worldPos = vpdhScenePos + cameraPosition;
            // The pack never writes viewDist and Iris fills it with zero, so chunk
            // water has full-strength waves. Start at zero and damp from there on.
            viewDist = max(length(viewPos.xyz) - far, 0.0);
        #endif
    #endif

    #ifdef VPDH_FACE_LIGHT
        vpdhFaceColor = tint.rgb;
        // A black channel would hide how much light there is.
        tint.rgb = max(tint.rgb, vec3(1.0 / 255.0));
        vpdh_shadeFace();
        vpdhFaceLight = sceneColor.rgb / toLinear(tint.rgb);
        vpdhFaceGeometry = GData;
        vpdhFaceLighting = lightingData;
    #endif

    gl_Position = gl_ProjectionMatrix * viewPos;
    #ifdef taaEnabled
        gl_Position.xy += gl_Position.w * taaOffset;
    #endif
    #if VPDH_UPSCALER > 0
        vpdh_toCorner(gl_Position);
    #endif
}
