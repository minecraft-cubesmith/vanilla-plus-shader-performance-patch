// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// User-facing options. Iris reads these definitions to build the settings screen.

#ifndef VPDH_SETTINGS
#define VPDH_SETTINGS

// Width, in blocks, of the ring in which both real chunks and LODs are drawn.
#define VPDH_OVERLAP 16         //[0 8 16 24 32 48 64]

// Tile block textures over the LODs. Needs Iris 1.11.4 or newer.
#define VPDH_TEXTURES

// Where the textures of LODs fade into the plain colour. 2 is steady, 1 keeps them for
// longer, 0 never fades them and flickers, like Iris on its own.
#define VPDH_TEXTURE_FADE 2     //[0 1 2]

// Let water and other reflective surfaces reflect the LODs.
#define VPDH_REFLECTIONS

// Stretch the Nether fog to the LOD distance. Off keeps the original dense look.
//#define VPDH_NETHER_CLEAR_FOG

// Seconds between two updates of the light table at a distance of 32 chunks. At other
// distances it is this value * chunks / 32, but never more than the second value.
#define VPDH_LIGHT_SECONDS 5        //[0 1 2 3 4 5 6 8 10 15 20 30]
#define VPDH_LIGHT_MAX_SECONDS 10   //[1 2 3 5 8 10 15 20 30 60]

#ifdef VPDH_TEXTURES
#endif
#ifdef VPDH_REFLECTIONS
#endif
#ifdef VPDH_NETHER_CLEAR_FOG
#endif

#endif
