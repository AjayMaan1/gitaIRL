import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { VIDEO_CONFIG } from "../config";

/**
 * Radial vignette overlay — dark corners that draw the eye to center.
 * Subtle 1-2% breathing pulse prevents "slideshow" feel.
 */
export const VignetteOverlay: React.FC<{
  intensity?: number;
  size?: number;
}> = ({
  intensity = VIDEO_CONFIG.VIGNETTE.intensity,
  size = VIDEO_CONFIG.VIGNETTE.size,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sizePercent = size * 100;

  // Multi-frequency organic breathing: two sine waves create non-repeating pattern
  const breathCycleA = fps * 3;
  const breathCycleB = fps * 7;
  const breathA = Math.sin(((frame % breathCycleA) / breathCycleA) * Math.PI * 2) * 0.01;
  const breathB = Math.sin(((frame % breathCycleB) / breathCycleB) * Math.PI * 2) * 0.005;
  const breathOffset = breathA + breathB;
  const currentIntensity = intensity + breathOffset;

  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        zIndex: 40,
        background: `radial-gradient(ellipse ${sizePercent}% ${sizePercent}% at 50% 50%, transparent 0%, rgba(0, 0, 0, ${currentIntensity}) 100%)`,
      }}
    />
  );
};
