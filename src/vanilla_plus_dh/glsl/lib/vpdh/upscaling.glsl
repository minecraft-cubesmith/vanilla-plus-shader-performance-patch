// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Options and helpers for rendering the scene with fewer pixels. The scene fills the
// lower left corner of the screen-sized buffers, and an upscaler rebuilds the full image
// before depth of field, bloom and grading.
//
// Everywhere, "uv" still runs from 0 to 1 over what the player sees. Only the place in the
// buffer has to be converted, which vpdh_place does.

#ifndef VPDH_UPSCALING
#define VPDH_UPSCALING

// 0 is off, 1 is FSR 1 after the normal anti-aliasing, 2 is temporal upscaling.
#define VPDH_UPSCALER 0         //[0 1 2]

// Share of the pixels in each direction, in percent.
#define VPDH_RENDER_SCALE 67    //[50 67 75 85]

#if VPDH_UPSCALER > 0

// Calculated in shaders.properties, with the same rounding as Iris' viewports.
uniform vec2 vpdhRenderSize;    // pixels that are rendered
uniform vec2 vpdhRenderShare;   // the same, relative to the screen

// Temporal upscaling cannot work without the moving sample positions. The value keeps
// Iris from taking this for the option of the pack.
#if VPDH_UPSCALER == 2 && !defined taaEnabled
    #define taaEnabled 1
#endif

// Textures of the game get the sharpness that belongs to the full resolution.
#if VPDH_RENDER_SCALE == 50
    #define VPDH_MIP_BIAS -1.0
#elif VPDH_RENDER_SCALE == 67
    #define VPDH_MIP_BIAS -0.58
#elif VPDH_RENDER_SCALE == 75
    #define VPDH_MIP_BIAS -0.42
#else
    #define VPDH_MIP_BIAS -0.23
#endif

// Moves a vertex from the whole screen to the corner.
void vpdh_toCorner(inout vec4 position) {
    position.xy = position.xy * vpdhRenderShare + (vpdhRenderShare - 1.0) * position.w;
}

// Where a buffer holds a place on the screen. Never mixes in pixels next to the corner.
vec2 vpdh_place(vec2 screen) {
    return clamp(screen, 0.5 / vpdhRenderSize, 1.0 - 0.5 / vpdhRenderSize)
         * vpdhRenderShare;
}

// Geometry beyond the edge of the screen can still reach the unused part of the buffers.
// The margin keeps derivatives at the border correct.
#define vpdh_isUnused() any(greaterThan(gl_FragCoord.xy, vpdhRenderSize + 2.0))

#endif

#endif
