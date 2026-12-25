# Distant Horizons integration

## What Iris provides

Checked in the Iris documentation (revision `462d8de`) and in the Iris source code (branch
`26.4`, revision `82c5f0a`, 23 December 2026).

| Topic | Behaviour |
| --- | --- |
| Programs | `dh_terrain`, `dh_water`, `dh_generic`, `dh_shadow`. Generic objects fall back to `dh_terrain`. |
| Profile | All programs need the `compatibility` profile. |
| Order | Sky, opaque LODs, opaque chunks, deferred passes, translucent LODs, translucent chunks |
| Depth | LODs use their own depth buffers: `dhDepthTex0` with and `dhDepthTex1` without translucent LODs |
| Projection | `dhProjection` and `dhProjectionInverse`, with different near and far planes |
| Distance | `dhRenderDistance` in blocks |
| Attributes | `gl_Vertex`, `gl_MultiTexCoord2`, `gl_Normal`, `gl_Color`, `dhMaterialId` |
| Materials | `DH_BLOCK_*` macros, always defined |
| Detection | `DISTANT_HORIZONS` is defined while DH is installed and rendering |
| Textures | `dh_hasTexture()` and `dh_sampleTexture()` if `DISTANT_HORIZONS_TEXTURES` is defined (Iris 1.11.4) |
| Without `dh_terrain` | Iris draws no LODs. |

Two details are only visible in the source code:

- LOD programs blend with source alpha by default if they are translucent or generic. The
  patch turns that off for targets that hold data.
- Recent versions sort the render targets of LOD programs and remap the outputs to match.
  Versions 1.8.14 and 1.10.8 do neither. The pack's order of targets works in both cases.

## Vulkan

Since version 1.12, Iris can run packs on Minecraft's Vulkan backend. It rewrites each
program to GLSL 4.5 core, moves uniforms into shared blocks, assigns all resource numbers
and compiles the result to SPIR-V. A pack does not need separate code for this.

What this means for the patch, according to the Iris source:

- All uniforms and samplers that the patch declares are provided by Iris on both backends,
  or by the pack's own custom uniforms.
- Iris converts depth to the classic range from 0 (near) to 1 (far) when a program reads
  it. The names of the depth textures have to appear directly in the texture call, and
  they do.
- Texel positions are always taken from `gl_FragCoord.xy` and used on textures of the same
  size, so the direction of the vertical axis does not matter.

`tools/check_core.py` imitates the rewriting and compiles the result with the core profile
of an OpenGL driver. The step to SPIR-V and a real Vulkan driver are **not** covered.

## Design

**Reuse, do not rewrite.** A generated `dh_terrain.fsh` has a few defines and an
`#include` of the pack's forward program. It does not contain pack code, and the lighting
cannot drift apart from the original.

**Insert, do not replace.** All edits are marked insertions. This makes them verifiable
and keeps original code out of this repository. Where existing behaviour must change, the
insertion uses a macro. For example, `far` is redefined around the fog function only.

**Leave no trace without DH.** All GLSL insertions for DH are inside `#ifdef DISTANT_HORIZONS` or
`#ifdef VPDH_LOD`.

## Details

### Near and far terrain

LOD fragments closer than the render distance minus *LOD Overlap* are discarded. In the
overlap zone, chunks win because they are drawn later and use another depth buffer.

LOD water also has to test the main depth buffer. Otherwise it would cover chunks in front
of it. Chunk water in the overlap zone is discarded if LOD water at about the same distance
is already in that pixel. Without this, both layers would blend and form a bright band. The
test scene showed that band before the fix.

### Lighting

The vertex module fills the inputs of the forward program: light levels, normal, tint and
material. LODs skip the shadow map because it only contains loaded chunks. Sunlight on
LODs depends on the angle to the sun and, with light leak prevention, on sky light.

| DH material | Treated as |
| --- | --- |
| `WATER` | Water |
| `LEAVES` | Leaves |
| `LAVA`, `ILLUMINATED` | Strong light source |
| Other, opaque | Normal block |
| Other, translucent | Generic translucent block |

### Composite

For each pixel without an opaque chunk, the depth module reads both DH depth textures and
replaces the view positions. LOD water without anything behind it counts as very deep.

Fog uses the larger of the render distance and the DH distance. The Nether keeps its
original distance by default, because dense fog is part of its look there. LODs then fade
out soon after the render distance.

### Reflections

The pack's own trace runs first. If it finds nothing, a second trace follows the ray in the
DH projection with 24 steps (adjustable) of growing size and 5 refinement steps. Reflections that start
on an LOD only use the second trace.

### Anti-aliasing and motion blur

The passes expect depth in the main projection. The module calculates which depth value
gives the same distance there. It is slightly above 1, which the reprojection handles
correctly. The largest error between 192 and 1536 blocks was 0.21 % in 32-bit arithmetic.

## References that were not available

The task was to compare FastPBR 1.1 with FastPBR 2.0 and to study Potato Shaders. **This
was not possible**: no public repository with their source was found, and their downloads
could not be reached from the development environment. The design relies on the Iris
documentation, the Iris source and Vanilla Plus itself. The author's posts confirm the
general direction, but they contain no implementation details.

Iris' `dh_tester` example pack is All Rights Reserved. It was looked at for its file list
only.

The DH source code on GitLab could not be reached either. Statements about DH come from the
Iris source and from the DH release page.

## LOD textures that change in each frame

Iris 1.12.4 replaces the texture function of DH. DH calculates the derivatives of the block
position and only then takes its fractional part. Iris does it the other way round in
`dh_blockFaceUv`, so a derivative that crosses the border of a block is wrong. Once a pixel
covers about a block, almost all of them are, and the mipmap is random. The offset of the
anti-aliasing changes which one it is in each frame.

A pack cannot replace that function, and names that begin with `iris_` are refused.
`lod_texture.glsl` therefore calculates how many blocks a pixel covers from the position on
the LOD, and fades the texture into the LOD colour between 1/8 and 1/2 block per pixel.
DH stores textures relative to their average colour, so this is what the smallest mipmap
would show.

Average change of a pixel between two frames, in steps of 1/255, from
`tools/measure_flicker.py` with a noisy test texture and 1280 x 720 pixels:

| Distance in blocks | 192 to 256 | 256 to 384 | 384 to 768 |
| --- | --- | --- | --- |
| Without textures | 0.01 | 0.03 | 0.02 |
| Function of Iris (*Unfiltered*) | 1.19 | 1.24 | 3.13 |
| Function of DH | 0.97 | 0.87 | 0.08 |
| *More Detail* | 0.51 | 0.24 | 0.02 |
| *Steady* | 0.07 | 0.03 | 0.02 |
