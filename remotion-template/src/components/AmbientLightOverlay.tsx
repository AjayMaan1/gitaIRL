import React from "react";
import {
  AbsoluteFill,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { VIDEO_CONFIG } from "../config";
import { hexToRgb } from "../utils";

interface AmbientLightOverlayProps {
  primaryColor: string;
}

/**
 * Warm ambient light that drifts slowly across the frame.
 * Simulates light filtering through temple architecture.
 * Z-index 35: below vignette (40), above slide content.
 */
export const AmbientLightOverlay: React.FC<AmbientLightOverlayProps> = ({
  primaryColor,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const cfg = VIDEO_CONFIG.AMBIENT_LIGHT;

  if (!cfg.enabled) return null;

  // Lissajous curve: organic, non-linear light wander (not a straight diagonal)
  const t = frame / Math.max(durationInFrames, 1);
  const cx = 50 + 20 * Math.sin(t * Math.PI * 3);
  const cy = 50 + 25 * Math.cos(t * Math.PI * 2);

  const rgb = hexToRgb(primaryColor);

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse ${cfg.size}% ${cfg.size}% at ${cx}% ${cy}%, rgba(${rgb}, ${cfg.opacity}) 0%, transparent 70%)`,
        zIndex: 35,
        pointerEvents: "none",
      }}
    />
  );
};
