// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Lighting per LOD face instead of per pixel, vertex stage. A face has one colour, one
// normal and one light level, so the result is the same in all of its pixels.
//
// The lighting itself stays the pack's own. Its fragment program is loaded here as a
// plain function: the macros turn its inputs and outputs into global variables.

#define layout(position)
#define out
#define in
#define flat
#define discard return
#define main vpdh_shadeFace
#define gl_FragCoord vec4(0.0)
#if VPDH_DIM == -1
    #include "/program/gbuffer/DIM/forward.fsh"
#else
    #include "/program/gbuffer/forward.fsh"
#endif
#undef gl_FragCoord
#undef main
#undef discard
#undef flat
#undef in
#undef out
#undef layout
