import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { VIDEO_CONFIG } from "../config";
import { breathingGlow } from "../utils";

interface SanskritTextProps {
  lines: string[];
  fontSize?: number;
  color?: string;
  transliteration?: string;
  showTransliteration?: boolean;
  fadeInFrame?: number;
  title?: string;
  subtitle?: string;
  accentColor?: string;
  subtitleColor?: string;
}

function computeFontSize(lines: string[], baseFontSize: number): number {
  const lineCount = lines.length;
  const maxLineLength = Math.max(...lines.map((l) => l.length));

  // Scale down for many lines
  let size = baseFontSize;
  if (lineCount > 4) size = baseFontSize * 0.7;
  else if (lineCount > 3) size = baseFontSize * 0.8;
  else if (lineCount > 2) size = baseFontSize * 0.9;

  // Ensure the longest line fits in available width (1080px - 120px padding = 960px).
  // Devanagari glyphs average ~0.6em wide.
  const availableWidth = 960;
  const charWidthRatio = 0.5;
  const maxFitSize = availableWidth / (maxLineLength * charWidthRatio);
  size = Math.min(size, maxFitSize);

  return Math.round(size);
}

export const SanskritText: React.FC<SanskritTextProps> = ({
  lines,
  fontSize = 64,
  color = "#FFD700",
  transliteration,
  showTransliteration = false,
  fadeInFrame = 0,
  title,
  subtitle,
  accentColor,
  subtitleColor,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = fadeInFrame;

  // Breathing glow for accent elements
  const glow = breathingGlow(frame, fps, accentColor || color);

  // Staggered reveal: title → subtitle → accent line → verse → transliteration
  const titleOpacity = interpolate(frame, [f, f + 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const subtitleOpacity = interpolate(frame, [f + 6, f + 16], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const lineWidth = interpolate(frame, [f + 10, f + 22], [0, 60], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const verseOpacity = interpolate(frame, [f + 14, f + 24], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const translitOpacity = interpolate(frame, [f + 22, f + 32], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const adjustedSize = computeFontSize(lines, fontSize);

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 12,
        padding: "0 60px",
      }}
    >
      {title && (
        <div
          style={{
            opacity: titleOpacity,
            fontFamily: "'Noto Sans Devanagari', serif",
            fontSize: 44,
            fontWeight: 600,
            color: accentColor || color,
            letterSpacing: 3,
            textAlign: "center",
            textShadow: `0 2px 12px rgba(0, 0, 0, 0.6), ${glow}`,
          }}
        >
          {title}
        </div>
      )}
      {subtitle && (
        <div
          style={{
            opacity: subtitleOpacity,
            fontFamily: "'Noto Sans Devanagari', serif",
            fontSize: 28,
            fontWeight: 500,
            color: subtitleColor || "rgba(255, 255, 255, 0.7)",
            letterSpacing: 2,
            textAlign: "center",
            textShadow: "0 2px 8px rgba(0, 0, 0, 0.5)",
          }}
        >
          {subtitle}
        </div>
      )}
      {title && (
        <div
          style={{
            width: lineWidth,
            height: 2,
            background: accentColor || color,
            borderRadius: 1,
            marginTop: 4,
            marginBottom: 8,
            boxShadow: glow,
          }}
        />
      )}
      <div style={{ opacity: verseOpacity }}>
        {lines.map((line, i) => (
          <div
            key={i}
            style={{
              fontFamily: "'Noto Sans Devanagari', 'Tiro Devanagari Sanskrit', serif",
              fontSize: adjustedSize,
              color,
              textAlign: "center",
              lineHeight: 1.5,
              textShadow: "0 3px 16px rgba(0, 0, 0, 0.7)",
            }}
          >
            {line}
          </div>
        ))}
      </div>
      {showTransliteration && transliteration && (
        <div
          style={{
            opacity: translitOpacity,
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize: 36,
            fontStyle: "italic",
            color: "rgba(255, 255, 255, 0.7)",
            textAlign: "center",
            marginTop: 8,
            lineHeight: 1.4,
          }}
        >
          {transliteration}
        </div>
      )}
    </div>
  );
};
