// SPDX-License-Identifier: MIT
// Part of vanilla-plus-dh-patcher. Independent code, not written by RRe36.
//
// Reuses the half-resolution clouds of the previous frame. The screen is divided into
// tiles, and in each frame only some of them are calculated. All others look up where
// their piece of cloud was before the camera moved. A pixel is still calculated if that
// place was outside of the screen or if there was other terrain in front.
//
// Whole tiles are used because graphics cards work on groups of pixels: skipping single
// pixels between others would save nothing.

/*
    const bool colortex12Clear = false;
    const bool colortex13Clear = false;
*/

uniform vec3 previousCameraPosition;
uniform mat4 gbufferPreviousModelView, gbufferPreviousProjection;

const int vpdhTileSize = 16;

bool vpdh_isTileDue() {
    // In fast flight the borders of old tiles would show.
    if (distance(cameraPosition, previousCameraPosition) > 1.0) return true;

    ivec2 tile = ivec2(gl_FragCoord.xy) / vpdhTileSize;
    #if VPDH_CLOUD_INTERVAL == 2
        int turn = tile.x + tile.y;
    #else
        // Neighbouring tiles are due in different frames.
        int turn = (tile.x & 1) * 2 + ((tile.x + tile.y) & 1);
    #endif
    return (frameCounter + turn) % VPDH_CLOUD_INTERVAL == 0;
}

// Share of the old result in a new one. The old one has other noise, so the average of
// both is smoother, but it gets less exact the faster the camera moves.
float vpdh_oldShare() {
    return 0.5 / (1.0 + 4.0 * distance(cameraPosition, previousCameraPosition));
}

bool vpdh_findOldClouds(vec3 direction, float own, out vec4 color, out vec2 distances) {
    color = vec4(0.0, 0.0, 0.0, 1.0);
    distances = vec2(2.0 * far, 0.0);

    // Where the view ray meets the middle of the cloud layer.
    float height = cloudVolMidY - eyeAltitude;
    if (height * direction.y <= 1e-4) return false;
    vec3 position = direction * (height / direction.y);
    position += cameraPosition - previousCameraPosition;

    vec4 clip = gbufferPreviousProjection * (gbufferPreviousModelView * vec4(position, 1.0));
    if (clip.w <= 0.0) return false;
    vec2 place = clip.xy / clip.w * 0.5 + 0.5;
    vec2 size = vec2(textureSize(colortex12, 0));
    vec2 margin = 1.0 / size;
    if (any(lessThan(place, margin)) || any(greaterThan(place, 1.0 - margin))) return false;

    // All four texels that get mixed have to belong to the same surface.
    vec4 terrain = textureGather(colortex13, place, 1);
    if (any(greaterThan(abs(terrain - own), vec4(0.05 * own)))) return false;

    color = textureLod(colortex12, place, 0.0);
    distances = vec2(texelFetch(colortex13, ivec2(place * size), 0).x, own);
    return true;
}
