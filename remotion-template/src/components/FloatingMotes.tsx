import React, { useMemo } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { VIDEO_CONFIG } from "../config";
import { hexToRgb } from "../utils";

interface FloatingMotesProps {
  accentColor: string;
}

/**
 * Subtle floating dust motes / light particles.
 * Pure CSS divs — no canvas, negligible render cost.
 * Z-index 30: below ambient light (35) and vignette (40).
 */
export const FloatingMotes: React.FC<FloatingMotesProps> = ({
  accentColor,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const cfg = VIDEO_CONFIG.FLOATING_MOTES;

  const motes = useMemo(
    () =>
      Array.from({ length: cfg.count }, (_, i) => ({
        startX: (i * 137.5) % 100, // golden angle distribution
        startY: 100 + (i * 20) % 40,
        size: cfg.minSize + (i % 3) * ((cfg.maxSize - cfg.minSize) / 2),
        speed: 0.3 + (i % 4) * 0.1, // vertical speed multiplier
        drift: 0.5 + (i % 3) * 0.3, // horizontal sine drift speed
        opacity: cfg.minOpacity + (i % 4) * ((cfg.maxOpacity - cfg.minOpacity) / 3),
      })),
    [cfg.count, cfg.minSize, cfg.maxSize, cfg.minOpacity, cfg.maxOpacity],
  );

  if (!cfg.enabled) return null;

  const rgb = hexToRgb(accentColor);

  return (
    <AbsoluteFill style={{ zIndex: 30, pointerEvents: "none" }}>
      {motes.map((mote, i) => {
        // Vertical: drift upward over full duration, wrap with modulo
        const totalTravel = 120; // percent (travels more than screen height to loop)
        const yProgress = ((frame * mote.speed) / durationInFrames) * totalTravel;
        const y = ((mote.startY - yProgress) % totalTravel + totalTravel) % totalTravel - 10;

        // Horizontal: sine wave drift
        const x = mote.startX + Math.sin((frame * mote.drift) / fps) * 3;

        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: `${x}%`,
              top: `${y}%`,
              width: mote.size,
              height: mote.size,
              borderRadius: "50%",
              backgroundColor: `rgba(${rgb}, ${mote.opacity})`,
              filter: "blur(1px)",
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};
