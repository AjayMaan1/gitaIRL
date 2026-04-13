import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { ThemeColors } from "../types";
import { VIDEO_CONFIG } from "../config";

interface SetupSlideProps {
  setup: string;
  theme: ThemeColors;
}

export const SetupSlide: React.FC<SetupSlideProps> = ({ setup, theme }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const textOpacity = interpolate(frame, [0, 8], [0, 1], {
    extrapolateRight: "clamp",
  });
  const textY = spring({
    frame,
    fps,
    from: 15,
    to: 0,
    config: VIDEO_CONFIG.SPRING_CONFIGS.textEntrance,
  });

  const fontSize = setup.length > 80 ? 56 : 64;

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
      }}
    >
      <div
        style={{
          opacity: textOpacity,
          transform: `translateY(${textY}px)`,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize,
          fontWeight: 600,
          color: theme.text,
          textAlign: "center",
          lineHeight: 1.4,
          maxWidth: 900,
          textShadow:
            "0 3px 24px rgba(0, 0, 0, 0.9), 0 1px 4px rgba(0, 0, 0, 0.8)",
        }}
      >
        {setup}
      </div>
    </AbsoluteFill>
  );
};
