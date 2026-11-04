import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { VIDEO_CONFIG } from "../config";

interface KaraokeCaptionProps {
  text: string;
  startFrame: number;
  wordsPerSecond?: number;
  fontSize?: number;
  color?: string;
  highlightColor?: string;
  fps?: number;
  bottom?: number;
  showPill?: boolean;
  fontWeight?: number;
  lineHeight?: number;
  pillBg?: string;
  pillBlur?: number;
  pillRadius?: number;
  pillPadding?: number;
  pillBorder?: string;
  customShadow?: string;
  /** Small caps label rendered above the word flow (e.g. "In today's words") */
  label?: string;
  labelColor?: string;
}

export const KaraokeCaption: React.FC<KaraokeCaptionProps> = ({
  text,
  startFrame,
  wordsPerSecond = 2.5,
  fontSize = 52,
  color = "rgba(240, 232, 208, 0.45)",
  highlightColor = "#F0E8D0",
  fps = 30,
  bottom,
  showPill = true,
  fontWeight = 500,
  lineHeight = 1.5,
  pillBg,
  pillBlur,
  pillRadius,
  pillPadding,
  pillBorder,
  customShadow,
  label,
  labelColor,
}) => {
  const frame = useCurrentFrame();

  // Split into sentences, then process current sentence
  const sentences = text
    .split(/(?<=[.!?])\s+/)
    .filter((s) => s.trim().length > 0);

  // Calculate frame ranges for each sentence
  let currentSentenceStart = startFrame;
  const sentenceRanges: { sentence: string; start: number; end: number }[] = [];

  for (const sentence of sentences) {
    const words = sentence.split(/\s+/);
    const durationFrames = Math.ceil((words.length / wordsPerSecond) * fps);
    sentenceRanges.push({
      sentence,
      start: currentSentenceStart,
      end: currentSentenceStart + durationFrames,
    });
    // Natural pause: longer after questions, standard after statements
    const lastChar = sentence.trim().slice(-1);
    const pauseSeconds = lastChar === "?" ? 0.8 : 0.5;
    currentSentenceStart += durationFrames + Math.ceil(fps * pauseSeconds);
  }

  // Find current active sentence
  const activeSentence = sentenceRanges.find(
    (s) => frame >= s.start && frame < s.end + fps * 0.3
  );

  if (!activeSentence) return null;

  const words = activeSentence.sentence.split(/\s+/);
  const framesPerWord = Math.ceil(
    ((activeSentence.end - activeSentence.start) / words.length)
  );

  // Fade in the sentence
  const sentenceOpacity = interpolate(
    frame,
    [activeSentence.start, activeSentence.start + 10],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  return (
    <div
      style={{
        position: "absolute",
        bottom: bottom ?? VIDEO_CONFIG.SPACING.captionBottom,
        left: VIDEO_CONFIG.SPACING.captionHorizontal,
        right: VIDEO_CONFIG.SPACING.captionRight,
        opacity: sentenceOpacity,
      }}
    >
      {label ? (
        <div
          style={{
            textAlign: "center",
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize: 26,
            letterSpacing: "0.18em",
            textTransform: "uppercase",
            color: labelColor ?? "rgba(212, 175, 55, 0.85)",
            marginBottom: 14,
            textShadow: "0 1px 8px rgba(0, 0, 0, 0.6)",
          }}
        >
          {label}
        </div>
      ) : null}
      <div
        style={{
          ...(showPill
            ? {
                background: pillBg ?? "rgba(0, 0, 0, 0.6)",
                borderRadius: pillRadius ?? 20,
                padding: pillPadding ?? "24px 32px",
                backdropFilter: `blur(${pillBlur ?? 12}px)`,
                WebkitBackdropFilter: `blur(${pillBlur ?? 12}px)`,
                ...(pillBorder ? { border: pillBorder } : {}),
              }
            : {}),
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "6px 10px",
          lineHeight,
        }}
      >
        {words.map((word, i) => {
          const wordFrame = activeSentence.start + i * framesPerWord;
          const isHighlighted = frame >= wordFrame;

          // Brief warm glow pulse when word activates (4 frames)
          const framesSinceHighlight = frame - wordFrame;
          const glowOpacity =
            isHighlighted && framesSinceHighlight >= 0 && framesSinceHighlight <= 4
              ? interpolate(framesSinceHighlight, [0, 4], [0.5, 0], {
                  extrapolateRight: "clamp",
                })
              : 0;
          const activationGlow =
            glowOpacity > 0
              ? `, 0 0 16px rgba(212, 175, 55, ${glowOpacity})`
              : "";

          const pillShadow = isHighlighted
            ? `0 0 12px rgba(255, 255, 255, 0.3), 0 1px 6px rgba(0, 0, 0, 0.5)${activationGlow}`
            : "0 1px 6px rgba(0, 0, 0, 0.5)";
          const noPillShadow = isHighlighted
            ? `0 2px 16px rgba(0, 0, 0, 0.9), 0 0 40px rgba(0, 0, 0, 0.5)${activationGlow}`
            : "0 2px 12px rgba(0, 0, 0, 0.8), 0 0 30px rgba(0, 0, 0, 0.4)";

          return (
            <span
              key={i}
              style={{
                fontFamily: VIDEO_CONFIG.FONTS.heading,
                fontSize,
                fontWeight,
                color: isHighlighted ? highlightColor : color,
                transition: "color 0.1s",
                textShadow: customShadow ?? (showPill ? pillShadow : noPillShadow),
              }}
            >
              {word}
            </span>
          );
        })}
      </div>
    </div>
  );
};
