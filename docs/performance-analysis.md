# Performance analysis

This is a static audit of Vanilla Plus 3.3 with default settings unless stated otherwise.
Counts come from reading the code. **No frame rates were measured on a graphics card**, so
this page makes no FPS claims.

## Measurements

`tools/measure_passes.py`, Mesa 25.2.8 with the llvmpipe software renderer on two CPU
cores, 1280×720, median of 7 runs, 24 December 2026. These numbers show how much work
disappears. They do not show how many frames per second a GPU gains. Results of the same
pass varied by up to 80 % between runs of the tool, so only the ratio is meaningful.

| Pass | Original | Optimized |
| --- | --- | --- |
| Exposure, pass 1 (with bloom) | 41.8 ms | 14.2 ms |
| Exposure, pass 2 | 29.5 ms | 3.0 ms |
| Exposure, pass 3 | 29.5 ms | 3.7 ms |
| Sky texture | 5.0 ms | 2.8 ms |
| Chunk lighting | 42.9 ms | 36.6 ms |
| Idle SSAO pass | 5.6 ms | not run |
| Idle godray pass | 6.4 ms | not run |
| Main composite, cloud light 5 → 3 | 166.1 ms | 133.7 ms |
| Main composite, LOD reflections 24 → 12 | 39.5 ms | 36.4 ms |
| **Test frame, default settings** | 459.4 ms | 418.8 ms with unchanged image, 376.9 ms with cloud light 3 |

Version 0.6.0, whole test frame, shortest and median of 3 or 4 alternating runs:

| Configuration | View to the horizon | View to the sky |
| --- | --- | --- |
| Original | 488 / 507 ms | 493 / 494 ms |
| Options with unchanged image | 395 / 410 ms | 430 / 441 ms |
| … and two-step bloom | 380 / 398 ms | 392 / 414 ms |
| … and half-resolution clouds | 382 / 402 ms | 380 / 386 ms |
| … and 4 frames per cloud update | 373 / 386 ms | 379 / 380 ms |

Version 0.4.0, whole test frame, shortest and median of 3 alternating runs:

| Configuration | View to the horizon | View to the sky |
| --- | --- | --- |
| Original | 513 / 522 ms | 494 / 497 ms |
| Options with unchanged image | 417 / 451 ms | 409 / 425 ms |
| … and two-step bloom | 415 / 443 ms | 380 / 403 ms |
| … and half-resolution clouds | 403 / 438 ms | 373 / 392 ms |

Single passes in 0.4.0, median of 15 to 25 alternating runs, output identical:

| Pass | Without | With |
| --- | --- | --- |
| Clouds, view to the sky | 87.1 ms | 80.5 ms |
| Stars by day | 13.9 ms | 8.0 ms |
| Chunk lighting, shadow option | 51.5 ms | 41.5 ms |
| Chunk lighting, no reflection data | 48.2 ms | 40.8 ms |
| Water with custom normals | 82.6 ms | 81.9 ms |

All values up to 0.3.0 used a test scene that filtered the cloud texture. Iris does not
filter it, which makes clouds cheaper on a software renderer. The cloud times below are
therefore too high, and so are the savings of half-resolution clouds.

Version 0.3.0, whole test frame, shortest of 3 or 4 alternating runs:

| Configuration | View to the horizon | View to the sky |
| --- | --- | --- |
| Original | 518 ms | 504 ms |
| Options with unchanged image | 431 ms | 464 ms |
| … and half-resolution clouds | 429 ms | 409 ms |
| … or cloud light 3 instead | 439 ms | 437 ms |
| … and both | 419 ms | 397 ms |

Differences below about 5 % are within the noise.

An earlier run gave 436.7, 388.5 and 367.2 ms for the frame. The frame contains sky,
terrain, water and all full-screen passes, but no shadow map, entities or textures.

## Implemented, image unchanged

Each one is a switch on the *Performance* page.

### `skip-copy-passes`

| | |
| --- | --- |
| Problem | `deferred` (SSAO) and `composite2` (godrays) run even if their effect is off, and then only copy the scene. SSAO is off in the *Fast* and *Default* profiles, godrays are off in *Fast*. |
| Solution | Bind each pass to its option with `program.<name>.enabled`, which the pack already uses for depth of field and motion blur. |
| Expected impact | One full-screen pass less per disabled effect. Each reads and writes 8 bytes per pixel: about 33 MB per frame at 1920×1080 and 133 MB at 3840×2160, before compression. The gain is largest when memory bandwidth is the limit. |
| Visual difference | None |
| Risks | It relies on Iris swapping buffers correctly around disabled passes, which the pack already does elsewhere. Nothing reads the alpha channel of the scene. |
| Validation | `tools/check_equivalence.py` runs the passes on random input. |
| Result | Output equals input in all four cases. |

### `shadow-color-early-out`

| | |
| --- | --- |
| Problem | Each of the 4 shadow samples does 2 gathers and 4 colour reads. The colour only matters where a translucent block casts a shadow. |
| Solution | If the translucent shadow is not darker than the solid one in all four texels, the colour factor is 1. Return the interpolated solid shadow directly. |
| Expected impact | 8 instead of 24 texture reads per sunlit pixel without coloured shadows |
| Visual difference | None: the skipped factor is exactly 1. |
| Risks | It adds a branch. In scenes with a lot of stained glass or water, pixels pay for the branch and do all the reads as well. |
| Validation | `tools/check_equivalence.py` renders terrain with random solid and coloured shadows from four directions. |
| Result | No difference in any pixel |

### `skip-unused-sky`

| | |
| --- | --- |
| Problem | The upper half of the 256×256 sky texture holds a sky with clouds that only reflections read. It is rendered even if reflections are off, as in the *Fast* and *Default* profiles. |
| Solution | Return early in that half while reflections are off. |
| Expected impact | Up to 32,768 cloud ray marches less per frame, independent of the resolution |
| Visual difference | None. The texture is padded, so filtering never crosses into the other half. |
| Risks | A resource outside of the pack that reads this texture would see black. None is known. |
| Validation | `tools/check_equivalence.py` compares complete frames. |
| Result | Identical |

### `limit-exposure-passes`

| | |
| --- | --- |
| Problem | Automatic exposure shrinks the image in three passes. All run at full resolution and take 16 samples per pixel, but the next step only reads 1/16, 1/64 and 1/4096 of the pixels. |
| Solution | Return early outside of the area that is read, with a margin of 4 pixels. The bloom tiles in the first pass also skip the empty part of the screen. |
| Expected impact | About 47 texture reads less per screen pixel |
| Visual difference | None |
| Risks | Relies on the size of the areas in version 3.3. A new version needs a new check. |
| Validation | `tools/check_equivalence.py` runs all three passes on random input. |
| Result | Bloom and all exposure values that are read are identical. |

### `small-exposure-passes`

| | |
| --- | --- |
| Problem | Returning early still starts the shader for each pixel and writes a full-size buffer. On an RTX 5060 Laptop at 1920×1200, the three passes took 0.20 of 5.72 ms with bloom off. |
| Solution | `scale.composite12` to `14` in `shaders.properties` shrink the passes to 27, 14 and 3 % of the width and height. Without bloom, Iris does not make mipmaps for them either. |
| Expected impact | 0.09 instead of 3 screens of pixels with bloom off. With bloom on, the first pass stays, and so does the last one with Two-Step Bloom. |
| Visual difference | None |
| Validation | `tools/check_equivalence.py` runs the passes with random data outside of the smaller area, with and without bloom. |

### `upscaling-texture-reads`

| | |
| --- | --- |
| Problem | Temporal upscaling reads 25 texels per screen pixel: 9 colours, 9 depths, 5 filtered reads of the history and twice its alpha channel, which has the same value everywhere. On an RTX 5060 Laptop at 1920×1200, the pass took 0.45 of 6.09 ms. |
| Solution | Four gather reads return all depths, because only the smallest one is needed. The vertex stage reads the alpha channel once per frame. Two exponential functions replace nine. |
| Expected impact | 18 texel reads instead of 25. The nine colours and the history are still needed for the same image. |
| Visual difference | None, apart from the rounding of 16-bit numbers |
| Validation | `tools/check_upscaling.py` compares every frame of a sequence, still and in motion. |

### `cloud-texture-reads`

| | |
| --- | --- |
| Problem | Each cloud sample reads the texture four times, a fraction of a texel apart, to round the edges. The texture is not filtered, so away from texel borders all four are equal. Light steps also continue after the ray has left the clouds. |
| Solution | Read once if the sample is not next to a border. Leave the light loop above the clouds. |
| Expected impact | With the default rounding of 16, 88 % of the samples need 1 read instead of 4, or 1.4 on average |
| Visual difference | None |
| Risks | Relies on Iris using a nearest filter for textures of the game. Off for a rounding below 4, where most samples are near a border. |
| Validation | `tools/check_equivalence.py`, day and rain |

### `water-texture-reads`

| | |
| --- | --- |
| Problem | Three wave heights per pixel take four noise lookups each, with four texel reads per lookup. |
| Solution | A gather returns the four texels of one channel at once. |
| Expected impact | At most 24 gathers, and about 18 once the compiler drops the unused channel, instead of 48 reads. Only with *Custom Water Normals*. |
| Visual difference | None |
| Risks | Needs a 256×256 noise texture that repeats, which the pack also assumes. |
| Result | Identical image, no measurable gain on the software renderer |

### `skip-unused-work`

| | |
| --- | --- |
| Problem | Stars are calculated by day and then multiplied by zero. Terrain encodes light and colour for reflections even if reflections are off. |
| Solution | Return early, or write zero. At night, stop as soon as a pixel cannot be a star. |
| Expected impact | 5 noise reads per sky pixel by day, and the encoding of two colours per terrain pixel |
| Visual difference | None |
| Risks | The light data is only skipped in the Overworld, where nothing else reads it. |

### `skip-small-blur`

| | |
| --- | --- |
| Problem | Depth of field takes 60 samples with two texture reads each for every pixel, no matter how small the blur is. On an RTX 5060 Laptop at 1920×1200 it was the most expensive pass: 1.09 of 6.90 ms. With a field of view of 110 degrees, the blur is below one pixel unless something is one or two blocks away. |
| Solution | Return the pixel itself if its circle of confusion is smaller than half a pixel. |
| Expected impact | 120 texture reads less for such pixels. With a zoom, most of the cost stays. |
| Visual difference | Up to 0.06 % on average in the test scenes. Pixels with a larger blur are identical. |
| Validation | `tools/check_equivalence.py`, wide view, normal view and zoom |

### `fast-depth-of-field`

| | |
| --- | --- |
| Problem | Where depth of field does blur, for example with a zoom, `skip-small-blur` saves nothing: 60 samples with two reads each. |
| Solution | 8, 16 or 32 samples on a spiral, depending on the size of the blur. Each reads a smaller copy of the image (mipmap) whose pixels cover the gap to the next sample. Together with `skip-small-blur`, pixels blurred by less than half a pixel take 4 reads instead of none, which keeps their slight softness. |
| Expected impact | 4 to 64 texture reads per pixel instead of 120 (without colour dispersion) |
| Visual difference | Measured against 400 samples, strong blur is about as exact as with the 60 samples of the pack. Slight blur differs a little more, on hard edges. |
| Validation | `tools/check_equivalence.py`, zoom, objects next to the camera, wide view |

In 0.4.0, `shadow-color-early-out` also skips the second shadow map where the first one
is fully lit: 1 gather instead of 2 per sample in open sunlight.

## Implemented, nearly invisible

### `VPDH_FAST_BLOOM`

| | |
| --- | --- |
| Problem | Every pixel of the screen enlarges seven bloom images smoothly with four reads each, though six of them have at most an eighth of the resolution. |
| Solution | The last exposure pass adds these six up at a quarter of the resolution. The final pass reads the sum once, and only the sharpest image directly. |
| Expected impact | 5 instead of 28 reads per pixel, plus 24 reads for a sixteenth of the pixels. Needs one more full-size buffer (16 MB at 1920×1080). Up to 0.5.0, Iris also copied this buffer in every frame, because it was marked as permanent. |
| Visual difference | At most 0.25 of 255 in the test scene. Up to 20 of 255 on about 200 pixels beside artificial lights 5 to 40 times as bright as white. |
| Result | Both passes 127 → 67 ms |

These start switched off with `--optimize` and `--neutral`. The recommended settings use some of them.

### `VPDH_HALF_CLOUDS`

| | |
| --- | --- |
| Problem | Clouds are the most expensive part of the main composite pass: up to 15 steps with 24 texture reads each, for every pixel. |
| Solution | A new pass, `deferred1`, includes the pack's main composite program and stops after its cloud function. It writes to two buffers with half the width and height. The main pass combines the four nearest results, weighted by terrain distance. |
| Expected impact | One quarter of the cloud pixels, plus 8 texture reads per pixel. It costs two more buffers and one more program to compile. |
| Visual difference | `tools/measure_quality.py`: PSNR 55 to 58 dB averaged over 16 frames, 43 to 44 dB in single frames. |
| Limits | Within 16 blocks of the cloud layer single rays differ too much, so the pack's full resolution is used there. Water that lies inside the cloud layer can get hard cloud edges. |
| Risks | Anti-aliasing could keep some of the coarser noise. This needs a look in the game. The pass relies on Iris accepting lines before `#version` and using the last `RENDERTARGETS` comment, as its source does today. |
| Result | Cloud passes 69 → 65 ms towards the horizon, 88 → 80 ms towards the sky. The gain is small on a software renderer once the texture is not filtered. |

### `VPDH_CLOUD_INTERVAL`

| | |
| --- | --- |
| Problem | Clouds hardly change from one frame to the next, but are calculated again every time. |
| Solution | Of the tiles with 16×16 texels, only a half or a quarter is calculated per frame. The others look up where their piece of cloud was in the last frame. Pixels are calculated anyway if that place was outside of the screen or had other terrain in front, and everything is if the camera moves faster than one block per frame. New results are mixed with old ones, which reduces noise. |
| Expected impact | Up to three quarters of the remaining cloud steps. Iris has to copy both half-size buffers once per frame to keep them. |
| Visual difference | Single frames, compared with full clouds: 43.4 to 43.6 dB while standing or turning by 3° per frame, 42.9 to 43.0 dB while flying. Without the cache it is 42.8 to 43.3 dB. |
| Risks | The simulation has no real frame times or resource packs. The slow drift of the clouds is ignored between updates. |
| Result | Cloud pass 22 to 27 → 14 to 16 ms |

### `VPDH_SKIP_CAVE_SHADOWS`

| | |
| --- | --- |
| Problem | Shadows are filtered for blocks deep underground, where the sun cannot reach. |
| Solution | No direct light and no lookup where the sky light is 0. If the pack's *Lightleak Prevention* is on, the limit is the value up to which the pack removes direct light itself. |
| Expected impact | All shadow samples of such pixels. Surfaces under the sky gain nothing. |
| Visual difference | None on terrain with sky light. Sun that shines more than 15 blocks into a tunnel is lost, and light that leaks into caves disappears. |
| Result | Terrain pass without sky light 38 → 22 ms |

### Hidden clouds, part of `VPDH_OPT_CLOUD_READS`

| | |
| --- | --- |
| Problem | For terrain above the horizon the pack walks through all steps of the cloud ray below the clouds. The half-resolution option rebuilt clouds even for pixels that look at the ground. |
| Solution | Both stop if the ray leads away from the clouds, ends before them or reaches them beyond their maximum distance. |
| Visual difference | None, 25 of 25 frames with 5 camera heights and 5 angles are identical |
| Result | Main composite with half-resolution clouds: 37.3 to 27.2 ms towards the ground, 35.4 to 30.5 ms towards the horizon. With full clouds no difference beyond noise on the software renderer. |

### `VPDH_CLOUD_MAP`

| | |
| --- | --- |
| Problem | Clouds are calculated for every pixel in every frame, also right after the same cloud left the screen. |
| Solution | `prepare3` stores clouds in 5 maps of 512 x 512 texels that lie in the cloud layer and drift with it. They reach 64 to 1024 blocks. Every frame draws one strip, half as often for each next map. A pixel uses the map only if the view through the layer has shifted by less than a texel and the light is the same, else it is calculated as before. |
| Visual difference | PSNR 50 to 52 dB while standing, 46 dB for a map drawn 4 blocks away. Half-resolution clouds have 56 dB. |
| Result | Main composite with full clouds 77 to 36 ms and 104 to 43 ms, plus 5 to 6 ms for the strip |

### `VPDH_HALF_REFLECTIONS`

| | |
| --- | --- |
| Problem | With reflections on, tracing rays on water takes about 25 of the 35 ms that they add. |
| Solution | The unused slot `composite` traces one of four pixels and stores the place that was hit. The main pass shifts it and reads the colour in full resolution. |
| Visual difference | PSNR 44 to 45 dB against 56 dB for the noise of the original |
| Result | 56 to 44 ms, 56 to 46 ms and 60 to 51 ms for three view angles, both passes included |

With `VPDH_REFLECTION_REUSE`, a ray keeps its length from the last frame. One depth read tells
whether it still ends at a surface, and a second one corrects it. Rays that hit nothing are
traced again while the camera turns. The trace pass takes 12 to 7 ms while standing, walking
or flying straight ahead and 13 to 11 ms while turning. Compared with new rays in every
frame, single frames lose 0.2 to 0.6 dB, or 2.6 dB in fast flight.

**Rejected:** ending rays at the build limit. The image and the time stayed the same.

## Implemented, unproven speed

Each of them alone gives the same image, but was not faster on the software renderer, where vertices
are unusually expensive. They stay off until someone measures them on a graphics card.

### `VPDH_LOD_FACES`

| | |
| --- | --- |
| Problem | The LOD pass is the largest one in the test frame (42 %). It repeats the whole lighting calculation for every pixel, though a face has one colour, normal and light level. |
| Solution | The vertex stage loads the pack's forward program as a function and passes the finished light on. A pixel only clips and applies the texture. |
| Visual difference | At most 0.00012 in linear colour. With LOD textures, emission follows the colour of the face instead of the pixel. |
| Result | 32 → 27 ms with faces of 32 blocks, 174 → 214 ms with faces of 8 blocks, where the scene has more vertices than pixels |

### `VPDH_LIGHT_CACHE`

| | |
| --- | --- |
| Problem | Every vertex calculates the light colours of the frame again. |
| Solution | The pass `prepare2` stores them in four texels. Overworld only, the other dimensions use constants. |
| Visual difference | None |
| Result | No gain on the software renderer |

### Both together: a light table

| | |
| --- | --- |
| Problem | With light per face, every LOD vertex still runs the whole lighting code. Long LOD distances have millions of vertices. |
| Solution | The light of a face depends on 16 levels of sky light, 16 of block light and the angle to the sun, and the angle only scales one term. `prepare2` therefore calculates 6 tables of 16 x 18 texels with the pack's own code, one per range of distance, and a vertex reads two of them. Glowing blocks read two more. Overworld only. |
| Visual difference | At most 0.17 % of the brightest value, from the 16-bit colour buffer and the interpolated glow |
| Result | LOD pass with 1.3 million vertices: 131 ms per pixel, 136 ms per face, 101 ms with the table. With 3 million: 267, 285 and 217 ms. Software renderer, median of 7. |

Each table is kept for *seconds x chunks / 32*, up to a maximum, unless the light changes
by more than 0.5 % in any colour (2 % of the brightness before 0.14.0). **This interval saves nothing measurable**: one table in every frame took
0.9 ms, and the pass with intervals takes 1.0 ms, because it still has to copy old texels.
It exists because a user asked for it.

### Updating distant light less often

LODs do not use the shadow map, and the rest of their light is constant per face. Keeping
old results would save nothing on top of the options above and could lag behind the sun.
For chunks the expensive part is the shadow map. Iris clears and draws it in every frame,
and a shader pack cannot skip that or limit it to regions.

### Fewer LOD vertices

A shader pack cannot reduce them. Iris sends the complete buffers of Distant Horizons, and
the vertex program only runs after that. It could move a vertex out of the picture, which
saves its pixels but not the vertex. The mod Horizon Cache 0.2.0 does it where it is
possible: it does not send faces that point away from the camera.

## Upscaling

`VPDH_UPSCALER` and `VPDH_RENDER_SCALE`. The scene fills the lower left corner of the
buffers. Iris' `scale.<program>` directive shrinks the viewports of the passes before the
upscaler, vertices are moved to the corner, and reads from the buffers are converted.
The FSR mode runs the anti-aliasing of the pack in the corner and then EASU. The TAAU mode
replaces both with one pass.

`tools/measure_upscaling.py` compares each mode with a supersampled image of the test
scene (PSNR, higher is closer). The full resolution reaches 37.9 dB standing still and
35.6 dB while moving.

| Scale | FSR 1, still | TAAU, still | FSR 1, moving | TAAU, moving |
| --- | --- | --- | --- | --- |
| 50 % | 32.1 dB | 34.4 dB | 30.8 dB | 32.6 dB |
| 67 % | 33.8 dB | 36.5 dB | 32.6 dB | 33.8 dB |
| 75 % | 34.8 dB | 37.4 dB | 33.3 dB | 34.2 dB |
| 85 % | 35.5 dB | 38.1 dB | 34.1 dB | 34.9 dB |

The speed was not measured on a graphics card. The software renderer spends most of its
time on vertices, so its times say nothing about it.

## Implemented, adjustable quality

| Option | Reason | Visual effect |
| --- | --- | --- |
| Cloud Light Quality, 2 to 5 | Each cloud sample takes 20 texture reads for light and 4 for density. | Coarser shading. The step size adapts, so the overall brightness stays similar. |
| LOD Reflection Quality, 8 to 32 | Limits the second reflection trace of the DH patch | Gaps in reflections of thin or distant LODs |

## Tried and removed

| Idea | Result |
| --- | --- |
| Two shadow samples beyond 48 blocks | No measurable gain, more noise |
| No waves on distant LOD water | No measurable gain |
| Godrays at half resolution | 46 → 30 ms while looking at the sun, but 11 → 16 ms otherwise, because it needs one more pass |
| Bilinear instead of bicubic bloom lookups | 105 → 85 ms with one of seven levels and 35 ms with all, but errors of up to 0.4 to 0.5 (of 1) next to very bright lights |

## Identified, not implemented

| Area | Finding | Why not |
| --- | --- | --- |
| Cloud steps | Up to 15 steps per pixel | Fewer steps change the look. *Samples* on the Clouds page already controls this. |
| Bloom tiles | Up to 37 samples per tile pixel | A different kernel would change the look. |
| Water normals | 48 texel reads per water pixel (*Fancy* profile) | Gather operations could reduce this, but depend on how the noise texture is wrapped and filtered. |
| Light colours | Calculated per vertex, though they are the same for the whole frame. Removing them cut the LOD pass from 179 to 131 ms on the software renderer, where vertices are unusually expensive. | Custom uniforms could do it once, but would need a rewrite of the colour presets and could round differently. |
| Reflection data | Encoded for each pixel even if reflections are off | Only saves arithmetic. The target is written anyway. |
| Shadow map edges | Pixels outside of the shadow map are still filtered | An early exit could change the border. Not proven to be safe. |
| Anti-aliasing | 11 texture reads per pixel | All are needed. |
| Exposure | A loop in the vertex stage reads about 435 texels at 1920×1080, for 4 vertices | Too small to matter |
| Smaller colour formats | The scene uses 8 bytes per pixel. R11F_G11F_B10F would need 4. | Less blue precision can cause bands in the sky. A software renderer cannot measure bandwidth. |
| Shadow distance | The map covers 128 blocks. Iris draws up to its slider, 32 chunks by default. | Already a setting: 8 chunks are enough. Setting it in the pack would lock the slider. |
| Unused bloom image | An eighth image is calculated, but not read | It covers fewer than 1 in 100,000 pixels. |
| Repeated maths | Small redundant expressions, such as a power of 1 | Compilers remove them. |

Existing settings with a large effect are cloud samples, shadow resolution, shadow filter
iterations and reflections. *Normalmaps* can be turned off if your resource pack has none.

## Cost of the DH patch

These are upper limits per pixel, in texture reads. The cost of drawing the LOD geometry
depends on the DH settings and is not included.

| Where | Extra reads |
| --- | --- |
| Opaque LOD | None without LOD textures. Shadow reads are skipped. |
| Translucent LOD | 1 |
| Chunk water | 2 |
| `composite1`, opaque chunk | 0 |
| `composite1`, sky, LOD or chunk water over LODs | 2 |
| Anti-aliasing, motion blur | 2 each, for sky and LOD pixels only |
| Reflections without a hit in the pack's trace | 30 at the original quality, only with screen-space reflections |

The DH shadow pass is off, because Iris would draw all LODs into the shadow map.

## Benchmark procedure

Compare these archives:

1. The original shader, DH rendering off
2. The patched shader, DH rendering off
3. The patched shader, DH rendering on
4. The patched shader with `--optimize`, DH rendering on

You can also switch the options in the game, without changing the archive.

Also compare them while DH is off. That isolates the
optimizations from DH.

Keep the world, position, view direction, time, weather, resolution, render distance, DH
settings and shader profile the same. Turn VSync and frame limits off. Wait until chunks
and LODs have loaded, then record at least 60 seconds with a tool such as
[PresentMon](https://github.com/GameTechDev/PresentMon) or
[MangoHud](https://github.com/flightlessmango/MangoHud). Repeat each run three times.

| Configuration | Average FPS | 1 % low | Frame time | GPU load | VRAM |
| --- | --- | --- | --- | --- | --- |
| 1 | not measured | | | | |
| 2 | not measured | | | | |
| 3 | not measured | | | | |
| 4 | not measured | | | | |

Configurations 1 and 2 should be equal, because the programs are identical without DH.
