# Vanilla Plus – Distant Horizons Patcher

An unofficial tool that adds [Distant Horizons](https://modrinth.com/mod/distanthorizons)
support to **your own copy** of
[Vanilla Plus Shader](https://modrinth.com/shader/vanilla-plus-shader) 3.3 by RRe36,
for use with [Iris](https://modrinth.com/mod/iris).

This repository contains no part of Vanilla Plus. It is an independent project. It is
not affiliated with, endorsed by or supported by RRe36, Iris or Distant Horizons. Please
do not send problems with patched shaders to them.

> **Status: 0.18.0, tried once in Minecraft.** Version 0.2.0 loaded and ran on Minecraft
> 26.4.1 with DH 3.5.0, Vulkan and an NVIDIA card. The options that are new since
> 0.3.0 have not been tried in the game. Every shader program compiles and
> links on a real OpenGL driver, and test scenes render correctly outside of the game.
> See [what has been verified](#requirements-and-compatibility).

## Contents

- [Project overview](#project-overview)
- [Why a patcher?](#why-a-patcher)
- [Requirements and compatibility](#requirements-and-compatibility)
- [Installation and usage](#installation-and-usage)
- [Patch modifications](#patch-modifications)
- [Performance optimizations](#performance-optimizations)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Development](#development)
- [Credits and references](#credits-and-references)
- [License](#license)

## Project overview

Distant Horizons (DH) draws simplified terrain, called LODs, far beyond the normal
render distance. While a shader pack is active, Iris only draws LODs if the pack has
programs for them. Vanilla Plus 3.3 has none, so LODs disappear when you enable it.

The patcher adds these programs and connects LODs to the rest of the pack:

- LODs use the pack's own lighting code, so sunlight, colour presets and colour
  settings apply to them as they do to chunks.
- LOD water uses the pack's water colour, waves, water fog and reflections.
- Distance fog stretches to the DH render distance.
- Clouds, godrays, reflections, anti-aliasing and motion blur know where LODs are.
- It covers the Overworld, the End and the Nether.
- A *Performance* page in the shader settings offers extra speed. Each option can be
  switched in the game.

Without DH, or with DH rendering switched off, the shader programs are identical to the
original after preprocessing.

## Why a patcher?

Vanilla Plus is **All Rights Reserved**. You can read its source code, but that does not
make it open source: an open-source license would grant everyone the right to change and
redistribute it, and this one does not. According to the
[license terms](https://rre36.com/copyright-license) and the `LICENSE` file in version
3.3:

- Private modifications are allowed without asking (section 2).
- Redistributing the pack is only allowed through the author's official links
  (section 1).
- Publishing a modified version needs the author's explicit permission (sections 2
  and 3).
- Using parts of the source code in another project needs permission too (section 4).

This is why the project does not offer a ready-made shader. You download the original
from an official source, and the patching happens only on your computer. The tool never
uploads anything and needs no internet connection.

**The generated archive is a private modification. Do not upload or share it.**

### Open legal questions

A patcher is not automatically authorized just because it does not contain the shader:

- The license does not mention patches or patching tools, and the author has not
  commented on this project.
- The patch refers to file, function and variable names of the original, and it is
  written to work with that code. Whether that needs permission can depend on the
  country and the circumstances.
- The author can change the license at any time (section 6).

If you publish or fork this project, consider asking RRe36 for permission first. If the
author objects, please respect that. This section is information, not legal advice.

## Requirements and compatibility

| Component | Version | Status |
| --- | --- | --- |
| Python | 3.11 or newer | Tests pass on 3.11, 3.12 and 3.13 (Linux). CI is set up for 3.11 and 3.14. |
| Vanilla Plus Shader | 3.3 | **Verified**: official archive from GitHub, checked by hash |
| Minecraft | 26.4 and 26.4.1 | 26.4.1: version 0.2.0 ran for one user. 26.4: **untested**. |
| Fabric Loader | Version required by Iris | Target, **untested** |
| Iris | 1.12.5 | Target, **untested**. Interfaces checked in the source of branch `26.4`. |
| Sodium | 0.9.4 | Target, **untested** |
| Distant Horizons | 3.5.0, or 3.4.1 on Minecraft 26.4 | 3.5.0: version 0.2.0 ran for one user. 3.4.1: **untested**. |
| OpenGL backend | 4.0 or newer | All programs compile on Mesa 25.2 (OpenGL 4.5) |
| Vulkan backend | Minecraft 26.4 and newer with Iris 1.12 | *Expected*; see the note below |

*Verified* means that it was tested. *Expected* means that documentation or source code
suggests that it works. *Untested* means that nobody has run it in the game yet.

**Notes, checked on 24 December 2026**

- Distant Horizons 3.5.0 was released on this day with support for 26.4.1. Its Modrinth
  page lists 26.4.x. Version 3.4.1 only lists 26.4.
- Iris 1.12.5 for Fabric is published for 26.4 and 26.4.1.
- **Vulkan**: Iris translates shader packs itself, so the pack does not need separate
  Vulkan code. The patch uses only interfaces that Iris provides for both backends. All
  programs also compile in the strict GLSL 4.5 core form that Iris creates before it
  generates SPIR-V. They were not compiled to SPIR-V or run on a Vulkan driver.
- The patch does not use the new block ID interface of DH 3.5.0, because Iris has to
  support it first.
- Older versions are expected to work if Iris supports DH programs. The DH code of Iris
  1.8.14 (Minecraft 1.21.1) and 1.10.8 (1.21.11) offers the same interface. LOD textures
  need Iris 1.11.4 or newer.
- OptiFine cannot draw LODs. The patch leaves the pack's OptiFine code unchanged, but
  patched archives were not tested there.

## Installation and usage

### 1. Get the patcher

Install [uv](https://docs.astral.sh/uv/). Download this repository as a ZIP archive and
extract it, or clone it with Git. Then open a terminal in the extracted folder.

There is nothing else to install. `uv run` creates a virtual environment in the `.venv`
folder of the project and leaves your system Python alone. If you have no suitable
Python, uv downloads one for its own use. Delete the project folder to remove the tool.

<details>
<summary>Without uv</summary>

You need [Python](https://www.python.org/downloads/) 3.11 or newer. The tool has no
dependencies, so you can run it without installing it. On Linux and macOS:

```bash
PYTHONPATH=src python3 -m vanilla_plus_dh --help
```

In PowerShell on Windows:

```powershell
$env:PYTHONPATH = "src"
py -m vanilla_plus_dh --help
```

Use this form in place of `uv run vanilla-plus-dh` below.

</details>

### 2. Download Vanilla Plus

Download version 3.3 from an official page and **do not extract it**. The author prefers
the first two:

- [CurseForge](https://www.curseforge.com/minecraft/shaders/vanilla-plus-shader)
- [Modrinth](https://modrinth.com/shader/vanilla-plus-shader/version/3.3)
- [GitHub](https://github.com/rre36/VanillaPlusShader_Mirror/releases/tag/3.3)

### 3. Install the mods

Install Fabric Loader, [Iris](https://modrinth.com/mod/iris),
[Sodium](https://modrinth.com/mod/sodium) and
[Distant Horizons](https://modrinth.com/mod/distanthorizons) for the same Minecraft
version. Start the game once without a shader and check that LODs appear.

### 4. Run the patcher

```bash
uv run vanilla-plus-dh \
    --input "VanillaPlus_v3.3.zip" \
    --output "Vanilla Plus 3.3 DH.zip"
```

On Windows, write the command on one line:

```text
uv run vanilla-plus-dh --input "VanillaPlus_v3.3.zip" --output "Vanilla Plus 3.3 DH.zip"
```

The tool checks the version, applies the edits, verifies them, writes the new archive
and prints what it changed. Your original file is never modified.

| Argument | Meaning |
| --- | --- |
| `--input ZIP` | Original archive. Required. |
| `--output ZIP` | Archive to create. Default: `<input> DH.zip` next to the input. |
| `--optimize` | Switch on the [optimizations](#performance-optimizations) that keep the image unchanged. |
| `--skip-optimization NAME` | With `--optimize`, leave one switched off. Repeatable. |
| `--dry-run` | Run every step and check, but write nothing. |
| `--overwrite` | Replace the output if it exists. The input is always protected. |
| `--show-diff` | Print a diff. It quotes the original shader, so do not publish it. |
| `--verbose` | Log every step. |
| `--version` | Print the version of the patcher. |

The exit code is 0 on success, 1 if patching failed and 2 for wrong arguments.

### 5. Enable optimizations (optional)

```bash
uv run vanilla-plus-dh \
    --input "VanillaPlus_v3.3.zip" \
    --output "Vanilla Plus 3.3 DH Optimized.zip" \
    --optimize
```

This only changes which options start switched on. Every patched archive has the
*Performance* page, so you can also change them later in the game.

### 6. Install and select the shader

1. Copy the generated archive into the `shaderpacks` folder of your Minecraft folder. Do
   not extract it. The default Minecraft folder is `%APPDATA%\.minecraft` on Windows,
   `~/Library/Application Support/minecraft` on macOS and `~/.minecraft` on Linux.
2. In the game, open **Options → Video Settings → Shader Packs**.
3. Select the patched pack and choose **Apply**.

To keep your settings, copy the original pack's settings file in `shaderpacks` and rename
the copy to match the new archive, for example from `VanillaPlus_v3.3.zip.txt` to
`Vanilla Plus 3.3 DH.zip.txt`. All original options keep their names and values.

### 7. Check that it works

- Terrain continues beyond your render distance, and fog hides only the far end of it.
- The shader settings have the pages **Distant Horizons** and **Performance** at the end of
  the main screen.
- If you turn DH rendering off in the DH settings, the fog returns to its original
  distance.
- The game log has no shader errors.

The [manual test checklist](docs/manual-testing.md) covers more cases.

### Settings added by the patch

| Setting | Default | Effect |
| --- | --- | --- |
| LOD Overlap | 16 blocks | Zone where chunks and LODs are both drawn |
| LOD Textures | On | Block textures on LODs, if Iris and DH provide them |
| Distant LOD Textures | Steady | Where a texture fades into the colour of its block. *Steady* stops LOD faces from changing in each frame, *More Detail* keeps textures a little longer, *Unfiltered* is what Iris does |
| LOD Reflections | On | LODs in reflections. Needs *Reflections* and *Screenspace Reflections*. |
| Clear Nether Fog | Off | Stretches Nether fog to the DH distance |

They are on the **Distant Horizons** page. Everything about speed, for LODs too, is on the
separate **Performance** page, which is described [below](#performance-optimizations). The
texts are available in English and Spanish.

The pack's own fog settings still apply. They are relative to the visible distance, so
the same values now cover a longer range.

### 8. Go back to the original

Select the original archive in the shader list. You can delete the patched archive at any
time. Nothing else on your computer was changed.

## Patch modifications

Changes to original files are **insertions only**. Each one sits between
`[VPDH:BEGIN …]` and `[VPDH:END …]` comments. After patching, the tool removes these
blocks from a copy and checks that the result equals the original byte for byte.

### Required for Distant Horizons

**Created files**

| File | Purpose and technical reason | Effect |
| --- | --- | --- |
| `shaders/world0/dh_terrain.*`, `world1/…`, `world-1/…` | Iris draws opaque LODs with this program and draws none without it. One vertex and one fragment stage per dimension. | LODs become visible. Cost depends on DH settings. |
| `shaders/world0/dh_water.*`, `world1/…`, `world-1/…` | Program for translucent LODs, mainly water | Distant water |
| `shaders/lib/vpdh/settings.glsl` | Options shown in the game | None by itself |
| `shaders/lib/vpdh/lod_vertex.glsl` | Turns DH vertex data into the inputs of the pack's lighting code | LODs are lit like chunks |
| `shaders/lib/vpdh/lod_table_vertex.glsl`, `lod_table_surface.glsl` | Optional LOD programs that read finished light from a table, Overworld only | Less work per vertex and pixel |
| `shaders/lib/vpdh/lod_surface.glsl` | Removes LODs that real chunks cover, applies LOD textures and opacity, skips the shadow map | LODs have no cast shadows |
| `shaders/lib/vpdh/chunk_translucent.glsl` | Stops chunk water from blending over LOD water that is already there | Avoids a bright band in the overlap zone |
| `shaders/lib/vpdh/composite_depth.glsl` | Combines both depth buffers, which use different projections | Two extra depth reads for sky and LOD pixels |
| `shaders/lib/vpdh/composite_reflection.glsl` | Traces reflections in the DH depth buffer when the pack's trace finds nothing | Up to 30 extra depth reads for such pixels, adjustable |
| `shaders/lib/vpdh/reprojection.glsl` | Converts LOD depth into the main projection | Less ghosting on LODs |
| `vpdh-manifest.json` | Identifies a patched archive | None |

**Modified files**

| File | Change and technical reason | Effect |
| --- | --- | --- |
| `shaders/program/gbuffer/forward.fsh` | Loads one of the two surface modules and calls it before the colour is linearised | None for chunks, except in the water overlap zone |
| `shaders/program/gbuffer/DIM/forward.fsh` | Same change for the Nether | Same |
| `shaders/world0/composite1.fsh`, `world1/…`, `world-1/…` | Loads the depth and reflection modules, replaces "sky" positions by LOD positions, and scales the fog distance | Fog, water, clouds, godrays and reflections include LODs |
| `shaders/program/post/temporal.fsh` | Uses the real LOD distance to find the previous position | Sharper LODs while moving |
| `shaders/program/post/lens1.fsh` | Same for motion blur | Correct blur on LODs |
| `shaders/shaders.properties` | Turns off blending where LOD programs write data and turns off the DH shadow pass. Adds the settings page. | No LOD shadow cost |
| `shaders/lang/en_US.lang` | Names of the new settings | Text only |

`shaders/lang/es_ES.lang` is created with the same texts in Spanish. No file is
deleted. The GLSL changes in this section only exist while Iris defines `DISTANT_HORIZONS` or
inside LOD programs. [DH integration](docs/dh-integration.md) explains the design.

### Performance options

These are independent of Distant Horizons, except for *LOD Reflection Quality*. The code
is in every patched archive, but does nothing while the options have their original
values.

| File | Type | Change |
| --- | --- | --- |
| `shaders/lib/vpdh/optimizations.glsl` | Created | The options and their defaults |
| `shaders/shaders.properties` | Modified | Ties two passes to their option, adds the settings page |
| `shaders/program/gbuffer/forward.fsh` | Modified | Early return in the shadow lookup, optional skip in caves |
| `shaders/program/deferred/skyboxPrep.fsh` | Modified | Skips the half of the sky texture that only reflections use |
| `shaders/program/post/bloom.fsh` | Modified | Limits exposure and bloom to the area that is used |
| `shaders/program/post/exposureDownscale.fsh` | Modified | Same for the next two exposure passes, first step of two-step bloom |
| `shaders/lib/vpdh/clouds_upscale.glsl`, `shaders/world0/deferred1.*` | Created | Optional half-resolution cloud pass, which includes the pack's own cloud code |
| `shaders/lib/vpdh/clouds_map*.glsl`, `shaders/world0/prepare3.*` | Created | Optional map of the clouds around the camera |
| `shaders/lib/vpdh/reflection_trace.glsl` | Created | Optional half-resolution reflection rays |
| `shaders/world0/composite.*` | Modified | Runs that trace while the pass is not used for Reflection Capture |
| `shaders/lib/vpdh/clouds_skip.glsl` | Created | Finds pixels that cannot show a cloud |
| `shaders/lib/vpdh/clouds_cache.glsl` | Created | Optional reuse of clouds from the last frame |
| `shaders/lib/vpdh/bloom_combine.glsl` | Created | Optional two-step bloom |
| `shaders/program/grade/grading.fsh` | Modified | Reads it if it is on |
| `shaders/lib/atmos/waterWaves.glsl` | Modified | Optional noise lookup with gathers |
| `shaders/program/deferred/skyboxApply.fsh` | Modified | Optional early return for invisible stars |
| `shaders/world0/composite1.fsh` | Modified | Uses that pass if it is on |
| `shaders/lib/vpdh/upscaling.glsl`, `upscale_*.glsl` | Created | Upscaling options, FSR 1 and temporal upscaling |
| `shaders/world*/composite8.*` | Created | Runs the anti-aliasing of the pack at the lower resolution before FSR 1 |
| `shaders/lib/head.glsl`, all programs that draw the scene, `composite1`, `composite2`, `ssao`, `capture`, `temporal`, `lens0`, `lens1`, `grading`, `final` | Modified | Use the corner of the buffers that upscaling fills |
| `shaders/lib/atmos/clouds.glsl` | Modified | Makes the number of cloud light steps adjustable, avoids repeated reads |

## Performance optimizations

Open the shader settings and choose **Performance**. Iris reloads the
shader when you apply a change.

**These keep the image unchanged, except for the last two, which are nearly invisible.** They are off by default and on with `--optimize`.

| Setting | Command-line name | What it saves |
| --- | --- | --- |
| Skip Idle Passes | `skip-copy-passes` | SSAO and godray passes that run although the effect is off |
| Faster Shadows | `shadow-color-early-out` | Shadow colour lookups where no glass or water tints the light, and the second shadow map in full shadow |
| Skip Unused Sky | `skip-unused-sky` | The reflected sky with its clouds, while reflections are off |
| Faster Exposure | `limit-exposure-passes` | About 47 texture reads per pixel whose result nothing uses |
| Faster Temporal Upscaling | `upscaling-texture-reads` | Upscaling with TAAU reads 18 instead of 25 texels per pixel. The result is the same. |
| Smaller Exposure Passes | `small-exposure-passes` | Three full-screen passes that measure brightness only draw the corner that is read, and the smaller copies of the image that only bloom needs are skipped. Saves most with bloom off. |
| Faster Clouds | `cloud-texture-reads` | About two thirds of the cloud texture reads, which return the same value again, and all cloud work for pixels that look away from the clouds or have terrain in front of them |
| Faster Water Waves | `water-texture-reads` | Reads the wave noise with 18 gathers instead of 48 texel reads (custom water normals only) |
| Skip Unused Work | `skip-unused-work` | Stars by day, and reflection data while reflections are off |
| Skip Invisible Blur | `skip-small-blur` | Depth of field where it blurs by less than half a pixel. This one changes the image, but by less than that. |
| Cheaper Depth of Field | `fast-depth-of-field` | Depth of field takes 4 to 32 larger samples, depending on the blur, instead of 30 to 60. This one changes the image slightly where it is strongly blurred. |

**These change very little.** They always start switched off.

| Setting | What it saves | What can look different |
| --- | --- | --- |
| Two-Step Bloom | 23 of 28 bloom reads per pixel | Nothing that an 8-bit screen can show, except next to extremely bright lights |
| Half-Resolution Clouds | Three quarters of the cloud pixels | Slightly softer cloud edges. Within 16 blocks of the cloud layer nothing changes. |
| Frames per Cloud Update | With half-resolution clouds, a half or three quarters of the cloud tiles in each frame. They are looked up in the last frame instead. | Clouds react up to 4 frames late to changes of the light |
| Cloud Map | Keeps the clouds around the camera, on screen or not. Only a small strip is calculated per frame. | Not together with *Reflection Capture*. Slightly softer clouds. While flying fast, clouds are calculated as before. |
| Frames per Cloud Map Update | How often clouds within 64 blocks are updated. Each doubling of the distance doubles it, up to 16 times. | Higher values react later to changes |
| Half-Resolution Reflection Rays | Three quarters of the reflection rays on water. Not together with *Reflection Capture*. | Edges of distant reflections are a little coarser |
| Reuse Reflection Rays | Moves the rays of the last frame and checks them with one or two depth reads. Needs *Half-Resolution Reflection Rays*. | Reflections of things that move can lag by a few frames |
| Frames per Reflection Update | How often water within 32 blocks is traced again. Each doubling of the distance doubles it, up to 8 times. | Higher values make that lag longer |
| No Shadow Lookup in Caves | All shadow samples on blocks without sky light | Very low sun no longer reaches deep into tunnels |

**Upscaling** draws the scene with fewer pixels and enlarges it before depth of field, bloom
and grading. It starts switched off. The interface of the game always keeps its full
resolution.

| Setting | Values | Effect |
| --- | --- | --- |
| Upscaling | Off, FSR 1, TAAU | *FSR 1* enlarges each finished frame. It is softer, but cannot leave trails of its own. *TAAU* spreads samples over several frames. It is sharper, needs a few frames after a turn, and always uses TAA. |
| Render Resolution | Slider from 50 to 100 % | Width and height of the scene. 50 % is a quarter of the pixels, 67 % is 45 % and 75 % is 56 %. At 100 % only the anti-aliasing changes. |

The sharpening of the pack gets stronger while upscaling is on. Vertices, the shadow map,
cloud map and everything after the upscaler cost the same as before, so the frame rate
grows less than the number of pixels falls. With a frame limit it does not grow at all.

**These depend on the graphics card.** They always start switched off, because a software
renderer cannot tell whether they help. Compare them in the game.

| Setting | What it does | What can look different |
| --- | --- | --- |
| LOD Light per Face | Lights distant terrain once per block face instead of for every pixel. Together with the next option, faces only look their light up in a table. | Glow of textured LODs of lava and lamps varies less within a block |
| Light Colour Cache | Calculates the colours of sun, sky and block light once per frame instead of for every vertex. With *LOD Light per Face* also tables with all light levels of LODs, every few seconds. | LOD light can be up to 0.5 % behind |

How often the table with all LOD light is updated can be set too. LODs that change and
sudden changes of the light always show at once.

| Setting | Default | Effect |
| --- | --- | --- |
| LOD Light Update at 32 Chunks | 5 s | Time between updates of the LOD light. At other distances it is this value × chunks / 32. |
| Longest LOD Light Update | 10 s | Upper limit for that time |

**These trade quality for speed.** They always start with the original quality.

| Setting | Original | Effect of lower values |
| --- | --- | --- |
| Cloud Light Quality | 5 | Cloud shading gets a little coarser |
| LOD Reflection Quality | 24 | Reflections of LODs can have gaps |

**No FPS gain has been measured on a graphics card.** On a software renderer, the
options that keep the image reduced the time of a test frame with default settings by
17 to 19 %, or 14 % when comparing medians. Tests confirmed that the image is identical.
With two-step bloom it was 19 to 23 %. How much a real GPU gains
depends on what limits it. The [performance analysis](docs/performance-analysis.md) has
all measurements, the rejected ideas and a benchmark procedure.

**Outside of the shader:** set *Max Shadow Distance* in the video settings to 8. The
shadow map of the pack only covers 128 blocks, but Iris draws up to 32 chunks into it by
default. Only long shadows of distant mountains at sunrise and sunset can get lost.

## Troubleshooting

| Problem | Solution |
| --- | --- |
| `Unknown or modified shader` | Use the unmodified 3.3 download. Other versions are not supported. If you have an official 3.3 download, open an issue with the two hashes from the message, but **do not attach the shader**. |
| `it was zipped inside an extra folder` | Use the original ZIP. The `shaders` folder has to be at the top level. |
| `This archive is already patched` | Use the original download as the input. |
| `Output already exists` | Choose another name or add `--overwrite`. |
| `Failed to spawn: vanilla-plus-dh` | Run the command in the project folder, where `pyproject.toml` is. |
| `No module named vanilla_plus_dh` | Without uv, set `PYTHONPATH` to `src` as shown in step 1. |
| No LODs with the shader | Check that they appear without a shader and that DH rendering is on. Then reload the shader. |
| Gap between chunks and LODs | Raise **LOD Overlap**. While moving fast, chunks may simply not have loaded yet. |
| LODs show through nearby terrain | Lower **LOD Overlap**. |
| LODs are brighter or darker than chunks | DH can change LOD brightness, saturation and shading in its own settings. Reset them first. |
| Fog is too thin or too thick | Change the fog start and falloff in the shader settings, or the DH render distance. |
| Minecraft does not respond right after switching the shader on | Wait. Iris compiles all programs at that moment. |
| Shader error in the game | See below. |

For a compilation error, first check that the unpatched shader works. Then turn on Iris'
debug mode with <kbd>Ctrl</kbd>+<kbd>D</kbd> on the shader pack screen, reload the pack
and look for the first error in `logs/latest.log`. In an issue, include that error, your
GPU, driver, and mod versions, and the output of `--dry-run`. Do not include the patched
shader or Iris' `patched_shaders` folder, because both contain the original code.

## Known limitations

**Not verified yet**

- One user ran version 0.2.0 on NVIDIA with Vulkan. The [checklist](docs/manual-testing.md)
  has not been worked through, and AMD and Intel drivers are untested.
- Everything that is new since 0.3.0 was only tested outside of the game.
- No frame rate has been measured.

**Technical limits**

- The patch follows LODs up to 8192 blocks for reflections and 32768 blocks for
  anti-aliasing. DH 3.5.0 allows more.
- LODs do not cast or receive shadows. The shadow map of the pack covers 128 blocks.
- LODs have no ambient occlusion and no SSAO.
- Reflections of LODs show them without fog, like the pack's own screen-space
  reflections. The *Reflection Capture* option does not see LODs, so LODs outside of the
  screen are missing from reflections.
- Depth of field treats LODs like the sky.
- With upscaling, depth of field focuses at once instead of gradually.
- Shaders cannot see how mobs move. With *TAAU*, moving mobs can leave short trails.
- DH has no material number for ice, so distant ice is treated like generic glass.
- All light-emitting blocks except lava share one DH material and glow equally.
- LODs are cut off by distance. Where a chunk within the render distance has not loaded
  yet, there is a hole and not an LOD.
- The settings page also appears when DH is not installed. It has no effect then.

**Pending**

- Tests in the game, starting with the [checklist](docs/manual-testing.md)
- Benchmarks of the four configurations
- Support for other Vanilla Plus versions, each through its own patch module

## Development

```text
src/vanilla_plus_dh/
├── cli.py              Command line
├── patcher.py          Workflow: extract, identify, edit, verify, pack
├── archive.py          Safe extraction, reproducible archives
├── validation.py       Versions, hashes, verification
├── edits.py            Marked insertions
├── patches/            One module per shader version
├── optimizations/      One module per shader version
└── glsl/lib/vpdh/      GLSL modules of this project
tests/                  Automated tests with a synthetic shader pack
tools/                  Developer checks that need OpenGL
docs/                   Technical documentation
```

Run the automated tests. They need neither the shader nor Minecraft:

```bash
uv run python -m unittest discover --start-directory tests --top-level-directory .
```

The tools compile and render the real shader. They need Linux with Mesa and your own copy
of the pack:

```bash
uv run --extra gl-tools python tools/check_glsl.py PATCHED.zip --baseline ORIGINAL.zip
uv run --extra gl-tools python tools/check_core.py PATCHED.zip
uv run --extra gl-tools python tools/check_equivalence.py ORIGINAL.zip PATCHED.zip
uv run --extra gl-tools python tools/measure_passes.py PATCHED.zip
uv run --extra gl-tools python tools/measure_quality.py PATCHED.zip
uv run --extra gl-tools python tools/measure_flicker.py PATCHED.zip
uv run --extra gl-tools python tools/measure_upscaling.py PATCHED.zip
uv run --extra gl-tools python tools/render_scene.py PATCHED.zip OUTPUT_FOLDER
```

To support another version, study it, add a module next to `patches/v3_3.py` and register
it in `patches/__init__.py`. Never commit shader files, patched archives or diffs.

## Credits and references

**Vanilla Plus Shader is made by RRe36**, who holds all rights to it.

- [Official website](https://rre36.com/) and [license terms](https://rre36.com/copyright-license)
- [Official repository](https://github.com/rre36/VanillaPlusShader_Mirror)
- [Release notes of version 3.3](https://rre36.com/?p=7096)
- Downloads: [CurseForge](https://www.curseforge.com/minecraft/shaders/vanilla-plus-shader),
  [Modrinth](https://modrinth.com/shader/vanilla-plus-shader)

**Other shaders by RRe36.** Only public posts were consulted. Their source code was not
available during development, and none of it was used.

- [FastPBR 2.0](https://rre36.com/?p=7098), released on 28 February 2025, introduced the
  author's first DH support. The
  [development update of August 2024](https://rre36.com/blog/development-update-august-2024)
  describes the goal of adding LODs without invasive changes.
- [Potato Shaders](https://www.curseforge.com/minecraft/shaders/potato-shaders). The
  [development update for Q1 2026](https://rre36.com/blog/development-update-q1-2026)
  announces DH support.

**Mods**

- [Distant Horizons](https://gitlab.com/distant-horizons-team/distant-horizons) by James
  Seibel and contributors
- [Iris](https://github.com/IrisShaders/Iris) by IMS and contributors
- [Sodium](https://modrinth.com/mod/sodium) by CaffeineMC

**Technical specifications**

- [Iris shader documentation](https://github.com/IrisShaders/docs), page *Distant
  Horizons*: programs, attributes, uniforms, materials and LOD textures
- [Iris source code](https://github.com/IrisShaders/Iris), branches `26.4`, `1.21.11` and
  `1.21.1`: render order, blending, samplers and macros
- [ShaderDoc](https://github.com/IrisShaders/ShaderDoc), older DH notes

- [AMD FidelityFX Super Resolution 1.0](https://github.com/GPUOpen-Effects/FidelityFX-FSR),
  MIT license. `upscale_fsr.glsl` is based on it and contains its notice.

Apart from FSR, no code was copied from these sources. Mentioning a project does not imply that its
authors support this one.

## License

The code in this repository is available under the [MIT License](LICENSE).

`upscale_fsr.glsl` is based on code by AMD under the same license.

That license covers **only the original code of this project** and that file. It does not apply to
Vanilla Plus Shader, and it does not change, replace or override its license. A patched
archive contains RRe36's work and remains subject to
[RRe36's terms](https://rre36.com/copyright-license).
