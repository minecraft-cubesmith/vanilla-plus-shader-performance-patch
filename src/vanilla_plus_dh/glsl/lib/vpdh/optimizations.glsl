// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Options of the "Performance" page. The patcher switches the first group on when it
// is called with --optimize. Everything else starts with the original behaviour.

#ifndef VPDH_OPTIMIZATIONS
#define VPDH_OPTIMIZATIONS

// These do not change the image.
//#define VPDH_OPT_SKIP_COPIES
//#define VPDH_OPT_SHADOW_COLOR
//#define VPDH_OPT_SKY_CAPTURE
//#define VPDH_OPT_EXPOSURE
//#define VPDH_OPT_EXPOSURE_AREA
//#define VPDH_OPT_TAAU
//#define VPDH_OPT_CLOUD_READS
//#define VPDH_OPT_WATER_READS
//#define VPDH_OPT_UNUSED_WORK
// Less than half a pixel.
//#define VPDH_OPT_SMALL_BLUR
// Fewer, larger samples.
//#define VPDH_FAST_DOF

// These change the image so little that it is hard to see.
//#define VPDH_HALF_CLOUDS
#define VPDH_CLOUD_INTERVAL 1      //[1 2 4]
//#define VPDH_CLOUD_MAP
#define VPDH_CLOUD_MAP_FRAMES 16   //[4 8 16 32 64]
//#define VPDH_SKIP_CAVE_SHADOWS
//#define VPDH_FAST_BLOOM
//#define VPDH_HALF_REFLECTIONS
//#define VPDH_REFLECTION_REUSE
#define VPDH_REFLECTION_FRAMES 4    //[2 4 8 16]

// These move distant lighting to a cheaper place. Whether that is faster depends on the
// graphics card, so compare them in the game.
//#define VPDH_LOD_FACES
//#define VPDH_LIGHT_CACHE

// These trade a little quality for speed.
#define VPDH_CLOUD_LIGHT_STEPS 5    //[2 3 4 5]
#define VPDH_REFLECTION_STEPS 24    //[8 12 16 24 32]

#ifdef VPDH_HALF_CLOUDS
#endif
#ifdef VPDH_HALF_REFLECTIONS
#endif
#ifdef VPDH_REFLECTION_REUSE
#endif
#ifdef VPDH_CLOUD_MAP
#endif
#ifdef VPDH_FAST_BLOOM
#endif
#ifdef VPDH_LOD_FACES
#endif
#ifdef VPDH_OPT_TAAU
#endif
#ifdef VPDH_OPT_CLOUD_READS
#endif
#ifdef VPDH_OPT_WATER_READS
#endif
#ifdef VPDH_OPT_UNUSED_WORK
#endif
#ifdef VPDH_OPT_SMALL_BLUR
#endif
#ifdef VPDH_FAST_DOF
#endif
#ifdef VPDH_LIGHT_CACHE
#endif
#ifdef VPDH_SKIP_CAVE_SHADOWS
#endif
#ifdef VPDH_OPT_SKIP_COPIES
#endif
#ifdef VPDH_OPT_SHADOW_COLOR
#endif
#ifdef VPDH_OPT_SKY_CAPTURE
#endif
#ifdef VPDH_OPT_EXPOSURE
#endif
#ifdef VPDH_OPT_EXPOSURE_AREA
#endif

#endif
