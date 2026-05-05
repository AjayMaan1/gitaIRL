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
import { breathingGlow } from "../utils";

interface ApplyTodaySlideProps {
  applyToday: string;
  applyTodayContext?: string;
  applyTodayEmphasis?: string;
  showLabel?: boolean;
  theme: ThemeColors;
}

function computeEmphasisFontSize(text: string): number {
  if (text.length > 80) return 48;
  if (text.length > 50) return 56;
  return 64;
}

function computeApplyTodayFontSize(text: string): number {
  if (text.length > 120) return 44;
  if (text.length > 80) return 48;
  return 56;
}

export const ApplyTodaySlide: React.FC<ApplyTodaySlideProps> = ({
  applyToday,
  applyTodayContext,
  applyTodayEmphasis,
  showLabel = true,
  theme,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const hasSplit = !!(applyTodayContext && applyTodayEmphasis);

  // Header animations
  const labelOp = interpolate(frame, [0, 15], [0, 1], {
    extrapolateRight: "clamp",
  });

  // Context text fade-in
  const contextOp = interpolate(frame, [15, 35], [0, 1], {
    extrapolateRight: "clamp",
  });

  // Separator line — animated between context and emphasis
  const lineWidth = interpolate(frame, [30, 45], [0, 600], {
    extrapolateRight: "clamp",
  });

  // Emphasis text — delayed entrance for dramatic impact
  const emphasisOp = interpolate(frame, [40, 55], [0, 1], {
    extrapolateRight: "clamp",
  });
  const emphasisScale = spring({
    frame: frame - 40,
    fps,
    from: 0.95,
    to: 1,
    config: VIDEO_CONFIG.SPRING_CONFIGS.scaleSettle,
  });

  // Breathing glow on emphasis text
  const glow = breathingGlow(frame, fps, "#E7C9A4", 4, 8, 20, 0.15, 0.35);

  // Fallback: single-block layout (old data without split fields)
  if (!hasSplit) {
    const textOp = interpolate(frame, [15, 35], [0, 1], {
      extrapolateRight: "clamp",
    });
    const fallbackLineWidth = interpolate(frame, [10, 22], [0, 600], {
      extrapolateRight: "clamp",
    });
    const textScale = spring({
      frame: frame - 15,
      fps,
      from: 0.95,
      to: 1,
      config: VIDEO_CONFIG.SPRING_CONFIGS.scaleSettle,
    });
    const fontSize = computeApplyTodayFontSize(applyToday);

    return (
      <AbsoluteFill
        style={{
          justifyContent: "center",
          alignItems: "center",
          padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
        }}
      >
        {showLabel && (
        <div
          style={{
            opacity: labelOp,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            marginBottom: 36,
            marginTop: -200,
          }}
        >
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: 70,
              fontWeight: 500,
              letterSpacing: 8,
              color: "#E7C9A4",
              textTransform: "uppercase",
            }}
          >
            TRY THIS TODAY
          </div>
          <div
            style={{
              width: fallbackLineWidth,
              height: 3,
              background:
                "radial-gradient(ellipse at center, #C9AB8A 0%, #C9AB8A 30%, transparent 100%)",
              marginTop: 16,
            }}
          />
        </div>
        )}
        <div
          style={{
            opacity: textOp,
            transform: `scale(${textScale})`,
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize,
            fontWeight: 700,
            color: theme.text,
            textAlign: "center",
            lineHeight: 1.3,
            maxWidth: 900,
            marginTop: 80,
            textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
          }}
        >
          {applyToday}
        </div>
      </AbsoluteFill>
    );
  }

  // Two-section layout: muted context → separator → bold emphasis
  const emphasisFontSize = computeEmphasisFontSize(applyTodayEmphasis);

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
      }}
    >
      {/* "TRY THIS TODAY" header */}
      {showLabel && (
      <div
        style={{
          opacity: labelOp,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize: 70,
          fontWeight: 500,
          letterSpacing: 8,
          color: "#E7C9A4",
          textTransform: "uppercase",
          marginTop: -160,
          marginBottom: 40,
        }}
      >
        TRY THIS TODAY
      </div>
      )}

      {/* Context text — muted, italic, smaller */}
      <div
        style={{
          opacity: contextOp,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize: 40,
          fontWeight: 400,
          fontStyle: "italic",
          color: "#C9AB8A",
          textAlign: "center",
          lineHeight: 1.4,
          maxWidth: 800,
          marginBottom: 30,
          textShadow: "0 2px 12px rgba(0, 0, 0, 0.5)",
        }}
      >
        {applyTodayContext}
      </div>

      {/* Separator line — bold center, fading edges */}
      <div
        style={{
          width: lineWidth,
          height: 3,
          background:
            "radial-gradient(ellipse at center, #C9AB8A 0%, #C9AB8A 30%, transparent 100%)",
          marginBottom: 30,
        }}
      />

      {/* Emphasis text — large, bold, white with breathing glow */}
      <div
        style={{
          opacity: emphasisOp,
          transform: `scale(${emphasisScale})`,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize: emphasisFontSize,
          fontWeight: 700,
          color: theme.text,
          textAlign: "center",
          lineHeight: 1.3,
          maxWidth: 900,
          textShadow: `0 3px 20px rgba(0, 0, 0, 0.7), ${glow}`,
        }}
      >
        {applyTodayEmphasis}
      </div>
    </AbsoluteFill>
  );
};
