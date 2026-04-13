import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { GitaVerseProps, ThemeColors } from "../types";
import { getTheme } from "../themes";
import { KenBurnsImage } from "./KenBurnsImage";
import { VIDEO_CONFIG } from "../config";
import { buildSlideOverlay } from "../utils";

/**
 * Carousel composition for Instagram carousel posts (1080x1350).
 *
 * Renders 5 slides as a Remotion image sequence:
 *   Frame 0: Hook
 *   Frame 1: English summary
 *   Frame 2: Daily life example
 *   Frame 3: Apply today
 *   Frame 4: CTA
 *
 * Usage:
 *   npx remotion still src/index.ts CarouselSlide \
 *     --props=../output/2026-04-12/gita_verse_v1.json \
 *     --image-sequence --frame=0 --width=1080 --height=1350 \
 *     --output=../output/2026-04-12/carousel-v1-slide-1.png
 */

const CAROUSEL_PADDING = {
  top: 120,
  horizontal: 72,
  bottom: 100,
};

const SlideLabel: React.FC<{ text: string; theme: ThemeColors }> = ({
  text,
  theme,
}) => (
  <div
    style={{
      fontFamily: VIDEO_CONFIG.FONTS.body,
      fontSize: 24,
      fontWeight: 600,
      letterSpacing: 3,
      color: theme.accent,
      textTransform: "uppercase" as const,
      textShadow: "0 2px 10px rgba(0, 0, 0, 0.6)",
      marginBottom: 24,
    }}
  >
    {text}
  </div>
);

const AccentLine: React.FC<{ theme: ThemeColors }> = ({ theme }) => (
  <div
    style={{
      width: 50,
      height: 2,
      background: theme.accent,
      marginBottom: 28,
      borderRadius: 1,
    }}
  />
);

const VerseRef: React.FC<{
  chapter: number;
  verse: number;
  theme: ThemeColors;
}> = ({ chapter, verse, theme }) => (
  <div
    style={{
      position: "absolute",
      bottom: CAROUSEL_PADDING.bottom,
      left: 0,
      right: 0,
      textAlign: "center",
      fontFamily: VIDEO_CONFIG.FONTS.body,
      fontSize: 20,
      fontWeight: 500,
      letterSpacing: 2,
      color: theme.textSecondary,
      textShadow: "0 1px 6px rgba(0, 0, 0, 0.5)",
    }}
  >
    BHAGAVAD GITA {chapter}.{verse}
  </div>
);

function renderSlide(
  slideIndex: number,
  props: GitaVerseProps,
  theme: ThemeColors,
): React.ReactNode {
  const { chapter, verse } = props;

  switch (slideIndex) {
    case 0:
      // Hook slide
      return (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: `${CAROUSEL_PADDING.top}px ${CAROUSEL_PADDING.horizontal}px ${CAROUSEL_PADDING.bottom}px`,
          }}
        >
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: props.hookQuestion.length > 60 ? 48 : 56,
              fontWeight: 700,
              color: theme.text,
              textAlign: "center",
              lineHeight: 1.3,
              maxWidth: 920,
              textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
            }}
          >
            {props.hookQuestion}
          </div>
          <VerseRef chapter={chapter} verse={verse} theme={theme} />
        </AbsoluteFill>
      );

    case 1:
      // English summary
      return (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: `${CAROUSEL_PADDING.top}px ${CAROUSEL_PADDING.horizontal}px ${CAROUSEL_PADDING.bottom}px`,
          }}
        >
          <SlideLabel text="THE VERSE" theme={theme} />
          <AccentLine theme={theme} />
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: props.overallSummary.length > 150 ? 36 : 42,
              fontWeight: 500,
              color: theme.text,
              textAlign: "center",
              lineHeight: 1.45,
              maxWidth: 920,
              textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
            }}
          >
            {props.overallSummary}
          </div>
          <VerseRef chapter={chapter} verse={verse} theme={theme} />
        </AbsoluteFill>
      );

    case 2:
      // Daily life example
      return (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "flex-start",
            padding: `${CAROUSEL_PADDING.top}px ${CAROUSEL_PADDING.horizontal + 16}px ${CAROUSEL_PADDING.bottom}px`,
          }}
        >
          <SlideLabel text="IN YOUR DAILY LIFE" theme={theme} />
          <div style={{ display: "flex", alignItems: "stretch", maxWidth: 920 }}>
            <div
              style={{
                width: 3,
                background: theme.accent,
                borderRadius: 2,
                marginRight: 24,
                flexShrink: 0,
              }}
            />
            <div
              style={{
                fontFamily: VIDEO_CONFIG.FONTS.heading,
                fontSize: props.dailyLifeExample.length > 180 ? 34 : 40,
                fontWeight: 500,
                color: theme.text,
                textAlign: "left",
                lineHeight: 1.45,
                textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
              }}
            >
              {props.dailyLifeExample}
            </div>
          </div>
          <VerseRef chapter={chapter} verse={verse} theme={theme} />
        </AbsoluteFill>
      );

    case 3:
      // Apply today
      return (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: `${CAROUSEL_PADDING.top}px ${CAROUSEL_PADDING.horizontal}px ${CAROUSEL_PADDING.bottom}px`,
          }}
        >
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.body,
              fontSize: 20,
              fontWeight: 700,
              letterSpacing: 3,
              color: theme.text,
              background: theme.accent,
              padding: "10px 28px",
              borderRadius: 6,
              marginBottom: 32,
            }}
          >
            TRY THIS TODAY
          </div>
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: 52,
              fontWeight: 700,
              color: theme.text,
              textAlign: "center",
              lineHeight: 1.3,
              maxWidth: 920,
              textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
            }}
          >
            {props.applyToday}
          </div>
          <VerseRef chapter={chapter} verse={verse} theme={theme} />
        </AbsoluteFill>
      );

    case 4:
      // CTA slide
      return (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            padding: `${CAROUSEL_PADDING.top}px ${CAROUSEL_PADDING.horizontal}px ${CAROUSEL_PADDING.bottom}px`,
          }}
        >
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: 28,
              fontWeight: 500,
              color: theme.textSecondary,
              textAlign: "center",
              marginBottom: 20,
              textShadow: "0 2px 10px rgba(0, 0, 0, 0.5)",
            }}
          >
            Bhagavad Gita {chapter}.{verse}
          </div>
          <div
            style={{
              fontFamily: VIDEO_CONFIG.FONTS.heading,
              fontSize: 46,
              fontWeight: 700,
              color: theme.text,
              textAlign: "center",
              lineHeight: 1.35,
              maxWidth: 860,
              textShadow: "0 3px 20px rgba(0, 0, 0, 0.7)",
            }}
          >
            {props.takeaway}
          </div>
          <div
            style={{
              marginTop: 40,
              fontFamily: VIDEO_CONFIG.FONTS.body,
              fontSize: 22,
              fontWeight: 600,
              letterSpacing: 2,
              color: theme.accent,
              textShadow: "0 2px 10px rgba(0, 0, 0, 0.5)",
            }}
          >
            FOLLOW @GITAIRL FOR DAILY WISDOM
          </div>
        </AbsoluteFill>
      );

    default:
      return null;
  }
}

export const CarouselSlide: React.FC<GitaVerseProps> = (props) => {
  const frame = useCurrentFrame();
  const theme = getTheme(props.theme);
  const image = props.imageSet[frame] || props.imageSet[0] || "";
  const overlay = buildSlideOverlay("dailyLife", theme.background, 200);

  return (
    <AbsoluteFill style={{ background: theme.background }}>
      <KenBurnsImage
        src={image}
        durationInFrames={1}
        direction="zoom-in"
        zoomAmount={1}
        panAmount={0}
        overlay={overlay}
        alt={`Carousel slide ${frame + 1}`}
      />
      {renderSlide(frame, props, theme)}
    </AbsoluteFill>
  );
};
