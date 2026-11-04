import React from "react";
import {
  AbsoluteFill,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { ThemeColors } from "../types";
import { VIDEO_CONFIG } from "../config";

interface VerseStampSlideProps {
  chapter: number;
  verse: number;
  sanskritLine?: string;
  unitLabel?: string;
  literalTranslation?: { text: string; author: string };
  applyToday?: string;
  theme: ThemeColors;
}

export const VerseStampSlide: React.FC<VerseStampSlideProps> = ({
  chapter,
  verse,
  sanskritLine,
  unitLabel,
  literalTranslation,
  applyToday,
  theme,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  // Om watermark: slow rotation + scale pulse
  const omRotation = interpolate(frame, [0, durationInFrames], [0, 3], {
    extrapolateRight: "clamp",
  });
  const omBreath = Math.sin((frame / (fps * 4)) * Math.PI * 2);
  const omScale = 1 + omBreath * 0.01;

  const actionOpacity = interpolate(frame, [0, 10], [0, 1], {
    extrapolateRight: "clamp",
  });
  const actionScale = interpolate(frame, [0, 10], [0.95, 1], {
    extrapolateRight: "clamp",
  });
  const refOpacity = interpolate(frame, [8, 18], [0, 1], {
    extrapolateRight: "clamp",
  });
  const sanskritOpacity = interpolate(frame, [14, 24], [0, 0.5], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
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
          fontSize: 260,
          color: theme.primary,
          opacity: 0.08,
          pointerEvents: "none",
        }}
      >
        ॐ
      </div>

      {/* Apply today action line */}
      {applyToday && (
        <div
          style={{
            opacity: actionOpacity,
            transform: `scale(${actionScale})`,
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize: applyToday.length > 50 ? 44 : 52,
            fontWeight: 700,
            color: theme.text,
            textAlign: "center",
            lineHeight: 1.35,
            maxWidth: 900,
            textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
          }}
        >
          {applyToday}
        </div>
      )}

      {/* Verse reference */}
      <div
        style={{
          opacity: refOpacity,
          fontFamily: VIDEO_CONFIG.FONTS.body,
          fontSize: 28,
          fontWeight: 600,
          color: theme.accent,
          marginTop: 32,
          letterSpacing: 2,
          textShadow: "0 2px 10px rgba(0, 0, 0, 0.6)",
        }}
      >
        BG {unitLabel || `${chapter}.${verse}`}
      </div>

      {/* Sanskrit line */}
      {sanskritLine && (
        <div
          style={{
            opacity: sanskritOpacity,
            fontFamily: VIDEO_CONFIG.FONTS.sanskrit,
            fontSize: 22,
            color: theme.sanskritColor,
            textAlign: "center",
            marginTop: 12,
            textShadow: "0 2px 8px rgba(0, 0, 0, 0.5)",
          }}
        >
          {sanskritLine}
        </div>
      )}

      {/* Credited literal translation (small) */}
      {literalTranslation?.text && (
        <div
          style={{
            opacity: sanskritOpacity,
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize: 20,
            color: "rgba(255, 248, 235, 0.85)",
            textAlign: "center",
            marginTop: 10,
            maxWidth: 860,
            textShadow: "0 2px 8px rgba(0, 0, 0, 0.5)",
          }}
        >
          “{literalTranslation.text}” — tr. {literalTranslation.author}
        </div>
      )}
    </AbsoluteFill>
  );
};
