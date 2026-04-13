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

interface OutroSlideProps {
  theme: ThemeColors;
  takeaway?: string;
  handle?: string;
}

export const OutroSlide: React.FC<OutroSlideProps> = ({
  theme,
  takeaway,
  handle = "@GitaIRL",
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const bgOpacity = interpolate(frame, [0, 12], [0, 1], {
    extrapolateRight: "clamp",
  });
  const takeawayOpacity = interpolate(frame, [5, 20], [0, 1], {
    extrapolateRight: "clamp",
  });
  const takeawayY = spring({
    frame: frame - 5,
    fps,
    from: 15,
    to: 0,
    config: VIDEO_CONFIG.SPRING_CONFIGS.textEntrance,
  });
  const ctaOpacity = interpolate(frame, [25, 40], [0, 1], {
    extrapolateRight: "clamp",
  });

  const fontSize = takeaway
    ? takeaway.length > 100 ? 44 : takeaway.length > 60 ? 52 : 60
    : 56;

  // Om watermark: slow rotation + scale pulse
  const { durationInFrames } = useVideoConfig();
  const omRotation = interpolate(frame, [0, durationInFrames], [0, 3], {
    extrapolateRight: "clamp",
  });
  const omBreath = Math.sin((frame / (fps * 4)) * Math.PI * 2);
  const omScale = 1 + omBreath * 0.01;

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        background: theme.overlay,
        opacity: bgOpacity,
        padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
      }}
    >
      {/* Om watermark — gentle rotation + breathing scale */}
      <div
        style={{
          position: "absolute",
          top: "50%",
          left: "50%",
          transform: `translate(-50%, -50%) rotate(${omRotation}deg) scale(${omScale})`,
          fontSize: 300,
          color: theme.primary,
          opacity: 0.12,
          pointerEvents: "none",
        }}
      >
        ॐ
      </div>

      {/* Takeaway — the sole hero text, the line they remember all day */}
      {takeaway && (
        <div
          style={{
            opacity: takeawayOpacity,
            transform: `translateY(${takeawayY}px)`,
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize,
            fontWeight: 700,
            fontStyle: "italic",
            color: theme.text,
            textAlign: "center",
            lineHeight: 1.4,
            maxWidth: 900,
            textShadow: "0 3px 24px rgba(0, 0, 0, 0.8), 0 1px 4px rgba(0, 0, 0, 0.6)",
          }}
        >
          {takeaway}
        </div>
      )}

      {/* Follow CTA — appears after takeaway settles */}
      <div
        style={{
          opacity: ctaOpacity,
          marginTop: 36,
          fontFamily: VIDEO_CONFIG.FONTS.body,
          fontSize: 22,
          fontWeight: 600,
          letterSpacing: 2,
          color: theme.accent,
          textAlign: "center",
          textShadow: "0 2px 10px rgba(0, 0, 0, 0.5)",
        }}
      >
        FOLLOW {handle} FOR DAILY WISDOM
      </div>
    </AbsoluteFill>
  );
};
