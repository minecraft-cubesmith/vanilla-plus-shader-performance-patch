# Analysis of Vanilla Plus Shader 3.3

This page describes the parts of the pack that matter for Distant Horizons. It names
files and functions but does not reproduce code.

## Source

| Item | Value |
| --- | --- |
| Release | 3.3, published on 28 February 2025 |
| Archive | `VanillaPlus_v3.3.zip` from the GitHub release |
| Archive SHA-256 | `d14c6f0331a33d3dd16e613f3c98fc8e77b8707fc4f2544231b2468a69f51d2b` |
| Content SHA-256 | `9f497c9f932eb956e835e650c0c628774da030dd78938c7a09195b28234863ac` |

The content hash covers the names and contents of all files below `shaders/`. The patcher
uses it to accept archives that were repacked without changes. CurseForge and Modrinth
downloads were not compared.

## Frame

| Stage | Program | Role |
| --- | --- | --- |
| Shadow | `shadow`, `shadowcomp` | Warped shadow map of 128 blocks, coloured translucent shadows |
| Prepare | `prepare`, `prepare1` | Sky into a 256×256 texture, then onto the screen |
| Opaque | `gbuffers_*` | **Forward lighting**: colour is final apart from fog |
| Deferred | `deferred` | SSAO, or a plain copy if it is off |
| Translucent | `gbuffers_water` and others | Same forward program, separate colour target |
| Composite | `composite` | Optional reflection capture |
| Composite | `composite1` | Clouds, fog, water fog, translucency, reflections |
| Composite | `composite2` | Godrays, or a plain copy if they are off |
| Post | `composite9` to `composite15`, `final` | Anti-aliasing, lens effects, bloom, exposure, grading |

`world0`, `world1` and `world-1` hold short wrapper files. Most of them include a shared
program. The Nether has its own forward programs, and each dimension has its own
`composite1`.

## Render targets

| Target | Content |
| --- | --- |
| 0 | Scene colour |
| 1 | Normal, sky light, material number, specular data |
| 2 | Direct light and albedo, later the godray mask |
| 5 | Translucent colour, later bloom |
| 7 | Translucent tint |

## Properties that shaped the patch

1. **Lighting happens in the forward programs.** An LOD that runs through the same
   program gets the same lighting. Nothing has to be rewritten.
2. **Forward programs already support surfaces without a texture.** LOD programs use this
   path because LODs have a colour per vertex.
3. **`composite1` finds land by testing depth below 1.** LODs are not in the main depth
   buffer, so the pack takes them for sky. After it computes two view positions per pixel,
   it uses the depth values only for this test. Correcting positions and depths at that
   point is enough for clouds, fog, water, reflections and the godray mask.
4. **Fog is relative to the render distance**, so it has to be scaled.
5. **Temporal passes rebuild a position from depth.** An LOD would be placed on the far
   plane and move wrongly.

## Observations about the original

- `viewDist`, which fades water waves with distance, is declared in the forward vertex
  program but never written. Iris fills such outputs with zero, so chunk water has waves
  of full strength at every distance. The patch does not change this. LOD water starts
  with the same strength and fades beyond the render distance.
- The passes `deferred` and `composite2` run even if their effect is off. An
  [optional optimization](performance-analysis.md) deals with that.
