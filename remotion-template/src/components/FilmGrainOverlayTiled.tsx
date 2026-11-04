import React from "react";
import { AbsoluteFill, random, staticFile, useCurrentFrame } from "remotion";
import { VIDEO_CONFIG } from "../config";

/**
 * Film grain from a pre-rendered 512x512 tileable noise PNG (public/grain-512.png, made by
 * scripts/make_grain_tile.py). Animated by translating the tile to a pseudo-random offset each frame.
 *
 * Visually equivalent to per-frame procedural noise at 7% opacity after Instagram's re-encode, but Chrome only
 * composites a cached bitmap instead of re-rasterising an SVG turbulence/canvas noise on every frame — which
 * was typically the most expensive layer in the whole composition.
 */
export const FilmGrainOverlayTiled: React.FC = () => {
  const frame = useCurrentFrame();
  const { opacity, animate } = VIDEO_CONFIG.FILM_GRAIN;
  const ox = animate ? Math.floor(random(`grain-x-${frame}`) * 512) : 0;
  const oy = animate ? Math.floor(random(`grain-y-${frame}`) * 512) : 0;
  return (
    <AbsoluteFill
      style={{
        backgroundImage: `url(${staticFile("grain-512.png")})`,
        backgroundRepeat: "repeat",
        backgroundPosition: `${ox}px ${oy}px`,
        opacity,
        mixBlendMode: "overlay",
        pointerEvents: "none",
      }}
    />
  );
};
