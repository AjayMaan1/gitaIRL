import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { VIDEO_CONFIG } from "../config";
import { ThemeColors, LiteralTranslation } from "../types";
import { breathingGlow } from "../utils";
import { KaraokeCaption } from "./KaraokeCaption";

// Design: Sacred/premium golden text hierarchy on cinematic background.
// Flex column with margin-based spacing. Glassmorphism pill for English hero.

const CLAMP = {
  extrapolateLeft: "clamp" as const,
  extrapolateRight: "clamp" as const,
};

interface EnglishSlideProps {
  chapter: number;
  verse: number;
  chapterMeaning: string;
  /** Chapter name (e.g. "Sankhya Yoga") — preferred label; yogaPath kept as fallback */
  chapterNameEnglish?: string;
  yogaPath?: string;
  sanskritLines: string[];
  /** Credited verbatim translation. Rendered BETWEEN the Devanagari and the summary. */
  literalTranslation?: LiteralTranslation;
  /** "2.47" or "2.62–63" for multi-verse units */
  unitLabel?: string;
  speaker?: string;
  speakerRole?: string;
  overallSummary: string;
  theme: ThemeColors;
  fps: number;
}

export const EnglishSlide: React.FC<EnglishSlideProps> = ({
  chapter,
  verse,
  chapterMeaning,
  chapterNameEnglish,
  yogaPath,
  sanskritLines,
  literalTranslation,
  unitLabel,
  speaker,
  speakerRole,
  overallSummary,
  theme,
  fps,
}) => {
  const frame = useCurrentFrame();
  const { fps: videoFps } = useVideoConfig();
  const cfg = VIDEO_CONFIG.ENGLISH_SLIDE;

  // Staggered reveal
  const titleOpacity = interpolate(frame, [0, 9], [0, 1], CLAMP);
  const dividerOpacity = interpolate(frame, [4, 12], [0, 0.8], CLAMP);
  const dividerWidth = interpolate(frame, [4, 16], [0, cfg.dividerWidth], CLAMP);

  // Breathing golden glow on title and divider
  const glow = breathingGlow(frame, videoFps, cfg.goldColor);
  const refOpacity = interpolate(frame, [6, 15], [0, 1], CLAMP);
  const sanskritOpacity = interpolate(frame, [12, 22], [0, 0.85], CLAMP);
  const yogaOpacity = interpolate(frame, [20, 30], [0, 0.7], CLAMP);
  const literalOpacity = interpolate(frame, [18, 30], [0, 1], CLAMP);

  const visibleSanskrit = sanskritLines.slice(0, cfg.sanskritMaxLines);
  const isUnit = !!unitLabel && unitLabel.includes("–");
  const refLabel = isUnit
    ? `Chapter ${chapter}  ·  Verses ${unitLabel!.split(".")[1]}`
    : `Chapter ${chapter}  ·  Verse ${verse}`;
  const hasLiteral = !!(literalTranslation && literalTranslation.text);
  // The credited translation must fit the slide: > 45 words -> first sentence + ellipsis (full text in caption)
  const literalText = (() => {
    const t = literalTranslation?.text ?? "";
    if (t.split(/\s+/).filter(Boolean).length <= 45) return t;
    const first = t.split(/(?<=[.!?])\s+/)[0] ?? t;
    return first.endsWith(".") || first.endsWith("!") || first.endsWith("?") ? `${first} …` : `${first}…`;
  })();
  const speakerNote =
    speakerRole && speakerRole !== "teacher" && speaker ? `${speaker} speaking · ` : "";

  return (
    <>
      {/* Upper section: flex column, margin-based spacing */}
      <div
        style={{
          position: "absolute",
          top: cfg.brandTop,
          left: 0,
          right: 0,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          zIndex: 10,
        }}
      >
        {/* 1. BHAGAVAD GITA */}
        <div
          style={{
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize: cfg.brandFontSize,
            fontWeight: 500,
            letterSpacing: cfg.brandLetterSpacing,
            color: cfg.goldColor,
            opacity: titleOpacity,
            textTransform: "uppercase" as const,
            textShadow: `0 2px 12px rgba(0, 0, 0, 0.6), ${glow}`,
          }}
        >
          Bhagavad Gita
        </div>

        {/* 2. CHAPTER X · VERSE Y */}
        <div
          style={{
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize: cfg.refFontSize,
            fontWeight: 500,
            letterSpacing: cfg.refLetterSpacing,
            color: cfg.goldColor,
            opacity: refOpacity * 0.8,
            textTransform: "uppercase" as const,
            textShadow: "0 1px 8px rgba(0, 0, 0, 0.4)",
            marginTop: cfg.refMarginTop,
          }}
        >
          {refLabel}
        </div>

        {/* 3. Separator line — grows from center, breathing glow */}
        <div
          style={{
            width: dividerWidth,
            height: cfg.dividerHeight,
            backgroundColor: cfg.goldColor,
            opacity: dividerOpacity,
            marginTop: cfg.dividerMarginTop,
            boxShadow: glow,
          }}
        />

        {/* 4. Sanskrit verse */}
        <div
          style={{
            marginTop: cfg.sanskritMarginTop,
            paddingLeft: cfg.sanskritMarginHorizontal,
            paddingRight: cfg.sanskritMarginHorizontal,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 4,
            opacity: sanskritOpacity,
          }}
        >
          {visibleSanskrit.map((line, i) => (
            <div
              key={i}
              style={{
                fontFamily: VIDEO_CONFIG.FONTS.sanskrit,
                fontSize: cfg.sanskritFontSize,
                lineHeight: cfg.sanskritLineHeight,
                fontWeight: 400,
                color: cfg.sanskritColor,
                textAlign: "center",
                textShadow: "0 1px 8px rgba(0, 0, 0, 0.5)",
              }}
            >
              {line}
            </div>
          ))}
        </div>

        {/* 4b. Literal translation — credited, verbatim (translation ≠ interpretation) */}
        {hasLiteral && (
          <div
            style={{
              marginTop: cfg.literalMarginTop,
              paddingLeft: cfg.literalMarginHorizontal,
              paddingRight: cfg.literalMarginHorizontal,
              opacity: literalOpacity,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 6,
            }}
          >
            <div
              style={{
                fontFamily: VIDEO_CONFIG.FONTS.heading,
                fontSize: cfg.literalFontSize,
                lineHeight: cfg.literalLineHeight,
                fontWeight: 400,
                color: cfg.literalColor,
                textAlign: "center",
                textShadow: "0 2px 10px rgba(0, 0, 0, 0.6)",
              }}
            >
              “{literalText}”
            </div>
            <div
              style={{
                fontFamily: VIDEO_CONFIG.FONTS.heading,
                fontSize: cfg.literalCreditFontSize,
                fontStyle: "italic",
                color: cfg.literalCreditColor,
                textAlign: "center",
              }}
            >
              {speakerNote}translation: {literalTranslation!.author}
            </div>
          </div>
        )}

        {/* 5. Chapter name (correct label; yogaPath/chapterMeaning as fallbacks) */}
        {(chapterNameEnglish || yogaPath || chapterMeaning) && (
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: cfg.attributionFontSize,
              fontStyle: "italic",
              fontWeight: 400,
              color: cfg.goldColor,
              opacity: yogaOpacity,
              marginTop: cfg.attributionMarginTop,
              textShadow: "0 1px 6px rgba(0, 0, 0, 0.4)",
            }}
          >
            {chapterNameEnglish || yogaPath || chapterMeaning}
          </div>
        )}
      </div>

      {/* 6. Summary — the angle's paraphrase, explicitly labelled so it is never mistaken for the translation */}
      <KaraokeCaption
        label={hasLiteral ? cfg.summaryLabel : undefined}
        text={overallSummary || ""}
        startFrame={0}
        fontSize={cfg.captionFontSize}
        color="rgba(255, 255, 255, 0.4)"
        highlightColor="#FFFFFF"
        wordsPerSecond={VIDEO_CONFIG.READING_SPEED.english}
        fps={fps}
        bottom={cfg.captionBottom}
        showPill={false}
        fontWeight={cfg.captionFontWeight}
        lineHeight={cfg.captionLineHeight}
        pillBg={`rgba(0, 0, 0, ${cfg.captionBgOpacity})`}
        pillBlur={cfg.captionBlur}
        pillRadius={cfg.captionBorderRadius}
        pillPadding={cfg.captionPadding}
        pillBorder={cfg.captionBorder}
        customShadow={cfg.captionShadow}
      />
    </>
  );
};
