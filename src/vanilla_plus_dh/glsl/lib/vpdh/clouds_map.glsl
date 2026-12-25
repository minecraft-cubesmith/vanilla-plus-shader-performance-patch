// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// A map of the clouds around the camera, whether they are on screen or not. It lies in the
// middle of the cloud layer and drifts along with the clouds. A texel holds what the camera
// saw through that point when it was drawn. Looking around therefore needs no new clouds,
// and moving only makes a texel wrong once the view through the layer has shifted by more
// than its size. Such texels are not used, and the pixel is calculated like before.
//
// The maps repeat, so a texel keeps its place while the camera moves. Two more columns
// remember for each strip where the camera was and how bright the light was.
//
// The buffer belongs to the reflection capture of the pack, so only one can be on.

#include "/lib/vpdh/clouds_map_layout.glsl"

// Position of the camera above or below the drifting clouds, as in the pack.
vec2 vpdh_cloudCamera() {
    vec2 camera = cameraPosition.xz;
    #ifdef freezeAtmosAnim
        camera.x += float(atmosAnimOffset);
    #elif defined volumeWorldTimeAnim
        camera.x += worldAnimTime * 600.0;
    #else
        camera.x += frameTimeCounter;
    #endif
    return camera;
}

float vpdh_texelSize(int level) {
    return 0.25 * float(1 << level);
}

// Changes with the light and the weather. Never 0, which stands for an empty map.
float vpdh_lightState() {
    vec3 light = (lightColor[0] + lightColor[1]) * cloudLightFlip + lightColor[2];
    float brightness = dot(light, vec3(1.0));
    return 1.0 + brightness / (1.0 + brightness) + wetness;
}

#ifdef VPDH_CLOUD_MAP_PASS

vec4 vpdh_drawMap() {
    ivec2 cell = ivec2(gl_FragCoord.xy);
    int level = cell.y / vpdhMapSize;
    vec2 camera = vpdh_cloudCamera();

    // Two numbers per coordinate, because the texture has 16 bits.
    if (cell.x == vpdhMapSize) {
        vec2 whole = floor(camera / 64.0);
        return vec4(whole, camera - whole * 64.0);
    }
    if (cell.x > vpdhMapSize) return vec4(eyeAltitude, vpdh_lightState(), 0.0, 0.0);

    float texel = vpdh_texelSize(level);
    ivec2 first = ivec2(floor(camera / texel)) - vpdhMapSize / 2;
    ivec2 place = ivec2(cell.x, cell.y % vpdhMapSize);
    ivec2 index = first + ((place - first) & (vpdhMapSize - 1));
    vec2 offset = (vec2(index) + 0.5) * texel - camera;

    vec3 direction = normalize(vec3(offset.x, cloudVolMidY - eyeAltitude, offset.y));
    vec3 sky = texture(colortex3, projectSky(direction, 0)).rgb;
    float unused;
    return RSKY_VanillaClouds(direction, direction * far, 0.5, false, sky, unused);
}

#else

// Whether a strip still fits. The corners are the texels around the point that is looked up.
bool vpdh_stripFits(int level, int strip, vec2 camera, vec2 offset, float texel,
                    ivec2 corner, float state) {
    int row = level * vpdhMapSize + strip * vpdhStripSize;
    vec4 place = texelFetch(colortex10, ivec2(vpdhMapSize, row), 0);
    vec2 other = texelFetch(colortex10, ivec2(vpdhMapSize + 1, row), 0).xy;
    if (abs(other.y - state) > 0.01) return false;

    // The strip holds the texels that were nearest to the camera of that time.
    vec2 old = place.xy * 64.0 + place.zw;
    ivec2 first = ivec2(floor(old / texel)) - vpdhMapSize / 2;
    if (any(lessThan(corner, first + 1))) return false;
    if (any(greaterThan(corner, first + vpdhMapSize - 3))) return false;

    // Compare where both rays cross the bottom and the top of the layer.
    vec2 slant = offset / (cloudVolMidY - eyeAltitude);
    vec2 oldSlant = (offset + camera - old) / (cloudVolMidY - other.x);
    if ((cloudVolMidY - other.x) * (cloudVolMidY - eyeAltitude) <= 0.0) return false;
    vec2 shift = abs(slant - oldSlant) * 0.5 * float(cloudVolumeDepth);
    return max(shift.x, shift.y) < texel;
}

// Looks a pixel up in the map. Returns false if the pixel has to be calculated.
bool vpdh_readMap(vec3 direction, vec3 position, bool isTerrain, out vec4 color,
                  out float hitDistance) {
    float middle = cloudVolMidY - eyeAltitude;
    float reach = middle / direction.y;
    float side = sign(middle);
    float halfDepth = 0.5 * float(cloudVolumeDepth);
    if (abs(middle) < halfDepth + 16.0 || reach <= 0.0) return false;

    // Terrain inside of the clouds hides a part of them.
    if (isTerrain && position.y * side < abs(middle) + halfDepth) return false;

    vec2 offset = direction.xz * reach;
    float away = max(abs(offset.x), abs(offset.y));
    int level = 0;
    while (level < vpdhMapLevels && away > 59.0 * float(1 << level)) ++level;
    if (level == vpdhMapLevels) return false;

    float texel = vpdh_texelSize(level);
    vec2 camera = vpdh_cloudCamera();
    vec2 exact = (camera + offset) / texel - 0.5;
    ivec2 corner = ivec2(floor(exact));
    vec2 part = exact - vec2(corner);

    ivec2 low = corner & (vpdhMapSize - 1);
    ivec2 high = (corner + 1) & (vpdhMapSize - 1);
    int strip = low.y / vpdhStripSize;
    int nextStrip = high.y / vpdhStripSize;
    float state = vpdh_lightState();
    if (!vpdh_stripFits(level, strip, camera, offset, texel, corner, state)) return false;
    if (nextStrip != strip && !vpdh_stripFits(level, nextStrip, camera, offset, texel,
                                              corner, state)) return false;

    int start = level * vpdhMapSize;
    color = mix(mix(texelFetch(colortex10, ivec2(low.x, start + low.y), 0),
                    texelFetch(colortex10, ivec2(high.x, start + low.y), 0), part.x),
                mix(texelFetch(colortex10, ivec2(low.x, start + high.y), 0),
                    texelFetch(colortex10, ivec2(high.x, start + high.y), 0), part.x),
                part.y);
    hitDistance = color.a < 0.999 ? reach * (1.0 - halfDepth / abs(middle)) : far * 2.0;
    return true;
}

// Has the parameters of the pack's cloud function, so that it can take its place.
vec4 vpdh_mappedClouds(vec3 direction, vec3 position, float dither, bool isTerrain,
                       vec3 skyColor, out float hitDistance) {
    vec4 color;
    if (vpdh_readMap(direction, position, isTerrain, color, hitDistance)) return color;
    return RSKY_VanillaClouds(direction, position, dither, isTerrain, skyColor,
                              hitDistance);
}

#undef RSKY_VanillaClouds
#define RSKY_VanillaClouds vpdh_mappedClouds

#endif
