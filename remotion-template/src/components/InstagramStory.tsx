import React from "react";
import { AbsoluteFill, staticFile, Img } from "remotion";
import { GitaVerseProps, ThemeColors } from "../types";
import { VIDEO_CONFIG } from "../config";
import { getTheme } from "../themes";

interface InstagramStoryProps extends GitaVerseProps {}

export const InstagramStory: React.FC<InstagramStoryProps> = (props) => {
  const theme = getTheme(props.theme);
  const dailyLifeExample = props.dailyLifeExample || "";
  const fontSize = dailyLifeExample.length > 120 ? 40 : 48;

  // Find daily-life image from imageSet
  const dailyLifeImage = props.imageSet.find((img) =>
    img.includes("daily-life")
  ) || props.imageSet[0]; // Fallback to first image

  return (
    <AbsoluteFill>
      {/* Background Image */}
      <Img
        src={staticFile(dailyLifeImage)}
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
        }}
      />

      {/* Dark overlay for text readability */}
      <AbsoluteFill style={{ background: theme.overlay }} />

      {/* Content */}
      <AbsoluteFill
        style={{
          justifyContent: "center",
          alignItems: "center",
          padding: "120px 60px 180px 60px", // Extra padding for story UI elements
        }}
      >
        {/* Label */}
        <div
          style={{
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 32,
            fontWeight: 700,
            letterSpacing: 4,
            color: theme.accent,
            marginBottom: 40,
            textTransform: "uppercase",
            opacity: 0.6,
          }}
        >
          IN YOUR DAILY LIFE
        </div>

        {/* Daily Life Example Text */}
        <div
          style={{
            fontFamily: VIDEO_CONFIG.FONTS.heading,
            fontSize,
            fontWeight: 500,
            color: theme.text,
            textAlign: "center",
            lineHeight: 1.5,
            maxWidth: 900,
            textShadow: "0 2px 12px rgba(0, 0, 0, 0.5)",
            marginBottom: 60,
          }}
        >
          {dailyLifeExample}
        </div>

        {/* Verse Reference */}
        <div
          style={{
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 28,
            fontWeight: 600,
            color: theme.accent,
            textAlign: "center",
            marginTop: 40,
            opacity: 0.8,
          }}
        >
          Bhagavad Gita {props.verseRef?.unitLabel || `${props.chapter}.${props.verse}`} · {props.chapterNameEnglish || props.chapterMeaning}
        </div>
        {props.literalTranslation?.text ? (
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: 22,
              fontStyle: "italic",
              color: theme.textSecondary,
              textAlign: "center",
              marginTop: 14,
              maxWidth: 880,
              opacity: 0.85,
            }}
          >
            “{props.literalTranslation.text}” — tr. {props.literalTranslation.author}
          </div>
        ) : null}

        {/* Call to action */}
        <div
          style={{
            position: "absolute",
            bottom: 200,
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 24,
            fontWeight: 500,
            color: theme.textSecondary,
            opacity: 0.7,
            textAlign: "center",
          }}
        >
          Swipe up to see the full teaching →
        </div>

        {/* Channel handle */}
        <div
          style={{
            position: "absolute",
            bottom: 120,
            fontFamily: VIDEO_CONFIG.FONTS.body,
            fontSize: 22,
            fontWeight: 500,
            color: theme.textSecondary,
            opacity: 0.5,
            textAlign: "center",
          }}
        >
          @GitaIRL
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
