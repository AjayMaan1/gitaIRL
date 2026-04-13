import React, { useMemo } from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { ThemeColors } from "../types";
import { VIDEO_CONFIG } from "../config";

interface HookSlideProps {
  overallSummary: string;
  hookText?: string;
  label?: string | null;
  verseInfo?: string;
  verseBadge?: string;
  theme: ThemeColors;
  durationInFrames?: number;
}

function computeHookFontSize(text: string): number {
  const charCount = text.length;
  const { hook } = VIDEO_CONFIG.FONT_SIZES;
  const thresholds = VIDEO_CONFIG.HOOK_SIZE_THRESHOLDS;

  if (charCount > thresholds.small) return hook.small;
  if (charCount > thresholds.medium) return hook.medium;
  if (charCount > thresholds.large) return hook.large;
  return hook.xlarge;
}

export const HookSlide: React.FC<HookSlideProps> = ({
  overallSummary,
  hookText,
  label,
  verseInfo,
  verseBadge,
  theme,
  durationInFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const displayText = hookText || overallSummary;
  const showLabel = label !== null;
  const labelText = label ?? "TODAY'S GITA VERSE";
  const showVerseInfo = verseInfo !== undefined;

  const { labelFadeIn, textFadeIn, textSlideDistance } = VIDEO_CONFIG.ANIMATION_TIMING;
  const snapConfig = VIDEO_CONFIG.HOOK_SNAP;

  const labelOpacity = interpolate(frame, [0, labelFadeIn], [0, 1], {
    extrapolateRight: "clamp",
  });
  const textStart = showLabel ? labelFadeIn : 0;
  const summaryOpacity = interpolate(
    frame,
    [textStart, textStart + textFadeIn],
    [0, 1],
    {
      extrapolateRight: "clamp",
    }
  );
  const summaryY = spring({
    frame: frame - textStart,
    fps,
    from: textSlideDistance,
    to: 0,
    config: VIDEO_CONFIG.SPRING_CONFIGS.textEntrance,
  });

  // Snap animation: spring-based scale pop that complements slow Ken Burns zoom
  const snapScale = snapConfig.enabled
    ? spring({
        frame: frame - textStart,
        fps,
        from: snapConfig.scaleFrom,
        to: snapConfig.scaleTo,
        config: VIDEO_CONFIG.SPRING_CONFIGS.scaleSettle,
      })
    : 1;

  const fontSize = computeHookFontSize(displayText);
  const showLetterbox = VIDEO_CONFIG.LETTERBOX.enabledSlides.includes("hook");
  const staggerCfg = VIDEO_CONFIG.HOOK_STAGGER;
  const words = useMemo(() => displayText.split(/\s+/), [displayText]);

  // Letterbox bar animation: cinematic reveal (spring in) + retract (spring out)
  const letterboxTarget = VIDEO_CONFIG.LETTERBOX.height;
  const letterboxIn = spring({
    frame,
    fps,
    from: 0,
    to: letterboxTarget,
    config: { damping: 22, stiffness: 80, mass: 1.2 },
  });
  const exitFrame = (durationInFrames || Math.round(fps * 3)) - Math.round(fps * 0.4);
  const letterboxHeight = frame >= exitFrame
    ? spring({
        frame: frame - exitFrame,
        fps,
        from: letterboxTarget,
        to: 0,
        config: { damping: 18, stiffness: 100, mass: 0.8 },
      })
    : letterboxIn;

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
      }}
    >
      {/* Verse badge — small pill for series signaling and thumbnail identity */}
      {verseBadge && (
        <div
          style={{
            position: "absolute",
            top: VIDEO_CONFIG.SPACING.slideTop + 8,
            left: VIDEO_CONFIG.SPACING.slideHorizontal,
            opacity: labelOpacity,
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 18,
            fontWeight: 600,
            letterSpacing: 1.5,
            color: theme.text,
            background: `${theme.accent}CC`,
            padding: "6px 16px",
            borderRadius: 20,
            textShadow: "0 1px 4px rgba(0, 0, 0, 0.4)",
          }}
        >
          {verseBadge}
        </div>
      )}

      {/* Verse Info at top */}
      {showVerseInfo && (
        <div
          style={{
            position: "absolute",
            top: VIDEO_CONFIG.SPACING.slideTop,
            left: VIDEO_CONFIG.SPACING.slideHorizontal,
            right: VIDEO_CONFIG.SPACING.slideHorizontal,
            opacity: labelOpacity,
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 32,
            fontWeight: 600,
            letterSpacing: 2,
            color: theme.accent,
            textAlign: "center",
          }}
        >
          {verseInfo}
        </div>
      )}

      {/* Label */}
      {showLabel && (
        <div
          style={{
            opacity: labelOpacity,
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: VIDEO_CONFIG.FONT_SIZES.label,
            fontWeight: 700,
            letterSpacing: 4,
            color: theme.accent,
            marginBottom: 32,
            textTransform: "uppercase",
          }}
        >
          {labelText}
        </div>
      )}

      {/* Summary with snap animation + optional staggered word entrance */}
      <div
        style={{
          opacity: staggerCfg.enabled ? 1 : summaryOpacity,
          transform: `translateY(${staggerCfg.enabled ? 0 : summaryY}px) scale(${snapScale})`,
          fontFamily: VIDEO_CONFIG.FONTS.heading,
          fontSize,
          fontWeight: 600,
          color: "#FFF8F0",
          textAlign: "center",
          lineHeight: 1.35,
          maxWidth: 900,
          textShadow:
            "0 3px 24px rgba(0, 0, 0, 0.9), 0 1px 4px rgba(0, 0, 0, 0.8)",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "0 0.3em",
        }}
      >
        {staggerCfg.enabled
          ? words.map((word, i) => {
              const wordDelay = textStart + i * staggerCfg.frameOffsetPerWord;
              const wordOpacity = interpolate(
                frame,
                [wordDelay, wordDelay + textFadeIn],
                [0, 1],
                { extrapolateRight: "clamp", extrapolateLeft: "clamp" }
              );
              const wordY = spring({
                frame: frame - wordDelay,
                fps,
                from: staggerCfg.slideDistance,
                to: 0,
                config: VIDEO_CONFIG.SPRING_CONFIGS.textEntrance,
              });
              return (
                <span
                  key={i}
                  style={{
                    opacity: wordOpacity,
                    transform: `translateY(${wordY}px)`,
                    display: "inline-block",
                  }}
                >
                  {word}
                </span>
              );
            })
          : displayText}
      </div>

      {/* Cinematic letterbox bars — spring-animated reveal and retract */}
      {showLetterbox && (
        <>
          <div
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: letterboxHeight,
              background: "#000",
              zIndex: 20,
            }}
          />
          <div
            style={{
              position: "absolute",
              bottom: 0,
              left: 0,
              right: 0,
              height: letterboxHeight,
              background: "#000",
              zIndex: 20,
            }}
          />
        </>
      )}
    </AbsoluteFill>
  );
};
