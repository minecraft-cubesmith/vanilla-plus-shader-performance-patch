"""Distant Horizons compatibility edits for Vanilla Plus Shader 3.3."""

import re
from importlib import resources

from vanilla_plus_dh.edits import Edit, Insertion, NewFile, Position
from vanilla_plus_dh.errors import EditError
from vanilla_plus_dh.validation import SupportedVersion

VERSION: SupportedVersion = SupportedVersion(
    name="3.3",
    archive_sha256=("d14c6f0331a33d3dd16e613f3c98fc8e77b8707fc4f2544231b2468a69f51d2b"),
    content_sha256=("9f497c9f932eb956e835e650c0c628774da030dd78938c7a09195b28234863ac"),
)

PROPERTIES_PATH: str = "shaders/shaders.properties"

_MAIN_FUNCTION: str = r"^void main\(\) \{"

_CHUNK_TRANSLUCENT: str = (
    "defined DISTANT_HORIZONS && defined gTRANSLUCENT && defined gTERRAIN"
)

_MODULES: dict[str, str] = {
    "settings.glsl": "In-game options of the patch",
    "lod_vertex.glsl": "Vertex stage of all LOD programs",
    "lod_face_light.glsl": "Lighting per LOD face, vertex stage",
    "lod_face_surface.glsl": "Lighting per LOD face, fragment stage",
    "lod_table_vertex.glsl": "LOD light from a table, vertex stage",
    "lod_table_surface.glsl": "LOD light from a table, fragment stage",
    "lod_texture.glsl": "Block textures of LODs without flicker",
    "lod_surface.glsl": "Clipping, texture and opacity of LOD surfaces",
    "chunk_translucent.glsl": "Stops chunk water from blending over LOD water",
    "composite_depth.glsl": "Merges LOD depth into the main composite pass",
    "composite_reflection.glsl": "Screen-space reflections of LODs",
    "reprojection.glsl": "LOD depth for anti-aliasing and motion blur",
}

# Folder -> (VPDH_DIM, extra define of the pack, folder of its forward programs)
_FACE_LIGHT_SWITCH: str = """#include "/lib/vpdh/optimizations.glsl"
#ifdef VPDH_LOD_FACES
#define VPDH_FACE_LIGHT
#endif
#if defined VPDH_LOD_FACES && defined VPDH_LIGHT_CACHE && VPDH_DIM == 0
#define VPDH_LIGHT_TABLE
#endif
"""
_DIMENSIONS: dict[str, tuple[int, str, str]] = {
    "world0": (0, "", "/program/gbuffer"),
    "world1": (1, "#define DIM 1\n", "/program/gbuffer"),
    "world-1": (-1, "", "/program/gbuffer/DIM"),
}

_BLEND_AND_SHADOW: str = """
#ifdef DISTANT_HORIZONS
dhShadow.enabled=false
blend.dh_terrain=off
blend.dh_water.colortex1=off
blend.dh_water.colortex2=off
#endif
"""

_ENGLISH: str = """
screen.VPDH=Distant Horizons
option.VPDH_OVERLAP=LOD Overlap
option.VPDH_OVERLAP.comment=Blocks in which both chunks and LODs are drawn. \
Raise it if you see gaps between them.
option.VPDH_TEXTURES=LOD Textures
option.VPDH_TEXTURES.comment=Block textures on LODs. Needs Iris 1.11.4 or newer.
option.VPDH_TEXTURE_FADE=Distant LOD Textures
option.VPDH_TEXTURE_FADE.comment=Steady fades a texture into the colour of its block \
before it starts to flicker. More Detail keeps it a little longer. Unfiltered never \
fades it and changes in each frame.
value.VPDH_TEXTURE_FADE.0=Unfiltered
value.VPDH_TEXTURE_FADE.1=More Detail
value.VPDH_TEXTURE_FADE.2=Steady
option.VPDH_REFLECTIONS=LOD Reflections
option.VPDH_REFLECTIONS.comment=Reflect LODs in water. Needs Reflections and \
Screenspace Reflections.
option.VPDH_NETHER_CLEAR_FOG=Clear Nether Fog
option.VPDH_NETHER_CLEAR_FOG.comment=Stretch the Nether fog to the LOD distance.
option.VPDH_LIGHT_SECONDS=LOD Light Update at 32 Chunks
option.VPDH_LIGHT_SECONDS.comment=Seconds between updates of the LOD light. At other \
distances: this * chunks / 32. 0 is every frame. Needs LOD Light per Face and Light \
Colour Cache.
option.VPDH_LIGHT_MAX_SECONDS=Longest LOD Light Update
option.VPDH_LIGHT_MAX_SECONDS.comment=Upper limit in seconds. LODs that change, and \
sudden changes of the light, always show at once.
suffix.VPDH_LIGHT_SECONDS= s
suffix.VPDH_LIGHT_MAX_SECONDS= s
screen.VPDH_PERFORMANCE=Performance
option.VPDH_UPSCALER=Upscaling
option.VPDH_UPSCALER.comment=Draws the scene with fewer pixels and scales it up. FSR 1 \
uses one frame and is softer. TAAU collects several frames, is sharper \
and switches TAA on.
value.VPDH_UPSCALER.0=Off
value.VPDH_UPSCALER.1=FSR 1
value.VPDH_UPSCALER.2=TAAU
option.VPDH_RENDER_SCALE=Render Resolution
option.VPDH_RENDER_SCALE.comment=Width and height of the scene before Upscaling. 67 % \
calculates 45 % of the pixels. Has no effect while Upscaling is off.
suffix.VPDH_RENDER_SCALE= %
option.VPDH_OPT_SKIP_COPIES=Skip Idle Passes
option.VPDH_OPT_SKIP_COPIES.comment=Do not run the SSAO and godray passes while \
those effects are off. Does not change the image.
option.VPDH_OPT_SHADOW_COLOR=Faster Shadows
option.VPDH_OPT_SHADOW_COLOR.comment=Look up shadow colours only where stained \
glass or water tints the light. Does not change the image.
option.VPDH_OPT_SKY_CAPTURE=Skip Unused Sky
option.VPDH_OPT_SKY_CAPTURE.comment=Do not render the reflected sky and clouds \
while reflections are off. Does not change the image.
option.VPDH_OPT_EXPOSURE=Faster Exposure
option.VPDH_OPT_EXPOSURE.comment=Measure brightness only where the result is \
used. Does not change the image.
option.VPDH_OPT_EXPOSURE_AREA=Smaller Exposure Passes
option.VPDH_OPT_EXPOSURE_AREA.comment=Measures brightness in a corner of the buffer \
instead of all of it. Saves most without bloom. Does not change the image.
option.VPDH_OPT_TAAU=Faster Temporal Upscaling
option.VPDH_OPT_TAAU.comment=Upscaling with TAAU reads 18 instead of 25 texels per \
pixel. Does not change the image. Has no effect with other upscalers.
option.VPDH_OPT_CLOUD_READS=Faster Clouds
option.VPDH_OPT_CLOUD_READS.comment=Reads the cloud texture less often and skips \
pixels that cannot show a cloud. Does not change the image.
option.VPDH_OPT_WATER_READS=Faster Water Waves
option.VPDH_OPT_WATER_READS.comment=Reads the wave noise in groups. Only matters with \
custom water normals. Does not change the image.
option.VPDH_OPT_SMALL_BLUR=Skip Invisible Blur
option.VPDH_OPT_SMALL_BLUR.comment=Depth of field takes no samples where it blurs by \
less than half a pixel. Only matters with depth of field. Zooming still blurs.
option.VPDH_FAST_DOF=Cheaper Depth of Field
option.VPDH_FAST_DOF.comment=Takes 4 to 32 larger samples, depending on the blur, \
instead of 30 to 60. Only matters with depth of field. Off uses the quality of the pack.
option.VPDH_OPT_UNUSED_WORK=Skip Unused Work
option.VPDH_OPT_UNUSED_WORK.comment=No stars by day and no reflection data without \
reflections. Does not change the image.
option.VPDH_LIGHT_CACHE=Light Colour Cache
option.VPDH_LIGHT_CACHE.comment=Calculates sun, sky and block light colours once \
per frame instead of for every vertex. With LOD Light per Face also all LOD light.
option.VPDH_LOD_FACES=LOD Light per Face
option.VPDH_LOD_FACES.comment=Calculates the light of distant terrain once per block \
face instead of for every pixel. Only glowing textures can look slightly different. \
Fastest together with Light Colour Cache.
option.VPDH_FAST_BLOOM=Two-Step Bloom
option.VPDH_FAST_BLOOM.comment=Combines wide bloom at a quarter of the resolution \
instead of for every pixel. Practically the same image.
option.VPDH_HALF_CLOUDS=Half-Resolution Clouds
option.VPDH_HALF_CLOUDS.comment=Draw clouds with a quarter of the pixels and scale \
them up. Close to the clouds they keep full resolution. Hard to see.
option.VPDH_CLOUD_INTERVAL=Frames per Cloud Update
option.VPDH_CLOUD_INTERVAL.comment=Needs half-resolution clouds. Calculates only a \
half or a quarter of the cloud tiles per frame and reuses the rest.
option.VPDH_HALF_REFLECTIONS=Half-Resolution Reflection Rays
option.VPDH_HALF_REFLECTIONS.comment=Traces reflections on water for one of four \
pixels. The colours keep full resolution. Not together with Reflection Capture.
option.VPDH_REFLECTION_REUSE=Reuse Reflection Rays
option.VPDH_REFLECTION_REUSE.comment=Moves the rays of the last frame and checks them \
instead of tracing all of them. Needs Half-Resolution Reflection Rays.
option.VPDH_REFLECTION_FRAMES=Frames per Reflection Update
option.VPDH_REFLECTION_FRAMES.comment=A new trace for water up to 32 blocks away. Each \
doubling of the distance doubles it, up to 8 times.
option.VPDH_CLOUD_MAP=Cloud Map
option.VPDH_CLOUD_MAP.comment=Keeps the clouds around you, on screen or not, and \
updates distant ones less often. Clouds look a little softer. Not together with \
Reflection Capture.
option.VPDH_CLOUD_MAP_FRAMES=Frames per Cloud Map Update
option.VPDH_CLOUD_MAP_FRAMES.comment=For clouds up to 64 blocks away. Each doubling of \
the distance doubles it, up to 16 times. More is faster.
option.VPDH_SKIP_CAVE_SHADOWS=No Shadow Lookup in Caves
option.VPDH_SKIP_CAVE_SHADOWS.comment=Blocks without any sky light get no sun. \
Very low sun that shines deep into a tunnel is lost.
option.VPDH_CLOUD_LIGHT_STEPS=Cloud Light Quality
option.VPDH_CLOUD_LIGHT_STEPS.comment=Original is 5. Lower values are faster and \
make cloud shading a little coarser.
option.VPDH_REFLECTION_STEPS=LOD Reflection Quality
option.VPDH_REFLECTION_STEPS.comment=Lower values are faster, but reflections of \
LODs can have gaps.
"""

_SPANISH: str = """
screen.VPDH=Distant Horizons
option.VPDH_OVERLAP=Solapamiento de LOD
option.VPDH_OVERLAP.comment=Bloques en los que se dibujan a la vez chunks y LOD. \
Auméntalo si ves huecos entre ellos.
option.VPDH_TEXTURES=Texturas en los LOD
option.VPDH_TEXTURES.comment=Texturas de bloque en los LOD. Necesita Iris 1.11.4 \
o posterior.
option.VPDH_TEXTURE_FADE=Texturas de LOD lejanas
option.VPDH_TEXTURE_FADE.comment=Estable funde cada textura con el color de su bloque \
antes de que empiece a parpadear. Más detalle la conserva un poco más lejos. Sin \
filtrar no la funde nunca y cambia en cada fotograma.
value.VPDH_TEXTURE_FADE.0=Sin filtrar
value.VPDH_TEXTURE_FADE.1=Más detalle
value.VPDH_TEXTURE_FADE.2=Estable
option.VPDH_REFLECTIONS=Reflejos de los LOD
option.VPDH_REFLECTIONS.comment=Refleja los LOD en el agua. Necesita Reflections \
y Screenspace Reflections.
option.VPDH_NETHER_CLEAR_FOG=Niebla ligera en el Nether
option.VPDH_NETHER_CLEAR_FOG.comment=Extiende la niebla del Nether hasta la \
distancia de los LOD.
option.VPDH_LIGHT_SECONDS=Actualizar luz de LOD a 32 chunks
option.VPDH_LIGHT_SECONDS.comment=Segundos entre actualizaciones de la luz de los LOD. \
A otras distancias: esto * chunks / 32. 0 es en cada fotograma. Necesita la luz \
por caras y la caché de colores de luz.
option.VPDH_LIGHT_MAX_SECONDS=Máximo entre actualizaciones
option.VPDH_LIGHT_MAX_SECONDS.comment=Límite en segundos. Los LOD que cambian y los \
cambios bruscos de luz se ven siempre al momento.
suffix.VPDH_LIGHT_SECONDS= s
suffix.VPDH_LIGHT_MAX_SECONDS= s
screen.VPDH_PERFORMANCE=Rendimiento
option.VPDH_UPSCALER=Reescalado
option.VPDH_UPSCALER.comment=Dibuja la escena con menos píxeles y la amplía. FSR 1 usa \
un solo fotograma y es más borroso. TAAU junta varios, es más nítido y activa el TAA.
value.VPDH_UPSCALER.0=Sin reescalado
value.VPDH_UPSCALER.1=HRR con FSR 1
value.VPDH_UPSCALER.2=TAAU
option.VPDH_RENDER_SCALE=Resolución de render
option.VPDH_RENDER_SCALE.comment=Ancho y alto de la escena antes de ampliarla. \
Con 67 % se calcula el 45 % de los píxeles. Sin reescalado no hace nada.
suffix.VPDH_RENDER_SCALE= %
option.VPDH_OPT_SKIP_COPIES=Omitir pasadas inactivas
option.VPDH_OPT_SKIP_COPIES.comment=No ejecuta las pasadas de SSAO y rayos de sol \
si esos efectos están apagados. No cambia la imagen.
option.VPDH_OPT_SHADOW_COLOR=Sombras más rápidas
option.VPDH_OPT_SHADOW_COLOR.comment=Solo lee el color de la sombra donde el \
agua o un cristal tiñen la luz. No cambia la imagen.
option.VPDH_OPT_SKY_CAPTURE=Omitir cielo sin usar
option.VPDH_OPT_SKY_CAPTURE.comment=No calcula el cielo y las nubes reflejados si \
los reflejos están apagados. No cambia la imagen.
option.VPDH_OPT_EXPOSURE=Exposición más rápida
option.VPDH_OPT_EXPOSURE.comment=Mide el brillo solo donde se usa el resultado. \
No cambia la imagen.
option.VPDH_OPT_EXPOSURE_AREA=Pasadas de exposición pequeñas
option.VPDH_OPT_EXPOSURE_AREA.comment=Mide el brillo en una esquina del búfer en vez \
de recorrerlo entero. Ahorra más sin bloom. No cambia la imagen.
option.VPDH_OPT_TAAU=Reescalado temporal más rápido
option.VPDH_OPT_TAAU.comment=El reescalado TAAU lee 18 texeles por píxel en vez de \
25. No cambia la imagen. No hace nada con otros reescaladores.
option.VPDH_OPT_CLOUD_READS=Nubes más rápidas
option.VPDH_OPT_CLOUD_READS.comment=Lee menos veces la textura de nubes y salta \
los píxeles donde no puede verse ninguna. No cambia la imagen.
option.VPDH_OPT_WATER_READS=Olas más rápidas
option.VPDH_OPT_WATER_READS.comment=Lee el ruido de las olas en grupos. Solo importa \
con las normales de agua propias. No cambia la imagen.
option.VPDH_OPT_SMALL_BLUR=Omitir desenfoque invisible
option.VPDH_OPT_SMALL_BLUR.comment=El desenfoque de profundidad no hace nada donde \
desenfocaría menos de medio píxel. Solo importa con él encendido. Con zoom sigue igual.
option.VPDH_FAST_DOF=Desenfoque barato
option.VPDH_FAST_DOF.comment=Toma de 4 a 32 muestras más grandes, según el desenfoque, \
en vez de 30 a 60. Solo importa con el desenfoque encendido. \
Sin esto usa la calidad del shader.
option.VPDH_OPT_UNUSED_WORK=Omitir cálculos inútiles
option.VPDH_OPT_UNUSED_WORK.comment=Sin estrellas de día y sin datos de reflejos si no \
hay reflejos. No cambia la imagen.
option.VPDH_LIGHT_CACHE=Caché de colores de luz
option.VPDH_LIGHT_CACHE.comment=Calcula el color del sol, el cielo y las antorchas \
una vez por fotograma y no en cada vértice. Con la luz por caras, también \
toda la de los LOD.
option.VPDH_LOD_FACES=Luz de los LOD por caras
option.VPDH_LOD_FACES.comment=Calcula la luz del terreno lejano una vez por cara y no \
en cada píxel. Puede variar algo el brillo de texturas luminosas. Mejor junto con la \
caché de colores de luz.
option.VPDH_FAST_BLOOM=Bloom en dos pasos
option.VPDH_FAST_BLOOM.comment=Combina el resplandor ancho a un cuarto de resolución \
en vez de en cada píxel. La imagen es prácticamente igual.
option.VPDH_HALF_CLOUDS=Nubes a media resolución
option.VPDH_HALF_CLOUDS.comment=Dibuja las nubes con la cuarta parte de píxeles y \
las amplía. Cerca de ellas usa la resolución completa. Apenas se nota.
option.VPDH_CLOUD_INTERVAL=Fotogramas por actualización de nubes
option.VPDH_CLOUD_INTERVAL.comment=Necesita las nubes a media resolución. Calcula \
solo la mitad o la cuarta parte de las regiones en cada fotograma y reutiliza el resto.
option.VPDH_HALF_REFLECTIONS=Rayos de reflejo a media resolución
option.VPDH_HALF_REFLECTIONS.comment=Traza los reflejos del agua en uno de cada cuatro \
píxeles. El color sigue a resolución completa. No funciona con Reflection Capture.
option.VPDH_REFLECTION_REUSE=Reutilizar rayos de reflejo
option.VPDH_REFLECTION_REUSE.comment=Reajusta y comprueba los rayos del fotograma \
anterior en vez de trazarlos todos. Necesita los rayos a media resolución.
option.VPDH_REFLECTION_FRAMES=Fotogramas por reflejo
option.VPDH_REFLECTION_FRAMES.comment=Cada cuánto se traza de nuevo el agua a menos de \
32 bloques. Al doblar la distancia se dobla, hasta 8 veces.
option.VPDH_CLOUD_MAP=Mapa de nubes
option.VPDH_CLOUD_MAP.comment=Guarda las nubes que te rodean, estén o no en \
pantalla, y actualiza menos las lejanas. Se ven algo \
más suaves. No funciona con Reflection Capture.
option.VPDH_CLOUD_MAP_FRAMES=Fotogramas por mapa de nubes
option.VPDH_CLOUD_MAP_FRAMES.comment=Para nubes a menos de 64 bloques. Cada vez que se \
dobla la distancia, se dobla, hasta 16 veces más. Más es más rápido.
option.VPDH_SKIP_CAVE_SHADOWS=Cuevas sin cálculo de sombras
option.VPDH_SKIP_CAVE_SHADOWS.comment=Los bloques sin luz de cielo no reciben sol. \
Se pierde el sol muy bajo que entra hasta el fondo de un túnel.
option.VPDH_CLOUD_LIGHT_STEPS=Calidad de luz en las nubes
option.VPDH_CLOUD_LIGHT_STEPS.comment=El original es 5. Con menos va más rápido y \
el sombreado de las nubes es algo más tosco.
option.VPDH_REFLECTION_STEPS=Calidad de reflejos de los LOD
option.VPDH_REFLECTION_STEPS.comment=Con menos va más rápido, pero puede haber \
huecos en los reflejos.
"""


def _guarded(code: str) -> str:
    """Wrap GLSL so that it only exists while DH is rendering.

    Args:
        code: Lines to wrap.

    Returns:
        The guarded lines.
    """
    return f"#ifdef DISTANT_HORIZONS\n{code}\n#endif"


def _new_files() -> list[Edit]:
    """Build the GLSL modules and the LOD programs.

    Returns:
        One edit per created file.
    """
    edits: list[Edit] = []

    for name, purpose in _MODULES.items():
        content: str = (
            resources.files("vanilla_plus_dh")
            .joinpath("glsl", "lib", "vpdh", name)
            .read_text(encoding="utf-8")
        )
        edits.append(
            NewFile(path=f"shaders/lib/vpdh/{name}", content=content, purpose=purpose)
        )

    for folder, (dimension, define, forward) in _DIMENSIONS.items():
        for program in ("dh_terrain", "dh_water"):
            opaque: bool = program == "dh_terrain"
            translucent: str = "#define gTRANSLUCENT\n" if program == "dh_water" else ""
            header: str = (
                "#version 400 compatibility\n"
                "// Created by vanilla-plus-dh-patcher.\n"
                f"#define VPDH_LOD\n#define VPDH_DIM {dimension}\n"
                f"#define gTERRAIN\n{translucent}{define}"
            )
            edits.append(
                NewFile(
                    path=f"shaders/{folder}/{program}.vsh",
                    content=(
                        f"{header}{_FACE_LIGHT_SWITCH}#ifdef VPDH_LIGHT_TABLE\n"
                        '#include "/lib/vpdh/lod_table_vertex.glsl"\n'
                        '#else\n#include "/lib/vpdh/lod_vertex.glsl"\n#endif\n'
                        if opaque
                        else f'{header}#include "/lib/vpdh/lod_vertex.glsl"\n'
                    ),
                    purpose=f"LOD vertex program ({folder})",
                )
            )
            edits.append(
                NewFile(
                    path=f"shaders/{folder}/{program}.fsh",
                    content=header
                    + (
                        f"{_FACE_LIGHT_SWITCH}#ifdef VPDH_LIGHT_TABLE\n"
                        '#include "/lib/vpdh/lod_table_surface.glsl"\n'
                        "#elif defined VPDH_FACE_LIGHT\n"
                        '#include "/lib/vpdh/lod_face_surface.glsl"\n'
                        f'#else\n#include "{forward}/forward.fsh"\n#endif\n'
                        if opaque
                        else f'#include "{forward}/forward.fsh"\n'
                    ),
                    purpose=f"LOD fragment program ({folder}), reuses pack lighting",
                )
            )
    return edits


def _forward_edits() -> list[Edit]:
    """Build the edits that let LODs use the pack's forward lighting.

    Returns:
        Edits for both forward fragment programs.
    """
    edits: list[Edit] = []
    for path in (
        "shaders/program/gbuffer/forward.fsh",
        "shaders/program/gbuffer/DIM/forward.fsh",
    ):
        edits.append(
            Insertion(
                identifier="lod-surface-module",
                path=path,
                position=Position.BEFORE,
                anchor=_MAIN_FUNCTION,
                payload=(
                    "#ifdef VPDH_LOD\n"
                    '#include "/lib/vpdh/lod_surface.glsl"\n'
                    f"#elif {_CHUNK_TRANSLUCENT}\n"
                    '#include "/lib/vpdh/chunk_translucent.glsl"\n'
                    "#endif"
                ),
                purpose="Load the LOD surface or chunk translucency module",
            )
        )
        edits.append(
            Insertion(
                identifier="lod-surface-call",
                path=path,
                position=Position.BEFORE,
                anchor=r"^[ \t]*sceneColor\.rgb\s*=\s*toLinear\(",
                payload=(
                    "#ifdef VPDH_LOD\n"
                    "vpdh_prepareSurface(sceneColor);\n"
                    f"#elif {_CHUNK_TRANSLUCENT}\n"
                    "vpdh_yieldToLod();\n"
                    "#endif"
                ),
                purpose="Clip LODs near the camera, avoid double blending",
            )
        )
    return edits


def _composite_edits() -> list[Edit]:
    """Build the edits that make the main composite pass aware of LODs.

    Returns:
        Edits for the composite program of each dimension.
    """
    edits: list[Edit] = []
    for folder in _DIMENSIONS:
        path: str = f"shaders/{folder}/composite1.fsh"
        nether: str = "#define VPDH_NETHER\n" if folder == "world-1" else ""
        edits.extend(
            (
                Insertion(
                    identifier="composite-depth-module",
                    path=path,
                    position=Position.AFTER,
                    anchor=r'^#include "/lib/atmos/project\.glsl"',
                    payload=_guarded(
                        code=f'{nether}#include "/lib/vpdh/composite_depth.glsl"'
                    ),
                    purpose="Load the LOD depth module",
                ),
                Insertion(
                    identifier="fog-distance-begin",
                    path=path,
                    position=Position.BEFORE,
                    anchor=r"^vec3 getFog\(",
                    payload=_guarded(code="#define far vpdh_fogFar()"),
                    purpose="Scale distance fog to the LOD distance",
                ),
                Insertion(
                    identifier="fog-distance-end",
                    path=path,
                    position=Position.BEFORE,
                    anchor=r"^vec3 getWaterFog\(",
                    payload=_guarded(code="#undef far"),
                    purpose="End of the fog distance change",
                ),
                Insertion(
                    identifier="composite-reflection-module",
                    path=path,
                    position=Position.BEFORE,
                    anchor=_MAIN_FUNCTION,
                    payload=_guarded(
                        code='#include "/lib/vpdh/composite_reflection.glsl"'
                    ),
                    purpose="Let reflections hit LODs",
                ),
                Insertion(
                    identifier="composite-resolve-depth",
                    path=path,
                    position=Position.AFTER,
                    anchor=r"^[ \t]*position1\s*=\s*screenToViewSpace\(",
                    payload=_guarded(
                        code="vpdh_resolveDepth(sceneDepth, position0, position1);"
                    ),
                    purpose="Use LOD positions for fog, water, clouds and reflections",
                ),
            )
        )
    return edits


def _temporal_edits() -> list[Edit]:
    """Build the edits for passes that reproject the previous frame.

    Returns:
        Edits for anti-aliasing and motion blur.
    """
    edits: list[Edit] = []
    for path, variable, label in (
        ("shaders/program/post/temporal.fsh", "depth", "anti-aliasing"),
        ("shaders/program/post/lens1.fsh", "sceneDepth", "motion blur"),
    ):
        edits.append(
            Insertion(
                identifier="reprojection-module",
                path=path,
                position=Position.BEFORE,
                anchor=_MAIN_FUNCTION,
                payload=_guarded(code='#include "/lib/vpdh/reprojection.glsl"'),
                purpose=f"Load the reprojection module for {label}",
            )
        )
        edits.append(
            Insertion(
                identifier="reprojection-depth",
                path=path,
                position=Position.AFTER,
                anchor=rf"^[ \t]*float {variable}\s*=\s*texture\(depthtex1\b",
                payload=_guarded(
                    code=f"{variable} = vpdh_equivalentDepth({variable});"
                ),
                purpose=f"Use the real LOD distance for {label}",
            )
        )
    return edits


def _configuration_edits(properties: str) -> list[Edit]:
    """Build the edits for the properties and language files.

    Args:
        properties: Original content of ``shaders.properties``.

    Returns:
        Edits for both files.

    Raises:
        EditError: If the main settings screen or the list of sliders cannot be found.
    """
    screens: list[str] = re.findall(
        pattern=r"^screen=[^\r\n\\]*$",
        string=properties.replace("\r\n", "\n"),
        flags=re.MULTILINE,
    )
    if len(screens) != 1:
        raise EditError(f"{PROPERTIES_PATH}: main settings screen not found")

    # The list spans several lines, which end with a backslash.
    sliders: list[str] = re.findall(
        pattern=r"^sliders=.*$",
        string=re.sub(r"\\\n\s*", "", properties.replace("\r\n", "\n")),
        flags=re.MULTILINE,
    )
    if len(sliders) != 1:
        raise EditError(f"{PROPERTIES_PATH}: list of sliders not found")

    return [
        Insertion(
            identifier="dh-properties",
            path=PROPERTIES_PATH,
            position=Position.END,
            payload=_BLEND_AND_SHADOW,
            purpose="Blend state of LOD programs, no LOD shadow pass",
            comment="#",
        ),
        Insertion(
            identifier="dh-settings-screen",
            path=PROPERTIES_PATH,
            position=Position.END,
            # A later key wins, so the original line stays where it is.
            payload=(
                f"{screens[0]} [VPDH] [VPDH_PERFORMANCE]\n"
                "screen.VPDH=VPDH_OVERLAP VPDH_TEXTURES VPDH_TEXTURE_FADE "
                "VPDH_REFLECTIONS "
                "VPDH_NETHER_CLEAR_FOG\n"
                "screen.VPDH.columns=1\n"
                f"{sliders[0]} VPDH_RENDER_SCALE"
            ),
            purpose="Settings screen for the patch options",
            comment="#",
        ),
        Insertion(
            identifier="dh-language",
            path="shaders/lang/en_US.lang",
            position=Position.END,
            payload=_ENGLISH,
            purpose="Names and descriptions of the patch options",
            comment="#",
        ),
        NewFile(
            path="shaders/lang/es_ES.lang",
            content=_SPANISH.lstrip("\n"),
            purpose="The same texts in Spanish",
        ),
    ]


def build_edits(properties: str) -> tuple[Edit, ...]:
    """Build every edit that DH compatibility needs.

    Args:
        properties: Original content of ``shaders.properties``.

    Returns:
        Edits in the order in which they are applied.
    """
    return (
        *_new_files(),
        *_forward_edits(),
        *_composite_edits(),
        *_temporal_edits(),
        *_configuration_edits(properties=properties),
    )
