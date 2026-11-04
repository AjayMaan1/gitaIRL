import React from "react";
import { AbsoluteFill, staticFile, Img } from "remotion";
import { GitaVerseProps } from "../types";
import { VIDEO_CONFIG } from "../config";
import { getTheme } from "../themes";

/**
 * Teaser story for Instagram — shows the hook question to drive curiosity.
 * Post this FIRST when the reel goes live. Post the daily-life story 2-3h later.
 */
export const InstagramStoryTeaser: React.FC<GitaVerseProps> = (props) => {
  const theme = getTheme(props.theme);
  const hookQuestion = props.hookQuestion || "";
  const fontSize = hookQuestion.length > 120 ? 40 : 48;

  // Use hook image (first in imageSet) for visual consistency with reel opening
  const hookImage = props.imageSet[0];

  return (
    <AbsoluteFill>
      {/* Background Image */}
      <Img
        src={staticFile(hookImage)}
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
          padding: "120px 60px 180px 60px",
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
          TODAY&apos;S VERSE
        </div>

        {/* Hook Question */}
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
          {hookQuestion}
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
          Watch the reel to find out →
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
