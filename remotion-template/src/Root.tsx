import React, { useEffect } from "react";
import { Composition, continueRender, delayRender } from "remotion";
import { GitaVerseAI } from "./GitaVerseAI";
import { GitaVerseExplained } from "./GitaVerseExplained";
import { GitaVerseCover } from "./GitaVerseCover";
import { GitaVerseDaily, computeSlideDuration, getTransitionForSlide } from "./GitaVerseDaily";
import { InstagramStory } from "./components/InstagramStory";
import { InstagramStoryTeaser } from "./components/InstagramStoryTeaser";
import { CarouselSlide } from "./components/CarouselSlide";
import { GitaVerseProps } from "./types";
import { VIDEO_CONFIG } from "./config";

const CAROUSEL_DIMENSIONS = { width: 1080, height: 1350 };

const { FPS, DIMENSIONS, COVER_DIMENSIONS } = VIDEO_CONFIG;

/**
 * Calculate total duration for AI reel based on props.
 * Intro (6s) + Hook (5s) + Sanskrit (6s) + Stanzas + Arc + Outro (3s)
 */
function calculateAIDuration(props: GitaVerseProps): number {
  const baseDuration = (6 + 5 + 6 + 3) * FPS; // 20s fixed

  const stanzaDuration = props.stanzas.reduce((total, stanza) => {
    const words = (stanza.simplifiedEnglish ?? "").split(/\s+/).length;
    const beatA = 4 * FPS;
    const beatB = Math.ceil((words / 3.5) * FPS) + FPS;
    return total + beatA + beatB;
  }, 0);

  const arcDuration = props.structuralArc ? 8 * FPS : 0;

  return baseDuration + stanzaDuration + arcDuration;
}

/**
 * Calculate total duration for Daily reel.
 * Reads reelFlow from props — slide sequence and durations are data-driven.
 */
function calculateDailyDuration(props: GitaVerseProps): number {
  // Must match the cursor logic in GitaVerseDaily: each slide overlaps the next
  // by its crossfade amount. Sum raw durations minus the overlaps.
  const totalRaw = props.reelFlow.reduce(
    (sum, s) => sum + computeSlideDuration(s, props, FPS),
    0,
  );
  const isShortReel = totalRaw < FPS * 20;
  let overlapTotal = 0;
  for (let i = 0; i < props.reelFlow.length - 1; i++) {
    overlapTotal += getTransitionForSlide(props.reelFlow[i].type, isShortReel).frames;
  }
  return totalRaw - overlapTotal;
}

/**
 * Calculate total duration for Explained reel.
 */
function calculateExplainedDuration(props: GitaVerseProps): number {
  const baseDuration = (5 + 4 + 6 + 6 + 3) * FPS; // Hook + Context + Essence + Sanskrit + Outro

  const stanzaDuration = props.stanzas.reduce((total, stanza) => {
    const words = (stanza.simplifiedEnglish ?? "").split(/\s+/).length;
    return total + Math.ceil((words / 3) * FPS) + 4 * FPS;
  }, 0);

  const commentaryDuration = props.commentaryHighlight ? 5 * FPS : 0;
  const arcDuration = props.structuralArc ? 8 * FPS : 0;

  return baseDuration + stanzaDuration + commentaryDuration + arcDuration;
}

// Default props for Remotion Studio preview
const defaultProps: GitaVerseProps = {
  _id: "BG2.47",
  chapter: 2,
  verse: 47,
  chapterName: "सांख्ययोग",
  chapterNameEnglish: "Sankhya Yoga",
  chapterMeaning: "Transcendental Knowledge",
  chapterSummary: "",
  yogaPath: "Karma Yoga",
  speaker: "Sri Krishna",
  speakerSanskrit: "श्रीभगवान्",
  date: new Date().toISOString().split("T")[0],
  sanskritLines: [
    "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन ।",
    "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ॥",
  ],
  transliteration:
    "karmanye vadhikaraste ma phaleshu kadachana | ma karmaphalaheturbhurma te sangostvakarmani ||",
  hindiMeaning:
    "कर्म करने मात्र में तुम्हारा अधिकार है, फल में कभी नहीं। तुम कर्मफल के हेतु वाले मत होना और अकर्म में भी तुम्हारी आसक्ति न हो।",
  hookQuestion:
    "Ever noticed the anxiety is always about the result, never the work itself?",
  overallSummary:
    "You obsess over outcomes you can't control — and ignore the one thing you can: how you show up.",
  takeaway:
    "Today, do the work because it matters — not because of what you'll get.",
  dailyLifeExample:
    "You spent weeks on that presentation. Now you're refreshing your inbox every 5 minutes waiting for praise. Krishna says: that's the trap.",
  applyToday:
    "Do one thing today purely for its own sake.",
  stanzas: [
    {
      id: "s1",
      label: "The Teaching",
      sanskritLines: [
        "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन ।",
        "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ॥",
      ],
      simplifiedEnglish:
        "You have the right to work, but never to the fruit of work. Don't let the desire for results be your motivation. And don't let this become an excuse to do nothing.",
    },
  ],
  structuralArc: null,
  imageSet: [
    "library/krishna/charioteer-1.png",
    "library/krishna/flute-sunset.png",
    "library/scenes/kurukshetra-battlefield.png",
  ],
  englishImages: undefined,
  theme: "saffron",
  translations: {},
  commentaries: {},
  commentaryHighlight: {
    author: "Swami Chinmayananda",
    text: "The verse is not asking you to be indifferent to results — it is asking you to not be enslaved by them.",
  },
  reelFlow: [
    { type: "hook", durationSeconds: 3 },
    { type: "english" },
    { type: "sanskrit", durationSeconds: 3 },
    { type: "dailyLife", durationSeconds: 5 },
    { type: "applyToday", durationSeconds: 4 },
    { type: "outro", durationSeconds: 3 },
  ],
};

export const Root: React.FC = () => {
  // Ensure fonts are loaded before rendering
  useEffect(() => {
    const handle = delayRender();

    document.fonts.ready
      .then(() => {
        continueRender(handle);
      })
      .catch((err) => {
        console.error("Font loading error:", err);
        continueRender(handle);
      });
  }, []);

  return (
    <>
      <Composition
        id="GitaVerseAI"
        component={GitaVerseAI}
        durationInFrames={calculateAIDuration(defaultProps)}
        fps={FPS}
        width={DIMENSIONS.width}
        height={DIMENSIONS.height}
        defaultProps={defaultProps}
        calculateMetadata={async ({ props }) => ({
          durationInFrames: calculateAIDuration(props),
        })}
      />
      <Composition
        id="GitaVerseExplained"
        component={GitaVerseExplained}
        durationInFrames={calculateExplainedDuration(defaultProps)}
        fps={FPS}
        width={DIMENSIONS.width}
        height={DIMENSIONS.height}
        defaultProps={defaultProps}
        calculateMetadata={async ({ props }) => ({
          durationInFrames: calculateExplainedDuration(props),
        })}
      />
      <Composition
        id="GitaVerseDaily"
        component={GitaVerseDaily}
        durationInFrames={calculateDailyDuration(defaultProps)}
        fps={FPS}
        width={DIMENSIONS.width}
        height={DIMENSIONS.height}
        defaultProps={defaultProps}
        calculateMetadata={async ({ props }) => ({
          durationInFrames: calculateDailyDuration(props),
        })}
      />
      <Composition
        id="GitaVerseCover"
        component={GitaVerseCover}
        durationInFrames={1}
        fps={FPS}
        width={COVER_DIMENSIONS.width}
        height={COVER_DIMENSIONS.height}
        defaultProps={defaultProps}
      />
      <Composition
        id="InstagramStory"
        component={InstagramStory}
        durationInFrames={1}
        fps={FPS}
        width={DIMENSIONS.width}
        height={DIMENSIONS.height}
        defaultProps={defaultProps}
      />
      <Composition
        id="InstagramStoryTeaser"
        component={InstagramStoryTeaser}
        durationInFrames={1}
        fps={FPS}
        width={DIMENSIONS.width}
        height={DIMENSIONS.height}
        defaultProps={defaultProps}
      />
      <Composition
        id="CarouselSlide"
        component={CarouselSlide}
        durationInFrames={5}
        fps={FPS}
        width={CAROUSEL_DIMENSIONS.width}
        height={CAROUSEL_DIMENSIONS.height}
        defaultProps={defaultProps}
      />
    </>
  );
};
