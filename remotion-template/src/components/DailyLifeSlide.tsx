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
import { KaraokeCaption } from "./KaraokeCaption";

interface DailyLifeSlideProps {
  dailyLifeExample: string;
  theme: ThemeColors;
  fps: number;
  durationInFrames?: number;
}

const DAILY_LIFE_LABELS = [
  "IN YOUR DAILY LIFE",
  "SOUND FAMILIAR?",
  "RECOGNIZE THIS?",
  "THIS IS YOU",
];

export const DailyLifeSlide: React.FC<DailyLifeSlideProps> = ({
  dailyLifeExample,
  theme,
  fps,
  durationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps: videoFps } = useVideoConfig();

  // If the slide has a fixed duration, truncate text to fit the karaoke timing.
  // Reserve 1s for fade-in/label animation, use the rest for reading.
  const displayText = React.useMemo(() => {
    if (!durationInFrames || !dailyLifeExample) return dailyLifeExample;
    const readableSeconds = durationInFrames / videoFps - 1;
    const maxWords = Math.floor(readableSeconds * VIDEO_CONFIG.READING_SPEED.english);
    const words = dailyLifeExample.split(/\s+/);
    if (words.length <= maxWords) return dailyLifeExample;
    // Truncate at the nearest sentence boundary within the word limit
    const truncated = words.slice(0, maxWords).join(" ");
    const lastSentenceEnd = truncated.search(/[.!?][^.!?]*$/);
    if (lastSentenceEnd > 0) {
      return truncated.slice(0, lastSentenceEnd + 1);
    }
    return truncated;
  }, [durationInFrames, dailyLifeExample, videoFps]);

  // Rotate label based on text hash for per-verse variety
  const labelIndex = dailyLifeExample.length % DAILY_LIFE_LABELS.length;
  const label = DAILY_LIFE_LABELS[labelIndex];

  const labelOp = interpolate(frame, [0, 15], [0, 1], {
    extrapolateRight: "clamp",
  });
  const lineWidth = interpolate(frame, [10, 22], [0, 60], {
    extrapolateRight: "clamp",
  });

  // Accent bar grows from 0 to full height, then breathes
  const barScale = spring({
    frame: frame - 10,
    fps: videoFps,
    from: 0,
    to: 1,
    config: VIDEO_CONFIG.SPRING_CONFIGS.accentReveal,
  });
  const barBreath = 1 + Math.sin((frame / (videoFps * 3)) * Math.PI * 2) * 0.02;

  return (
    <AbsoluteFill>
      {/* Upper label + accent line */}
      <div
        style={{
          position: "absolute",
          top: VIDEO_CONFIG.SPACING.slideTop + 40,
          left: VIDEO_CONFIG.SPACING.slideHorizontal,
          right: VIDEO_CONFIG.SPACING.slideHorizontal,
          display: "flex",
          flexDirection: "column",
          alignItems: "flex-start",
          zIndex: 10,
        }}
      >
        <div
          style={{
            opacity: labelOp,
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 26,
            fontWeight: 600,
            letterSpacing: 2,
            color: theme.accent,
            textTransform: "uppercase",
            textShadow: "0 2px 10px rgba(0, 0, 0, 0.6)",
            marginBottom: 12,
          }}
        >
          {label}
        </div>
        {/* Decorative accent line */}
        <div
          style={{
            opacity: labelOp,
            width: lineWidth,
            height: 2,
            background: theme.accent,
            borderRadius: 1,
            transform: `scaleX(${barScale * barBreath})`,
            transformOrigin: "left",
          }}
        />
      </div>

      {/* Word-by-word karaoke text in lower portion */}
      <KaraokeCaption
        text={displayText || ""}
        startFrame={0}
        fontSize={46}
        color="rgba(255, 255, 255, 0.4)"
        highlightColor="#FFFFFF"
        wordsPerSecond={VIDEO_CONFIG.READING_SPEED.english}
        fps={fps}
        bottom={520}
        showPill={false}
        fontWeight={400}
        lineHeight={1.4}
        pillBg="rgba(0, 0, 0, 0.35)"
        pillBlur={12}
        pillRadius={20}
        pillPadding={50}
        pillBorder="1px solid rgba(255, 255, 255, 0.1)"
        customShadow="0px 6px 15px rgba(0,0,0,0.7)"
      />
    </AbsoluteFill>
  );
};
