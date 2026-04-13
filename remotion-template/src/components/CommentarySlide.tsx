import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { CommentaryHighlight, ThemeColors } from "../types";
import { VIDEO_CONFIG } from "../config";

interface CommentarySlideProps {
  commentaryHighlight: CommentaryHighlight | null;
  theme: ThemeColors;
}

function computeCommentaryFontSize(text: string): number {
  if (text.length > 180) return 36;
  if (text.length > 120) return 40;
  return 44;
}

export const CommentarySlide: React.FC<CommentarySlideProps> = ({
  commentaryHighlight: ch,
  theme,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!ch) return null;

  const quoteOp = interpolate(frame, [0, 12], [0, 0.2], {
    extrapolateRight: "clamp",
  });
  const textOp = interpolate(frame, [8, 28], [0, 1], {
    extrapolateRight: "clamp",
  });
  const textY = spring({
    frame: frame - 8,
    fps,
    from: 20,
    to: 0,
    config: VIDEO_CONFIG.SPRING_CONFIGS.textEntrance,
  });
  const authorOp = interpolate(frame, [25, 40], [0, 1], {
    extrapolateRight: "clamp",
  });

  const fontSize = computeCommentaryFontSize(ch.text);

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
      }}
    >
      {/* Large decorative opening quote */}
      <div
        style={{
          position: "absolute",
          top: "28%",
          left: VIDEO_CONFIG.SPACING.slideHorizontal + 10,
          opacity: quoteOp,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize: 200,
          fontWeight: 700,
          color: theme.accent,
          lineHeight: 1,
          pointerEvents: "none",
        }}
      >
        &ldquo;
      </div>

      {/* Quote text */}
      <div
        style={{
          opacity: textOp,
          transform: `translateY(${textY}px)`,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize,
          fontWeight: 500,
          fontStyle: "italic",
          color: theme.text,
          textAlign: "center",
          lineHeight: 1.45,
          maxWidth: 880,
          textShadow: "0 3px 24px rgba(0, 0, 0, 0.8), 0 1px 4px rgba(0, 0, 0, 0.6)",
        }}
      >
        {ch.text}
      </div>

      {/* Author attribution — subtle, appears after text */}
      <div
        style={{
          opacity: authorOp,
          fontFamily: VIDEO_CONFIG.FONTS.body,
          fontSize: 22,
          fontWeight: 500,
          color: theme.textSecondary,
          marginTop: 28,
          letterSpacing: 1,
          textShadow: "0 2px 10px rgba(0, 0, 0, 0.6)",
        }}
      >
        {ch.author}
      </div>
    </AbsoluteFill>
  );
};
