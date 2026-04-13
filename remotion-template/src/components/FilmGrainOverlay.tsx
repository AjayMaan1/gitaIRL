import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { VIDEO_CONFIG } from "../config";

const GRAIN_FILTER_ID = "film-grain";

/**
 * Subtle film grain overlay that unifies AI-generated images.
 * Uses a single SVG noise filter with per-frame seed changes for organic feel.
 * The key prop on feTurbulence forces React to update the seed attribute
 * without creating new filter elements in the DOM.
 */
export const FilmGrainOverlay: React.FC<{ opacity?: number }> = ({
  opacity = VIDEO_CONFIG.FILM_GRAIN.opacity,
}) => {
  const frame = useCurrentFrame();
  const seed = VIDEO_CONFIG.FILM_GRAIN.animate ? frame % 100 : 0;

  return (
    <AbsoluteFill style={{ pointerEvents: "none", zIndex: 50 }}>
      <svg width="0" height="0" style={{ position: "absolute" }}>
        <filter id={GRAIN_FILTER_ID}>
          <feTurbulence
            key={seed}
            type="fractalNoise"
            baseFrequency="0.65"
            numOctaves="3"
            seed={seed}
            stitchTiles="stitch"
          />
          <feColorMatrix type="saturate" values="0" />
        </filter>
      </svg>
      <div
        style={{
          width: "100%",
          height: "100%",
          filter: `url(#${GRAIN_FILTER_ID})`,
          opacity,
          mixBlendMode: "soft-light",
        }}
      />
    </AbsoluteFill>
  );
};
