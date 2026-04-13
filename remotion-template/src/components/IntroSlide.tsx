import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { ThemeColors } from "../types";

interface IntroSlideProps {
  speaker: string;
  chapter: number;
  verse: number;
  chapterNameEnglish: string;
  yogaPath: string;
  theme: ThemeColors;
  slideIndex: number; // 0 = first intro, 1 = second intro
}

export const IntroSlide: React.FC<IntroSlideProps> = ({
  speaker,
  chapter,
  verse,
  chapterNameEnglish,
  yogaPath,
  theme,
  slideIndex,
}) => {
  const frame = useCurrentFrame();

  const titleOpacity = interpolate(frame, [10, 25], [0, 1], {
    extrapolateRight: "clamp",
  });
  const titleY = interpolate(frame, [10, 25], [20, 0], {
    extrapolateRight: "clamp",
  });
  const subtitleOpacity = interpolate(frame, [25, 40], [0, 1], {
    extrapolateRight: "clamp",
  });
  const lineOpacity = interpolate(frame, [20, 32], [0, 1], {
    extrapolateRight: "clamp",
  });
  const lineWidth = interpolate(frame, [20, 35], [0, 80], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        // Push content slightly below center to account for bottom safe zone
        padding: "200px 60px 420px 60px",
      }}
    >
      {slideIndex === 0 ? (
        <>
          {/* First slide: BHAGAVAD GITA + accent line + verse number */}
          <div
            style={{
              opacity: titleOpacity,
              transform: `translateY(${titleY}px)`,
              fontFamily: "'Inter', sans-serif",
              fontSize: 36,
              fontWeight: 700,
              letterSpacing: 3,
              color: theme.accent,
              textTransform: "uppercase",
              textShadow: "0 2px 16px rgba(0, 0, 0, 0.7)",
            }}
          >
            BHAGAVAD GITA
          </div>
          {/* Accent line divider */}
          <div
            style={{
              opacity: lineOpacity,
              width: lineWidth,
              height: 2,
              background: theme.accent,
              marginTop: 20,
              marginBottom: 20,
              borderRadius: 1,
            }}
          />
          <div
            style={{
              opacity: subtitleOpacity,
              fontFamily: "'Cormorant Garamond', serif",
              fontSize: 80,
              fontWeight: 700,
              color: theme.text,
              textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
            }}
          >
            {chapter}.{verse}
          </div>
          <div
            style={{
              opacity: subtitleOpacity,
              fontFamily: "'Inter', sans-serif",
              fontSize: 26,
              fontWeight: 500,
              color: theme.textSecondary,
              marginTop: 16,
              letterSpacing: 1,
              textShadow: "0 2px 10px rgba(0, 0, 0, 0.6)",
            }}
          >
            {speaker}
          </div>
        </>
      ) : (
        <>
          {/* Second slide: Chapter name + yoga path */}
          <div
            style={{
              opacity: titleOpacity,
              transform: `translateY(${titleY}px)`,
              fontFamily: "'Cormorant Garamond', serif",
              fontSize: 56,
              fontWeight: 600,
              color: theme.text,
              textAlign: "center",
              textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
            }}
          >
            Chapter {chapter}: {chapterNameEnglish}
          </div>
          {/* Accent line divider */}
          <div
            style={{
              opacity: lineOpacity,
              width: lineWidth,
              height: 2,
              background: theme.accent,
              marginTop: 24,
              marginBottom: 24,
              borderRadius: 1,
            }}
          />
          <div
            style={{
              opacity: subtitleOpacity,
              display: "inline-flex",
              background: `${theme.primary}88`,
              borderRadius: 24,
              padding: "8px 28px",
              border: `1px solid ${theme.accent}44`,
            }}
          >
            <span
              style={{
                fontFamily: "'Inter', sans-serif",
                fontSize: 22,
                fontWeight: 600,
                color: theme.accent,
                letterSpacing: 2,
              }}
            >
              {yogaPath.toUpperCase()}
            </span>
          </div>
        </>
      )}
    </AbsoluteFill>
  );
};
