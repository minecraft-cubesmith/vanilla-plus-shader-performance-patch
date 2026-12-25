# Testing

## Automated results

Run on 25 December 2026 with Python 3.11 to 3.13 and Mesa 25.2.8 (software renderer, OpenGL 4.5).

| Check | Result |
| --- | --- |
| Unit tests, including one on the official 3.3 archive | All passed |
| `check_glsl.py`, original | 4312 of 4312 program and option combinations compile and link |
| `check_glsl.py`, patched and optimized | 4756 of 4756 |
| `check_core.py`, strict form that Iris uses before SPIR-V | 2500 of 2500 |
| `check_equivalence.py`, programs without DH | 704 of 704 shaders identical after preprocessing |
| `check_equivalence.py`, shadow optimization | No pixel differs |
| `check_equivalence.py`, rewritten clouds, waves, stars and light data | 8 of 8 frames identical |
| `check_equivalence.py`, LOD light from the table, random light levels and colours | At most 0.17 % of the brightest value |
| `check_equivalence.py`, buffers of geometry programs | None changes its size or format. Finds the conflict with rain of 0.10.0 and 0.11.0. |
| `check_equivalence.py`, LOD light tables | Updated after 2.5, 5 and 10 s, and 10 s beyond 64 chunks, and at once when night falls |
| `measure_flicker.py`, colour of LOD faces in 8 consecutive frames | Changes by at most 0.09 of 255 on average. 3.13 without the fade |
| `measure_quality.py`, two-step bloom | Largest difference 0.25 of 255 |
| `measure_quality.py`, half-resolution clouds | PSNR 55.5 and 58.4 dB, averaged over 16 frames |
| `measure_quality.py`, cave option on terrain with sky light | No pixel differs |
| `check_equivalence.py`, unused sky and exposure | Used data is identical |
| `check_equivalence.py`, skipped passes | 4 of 4 are exact copies |
| `check_equivalence.py`, LOD distance after reprojection | At most 0.21 % error |
| `render_scene.py`, same surface as chunk and as LOD | 99th percentile difference 0.003 at a mean brightness of 0.398 |
| `render_scene.py`, transitions by eye | Terrain and water without a visible seam, by day and night, also in the End and Nether |

The render tool imitates Iris. It uses invented terrain, light level 15 everywhere and no
textures. It stops after `composite1` and cannot replace a test in the game.

## Checklist for Minecraft

Use a world with coast, mountains and explored LODs. Test the plain patch first.

**Versions.** Repeat at least *Loading* and *Terrain* for each row.

| Minecraft | DH | Backend | Tested by, GPU, driver |
| --- | --- | --- | --- |
| 26.4.1 | 3.5.0 | Vulkan | |
| 26.4.1 | 3.5.0 | OpenGL | |
| 26.4 | 3.5.0 or 3.4.1 | Vulkan | |
| 26.4 | 3.5.0 or 3.4.1 | OpenGL | |

**Loading**

- [ ] The pack loads without errors in `logs/latest.log`.
- [ ] It loads with DH removed and with DH rendering off, and looks like the original.
- [ ] Switching DH rendering on and off reloads the shader correctly.
- [ ] All profiles and colour presets work. Existing settings are kept.
- [ ] The *Distant Horizons* and *Performance* settings pages open and each setting has an effect.

**Terrain**

- [ ] LODs appear in the Overworld, the End and the Nether.
- [ ] There is no gap or visible step at the render distance, also at 8, 16 and 32 chunks.
- [ ] Brightness matches at noon, sunrise, sunset and night, and in rain.
- [ ] LODs do not show through caves, windows or nearby terrain.
- [ ] LOD textures look right. Turning them off works.
- [ ] Beacon beams and other generic DH objects look right.

**Water**

- [ ] The transition between chunk water and LOD water is not visible, from above and at a
      flat angle.
- [ ] LOD water does not cover nearby terrain.
- [ ] Water reflects LODs, and no reflections appear where there is nothing.
- [ ] The view from under water is fogged.

**Effects**

- [ ] Fog hides the end of the LODs. Clouds are in front of and behind mountains correctly.
- [ ] Godrays and the sun do not shine through LODs.
- [ ] LODs stay sharp while walking, flying and turning. Motion blur is plausible.

**Optimizations**

- [ ] Shadows look the same, especially under stained glass and water.
- [ ] Switching SSAO, godrays and reflections on and off works with all options enabled.
- [ ] Half-resolution clouds: no extra grain, no halos around mountains, no jump when
      flying through the clouds, by day and at sunset.
- [ ] LOD light per face and light colour cache: same LODs, no black or flickering light.
- [ ] Two-step bloom: same glow around lava, lamps and the sun.
- [ ] Clouds, water waves and stars look the same with their options on.
- [ ] Cloud interval 2 and 4: no visible squares or trails while turning and flying.
- [ ] Cave option: cave entrances look the same.
- [ ] Exposure still adapts when you leave a cave.
- [ ] *Render Resolution* is a slider from 50 to 100 %.
- [ ] Upscaling, both kinds, at 50, 73 and 100 %: the picture fills the screen without borders.
      Hand, particles, rain, block outline, sun and moon are in the right place.
- [ ] Upscaling: water, reflections, fog and clouds line up with the terrain and the LODs.
- [ ] TAAU: no lasting trails behind mobs, leaves and the hand while turning and walking.
- [ ] Upscaling still works after resizing the window and in fullscreen.
- [ ] Each setting on the *Performance* page can be changed in the game.

Please report the Minecraft, Iris, Sodium and DH versions, GPU, driver and system. Then
update the compatibility table in the README.
