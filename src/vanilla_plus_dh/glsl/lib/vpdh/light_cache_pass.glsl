// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Fragment stage of the pass that light_cache.glsl describes. If LODs are lit per face,
// it also fills the tables that lod_table_vertex.glsl reads. Row 0 has the colours of sun,
// moon, sky and block light. Then follow 6 tables for LODs up to 16, 32, 64, 128, 256 and
// more chunks away, with 18 rows each:
//
//   Row 0       Sunlight on a surface that faces the sun, for each level of sky light
//   Row 1       Extra light of glowing blocks, for 16 brightness values of the block
//   Row 2 - 17  All other light, for each level of sky light (x) and block light (y)
//
// A table is kept until its time is over or until the light has changed visibly, for
// example after sleeping. The alpha channel of its first row remembers when and in which
// light it was made. Light levels of LODs are not in here: they come with the LOD, so a
// new LOD has the right light in its first frame.

#include "/lib/vpdh/optimizations.glsl"
#include "/lib/vpdh/settings.glsl"

flat in mat4x3 lightColor;

#if defined VPDH_LOD_FACES && defined DISTANT_HORIZONS
    #define VPDH_TABLE
    #define VPDH_LOD
    #define VPDH_DIM 0
    #define gTERRAIN
    #define VPDH_FACE_LIGHT

    // The pack's program is loaded as a function and declares this name a second time.
    #define lightColor vpdhPalette
    #include "/lib/vpdh/lod_face_light.glsl"
    #undef lightColor

    uniform float sunAngle;
    uniform float lightFlip;
    uniform sampler2D colortex15;

    // Light on a grey surface, divided by its colour.
    vec3 vpdh_lightOn(vec3 normal, vec2 levels, float grey, int material) {
        vec2 light = (levels + 0.5) / 16.0;
        lightmapUV = vec2(linStep(light.x, 1.0 / 24.0, 1.0),
                          linStep(light.y, 1.0 / 16.0, 1.0));
        tint = vec4(LinearToSRGB(vec3(grey)), 1.0);
        vertexNormal = normal;
        matID = material;
        vpdh_shadeFace();
        return sceneColor.rgb / toLinear(tint.rgb);
    }
#endif

/* RENDERTARGETS: 15 */
layout(location = 0) out vec4 vpdhCachedLight;

/*
    const int colortex15Format = RGBA32F;
    const bool colortex15Clear = false;
*/

#ifdef VPDH_TABLE
    // Black would hide how much light there is, and a bright surface could glow.
    const float vpdhDark = 1e-4;

    // Time and the colours of sun, sky and block light, to compare with later frames.
    float vpdh_state(int entry) {
        if (entry == 0) return frameTimeCounter + 1.0;
        if (entry < 4) return directColor[entry - 1];
        if (entry < 7) return vpdhPalette[2][entry - 4];
        return vpdhPalette[3][entry - 7];
    }

    // The tables change at different times. The tolerance is so small that neither the
    // moment of a change nor the border between two tables can be seen.
    bool vpdh_isDue(int firstRow, float chunks) {
        float before = texelFetch(colortex15, ivec2(0, firstRow), 0).a;
        float wait = min(float(VPDH_LIGHT_SECONDS) * chunks / 32.0,
                         float(VPDH_LIGHT_MAX_SECONDS));
        // The clock starts again after an hour, so it can also go back.
        if (before < 0.5 || abs(vpdh_state(0) - before) >= wait) return true;
        for (int entry = 1; entry < 10; ++entry) {
            float now = vpdh_state(entry);
            float old = texelFetch(colortex15, ivec2(entry, firstRow), 0).a;
            if (abs(now - old) > 0.005 * max(now, old) + 1e-5) return true;
        }
        return false;
    }

    vec3 vpdh_tableEntry(int column, int row) {
        if (row == 0) {
            vec2 levels = vec2(0.0, column);
            return vpdh_lightOn(lightDir, levels, vpdhDark, 1)
                 - vpdh_lightOn(-lightDir, levels, vpdhDark, 1);
        }
        if (row == 1) {
            float grey = max(float(column) / 15.0, vpdhDark);
            return vpdh_lightOn(-lightDir, vec2(0.0), grey, 5)
                 - vpdh_lightOn(-lightDir, vec2(0.0), vpdhDark, 1);
        }
        return vpdh_lightOn(-lightDir, vec2(row - 2, column), vpdhDark, 1);
    }
#endif

void main() {
    ivec2 cell = ivec2(gl_FragCoord.xy);
    vpdhCachedLight = vec4(lightColor[min(cell.x, 3)], 1.0);

    #ifdef VPDH_TABLE
        if (cell.y == 0) return;

        vpdhPalette = lightColor;
        directColor = lightFlip * (sunAngle < 0.5 ? lightColor[0] : lightColor[1]);
        shadowPosition = vec3(0.0);
        uv = vec2(0.0);

        int table = (cell.y - 1) / 18;
        if (vpdh_isDue(1 + table * 18, float(16 << table))) {
            vpdhCachedLight = vec4(vpdh_tableEntry(cell.x, (cell.y - 1) % 18),
                                   vpdh_state(min(cell.x, 9)));
        } else {
            vpdhCachedLight = texelFetch(colortex15, cell, 0);
        }
    #endif
}
