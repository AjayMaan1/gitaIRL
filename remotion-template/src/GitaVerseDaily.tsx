import React, { useMemo } from "react";
import {
  AbsoluteFill,
  Sequence,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { GitaVerseProps, SlideConfig, ThemeColors } from "./types";
import { getTheme } from "./themes";
import { KenBurnsImage } from "./components/KenBurnsImage";
import { SanskritText } from "./components/SanskritText";
import { KaraokeCaption } from "./components/KaraokeCaption";
import { HookSlide } from "./components/HookSlide";
import { DailyLifeSlide } from "./components/DailyLifeSlide";
import { ApplyTodaySlide } from "./components/ApplyTodaySlide";
import { CommentarySlide } from "./components/CommentarySlide";
import { OutroSlide } from "./components/OutroSlide";
import { SetupSlide } from "./components/SetupSlide";
import { VerseStampSlide } from "./components/VerseStampSlide";
import { EnglishSlide } from "./components/EnglishSlide";
import { VIDEO_CONFIG, KenBurnsDirection } from "./config";
import { toDevanagariNumerals, buildSlideOverlay } from "./utils";
import { FilmGrainOverlayTiled as FilmGrainOverlay } from "./components/FilmGrainOverlayTiled"; // pre-rendered grain tile (see PERFORMANCE-PLAN R4)
import { VignetteOverlay } from "./components/VignetteOverlay";
import { AmbientLightOverlay } from "./components/AmbientLightOverlay";
import { FloatingMotes } from "./components/FloatingMotes";
import { CyclingKenBurnsBackground } from "./components/CyclingKenBurnsBackground";

function computeEnglishDuration(props: GitaVerseProps, fps: number): number {
  const allText = props.overallSummary || "";

  // Split into sentences exactly like KaraokeCaption does
  const sentences = allText
    .split(/(?<=[.!?])\s+/)
    .filter((s) => s.trim().length > 0);

  // Calculate duration for each sentence + gaps between them
  let totalFrames = 0;
  const wordsPerSecond = VIDEO_CONFIG.READING_SPEED.english;
  for (let i = 0; i < sentences.length; i++) {
    const words = sentences[i].split(/\s+/).filter(Boolean).length;
    const sentenceDuration = Math.ceil((words / wordsPerSecond) * fps);
    totalFrames += sentenceDuration;

    // Punctuation-aware pause (matches KaraokeCaption logic)
    if (i < sentences.length - 1) {
      const lastChar = sentences[i].trim().slice(-1);
      const gap = lastChar === "?" ? 0.8 : 0.5;
      totalFrames += Math.ceil(fps * gap);
    }
  }

  // Add buffer for fade-in and final display
  totalFrames += fps * 1; // 1 second buffer

  return totalFrames;
}

function computeDailyLifeDuration(props: GitaVerseProps, fps: number): number {
  const allText = props.dailyLifeExample || "";
  const sentences = allText
    .split(/(?<=[.!?])\s+/)
    .filter((s) => s.trim().length > 0);

  let totalFrames = 0;
  const wordsPerSecond = VIDEO_CONFIG.READING_SPEED.english;
  for (let i = 0; i < sentences.length; i++) {
    const words = sentences[i].split(/\s+/).filter(Boolean).length;
    const sentenceDuration = Math.ceil((words / wordsPerSecond) * fps);
    totalFrames += sentenceDuration;

    if (i < sentences.length - 1) {
      const lastChar = sentences[i].trim().slice(-1);
      const gap = lastChar === "?" ? 0.8 : 0.5;
      totalFrames += Math.ceil(fps * gap);
    }
  }

  totalFrames += fps * 1; // 1 second buffer
  return totalFrames;
}

function computePunchlineDuration(props: GitaVerseProps, fps: number): number {
  const allText = props.punchline || "";
  const sentences = allText
    .split(/(?<=[.!?])\s+/)
    .filter((s) => s.trim().length > 0);

  let totalFrames = 0;
  const wordsPerSecond = VIDEO_CONFIG.READING_SPEED.english;
  for (let i = 0; i < sentences.length; i++) {
    const words = sentences[i].split(/\s+/).filter(Boolean).length;
    totalFrames += Math.ceil((words / wordsPerSecond) * fps);
    if (i < sentences.length - 1) {
      const lastChar = sentences[i].trim().slice(-1);
      const gap = lastChar === "?" ? 0.8 : 0.5;
      totalFrames += Math.ceil(fps * gap);
    }
  }
  totalFrames += fps * 1;
  return totalFrames;
}

export function computeSlideDuration(
  slide: SlideConfig,
  props: GitaVerseProps,
  fps: number,
): number {
  if (slide.durationSeconds) return Math.round(slide.durationSeconds * fps);
  if (slide.type === "english") return computeEnglishDuration(props, fps);
  if (slide.type === "dailyLife") return computeDailyLifeDuration(props, fps);
  if (slide.type === "punchline") return computePunchlineDuration(props, fps);
  return (VIDEO_CONFIG.SLIDE_DURATIONS[slide.type] ?? 4) * fps;
}

// Transition system: variable type + duration per slide exit
/** Get transition config for how a slide exits (and the next slide enters). */
export function getTransitionForSlide(slideType: string, isShortReel: boolean): { type: string; frames: number } {
  const config = VIDEO_CONFIG.TRANSITION_PER_SLIDE[slideType];
  if (config) {
    // Scale down frames for short reels (60% of standard)
    const frames = isShortReel ? Math.round(config.frames * 0.6) : config.frames;
    return { type: config.type, frames };
  }
  const defaultFrames = isShortReel ? VIDEO_CONFIG.CROSSFADE_FRAMES_SHORT : VIDEO_CONFIG.CROSSFADE_FRAMES;
  return { type: "dissolve", frames: defaultFrames };
}

/**
 * Data-driven Daily Reel.
 *
 * The slide sequence is NOT hardcoded — it reads `props.reelFlow` to decide
 * which slides to show, in what order, with what durations.
 * The `/daily-verse` skill picks the optimal flow per verse.
 */
export const GitaVerseDaily: React.FC<GitaVerseProps> = (props) => {
  const { fps } = useVideoConfig();
  const theme = getTheme(props.theme);
  const flow = props.reelFlow;

  // Build timeline with variable transition overlap between slides
  const timeline = useMemo(() => {
    const totalEstimate = flow.reduce(
      (sum, s) => sum + computeSlideDuration(s, props, fps),
      0,
    );
    const isShortReel = totalEstimate < fps * 20;

    let cursor = 0;
    return flow.map((slide, i) => {
      const duration = computeSlideDuration(slide, props, fps);
      const start = cursor;
      // Each slide type has its own exit transition type + duration
      const transition = i < flow.length - 1
        ? getTransitionForSlide(slide.type, isShortReel)
        : { type: "dissolve", frames: 0 };
      cursor += duration - transition.frames;
      return { ...slide, duration, start, index: i, transition };
    });
  }, [flow, props, fps]);

  // Assign images from imageSet in order (memoized)
  const slideImages = useMemo(() => {
    const images = props.imageSet;
    let imgIdx = 0;
    return timeline.map(() => {
      const img = images[imgIdx] || images[images.length - 1] || "";
      imgIdx++;
      return img;
    });
  }, [timeline, props.imageSet]);

  // Find where the hook slide ends for the warm bloom
  const hookEndFrame = useMemo(() => {
    const hookSlide = timeline.find((s) => s.type === "hook");
    return hookSlide ? hookSlide.start + hookSlide.duration : -1;
  }, [timeline]);

  return (
    <AbsoluteFill style={{ background: theme.background }}>
      {timeline.map((slide, i) => {
        const enterTransition = i > 0
          ? timeline[i - 1].transition
          : { type: "dissolve", frames: 0 };
        return (
          <Sequence
            key={i}
            from={slide.start}
            durationInFrames={slide.duration}
          >
            <TransitionWrapper
              duration={slide.duration}
              isFirst={i === 0}
              isLast={i === timeline.length - 1}
              enterTransition={enterTransition}
              exitTransition={slide.transition}
            >
              <SlideRenderer
                type={slide.type}
                props={props}
                theme={theme}
                image={slideImages[i]}
                duration={slide.duration}
                fps={fps}
                kbDirection={
                  VIDEO_CONFIG.KEN_BURNS.directions[
                    i % VIDEO_CONFIG.KEN_BURNS.directions.length
                  ]
                }
              />
            </TransitionWrapper>
          </Sequence>
        );
      })}
      {/* Warm bloom between hook and next slide — cinematic overexposure flash */}
      {hookEndFrame > 0 && (
        <Sequence from={hookEndFrame - 1} durationInFrames={4}>
          <WarmBloom />
        </Sequence>
      )}
      {/* Global cinematic overlays — applied on top of all slides */}
      <FloatingMotes accentColor={theme.accent} />
      <AmbientLightOverlay primaryColor={theme.primary} />
      <VignetteOverlay />
      <FilmGrainOverlay />
    </AbsoluteFill>
  );
};

/** Brief darken pulse at the start of the Sanskrit slide — creates a moment of reverence.
 *  Uses a skewed sine envelope for smooth organic rise and fall (not linear segments). */
const SanskritPulse: React.FC<{ durationInFrames: number; fps: number }> = ({
  fps,
}) => {
  const frame = useCurrentFrame();
  const pulseEnd = Math.round(fps * 0.8);
  if (frame >= pulseEnd) return null;

  // Skewed sine envelope: peaks at ~37% of duration, smooth rise and fall
  const t = frame / pulseEnd;
  const skew = 0.37;
  const phase = t < skew
    ? (t / skew) * 0.5
    : 0.5 + ((t - skew) / (1 - skew)) * 0.5;
  const opacity = Math.sin(phase * Math.PI) * 0.15;

  return (
    <AbsoluteFill
      style={{
        background: "#000000",
        opacity: Math.max(0, opacity),
        zIndex: 5,
        pointerEvents: "none",
      }}
    />
  );
};

/** Warm radial bloom between hook and next slide — cinematic overexposure.
 *  Off-center gradient with warm tint for natural lens bloom (not flat white). */
const WarmBloom: React.FC = () => {
  const frame = useCurrentFrame();
  const intensity = interpolate(frame, [0, 1, 3], [0, 0.4, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  if (intensity <= 0) return null;
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse 80% 60% at 55% 45%, rgba(255, 248, 230, ${intensity}) 0%, rgba(255, 220, 150, ${intensity * 0.5}) 50%, transparent 80%)`,
        zIndex: 60,
        pointerEvents: "none",
      }}
    />
  );
};

/** Warm light leak overlay for lightleak transitions. */
const LightLeakFlash: React.FC<{ intensity: number }> = ({ intensity }) => {
  if (intensity <= 0) return null;
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse 90% 70% at 60% 35%, rgba(255, 245, 220, ${intensity * 0.4}) 0%, rgba(255, 200, 120, ${intensity * 0.15}) 40%, transparent 70%)`,
        zIndex: 10,
        pointerEvents: "none",
      }}
    />
  );
};

/** Film-grade transition wrapper: equal-power sinusoidal crossfade + per-type effects.
 *  Dissolve: standard S-curve fade (no luminance dip).
 *  Lightleak: dissolve + warm radial bloom during transition.
 *  Scalezoom: dissolve + subtle scale transform for dramatic emphasis. */
const TransitionWrapper: React.FC<{
  duration: number;
  isFirst: boolean;
  isLast: boolean;
  enterTransition: { type: string; frames: number };
  exitTransition: { type: string; frames: number };
  children: React.ReactNode;
}> = ({ duration, isFirst, isLast, enterTransition, exitTransition, children }) => {
  const frame = useCurrentFrame();

  // === Entrance (equal-power sinusoidal fade + type-specific effects) ===
  let enterOpacity = 1;
  let enterTransform = "";
  let enterOverlay: React.ReactNode = null;

  if (!isFirst && enterTransition.frames > 0) {
    const t = interpolate(frame, [0, enterTransition.frames], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
    // sin(t * PI/2): fast appearance, slow settle — equal-power crossfade
    enterOpacity = Math.sin((t * Math.PI) / 2);

    if (enterTransition.type === "lightleak") {
      enterOverlay = <LightLeakFlash intensity={1 - t} />;
    } else if (enterTransition.type === "scalezoom") {
      enterTransform = `scale(${1.04 - t * 0.04})`;
    }
  }

  // === Exit (equal-power sinusoidal fade + type-specific effects) ===
  let exitOpacity = 1;
  let exitTransform = "";
  let exitOverlay: React.ReactNode = null;

  if (!isLast && exitTransition.frames > 0) {
    const exitStart = duration - exitTransition.frames;
    const t = interpolate(frame, [exitStart, duration], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    });
    // cos(t * PI/2): lingers at full, then drops — equal-power crossfade
    exitOpacity = Math.cos((t * Math.PI) / 2);

    if (exitTransition.type === "lightleak") {
      exitOverlay = <LightLeakFlash intensity={t} />;
    } else if (exitTransition.type === "scalezoom") {
      exitTransform = `scale(${1 + t * 0.04})`;
    }
  }

  const opacity = enterOpacity * exitOpacity;
  const transform = [enterTransform, exitTransform].filter(Boolean).join(" ") || undefined;

  return (
    <AbsoluteFill style={{ opacity, transform }}>
      {children}
      {enterOverlay}
      {exitOverlay}
    </AbsoluteFill>
  );
};

/** Get content-aware Ken Burns motion for a slide type. */
function getSlideMotion(type: string): {
  direction: KenBurnsDirection;
  zoom: number;
  pan: number;
} {
  const motion = VIDEO_CONFIG.KEN_BURNS.slideMotion[type];
  if (motion) {
    return {
      direction: motion.direction as KenBurnsDirection,
      zoom: motion.zoom,
      pan: motion.pan,
    };
  }
  return {
    direction: "zoom-in",
    zoom: VIDEO_CONFIG.KEN_BURNS.zoomAmount,
    pan: VIDEO_CONFIG.KEN_BURNS.panAmount,
  };
}

/** Opposite-direction drift on text layers — creates z-depth against Ken Burns background.
 *  Eased motion + slight scale differential for parallax depth illusion. */
const TextParallaxLayer: React.FC<{
  direction: KenBurnsDirection;
  durationInFrames: number;
  children: React.ReactNode;
}> = ({ direction, durationInFrames, children }) => {
  const frame = useCurrentFrame();
  const linear = frame / Math.max(durationInFrames, 1);
  // Quadratic ease-in-out for organic deceleration
  const progress = linear < 0.5
    ? 2 * linear * linear
    : 1 - Math.pow(-2 * linear + 2, 2) / 2;

  const { driftPx, scaleOffset } = VIDEO_CONFIG.TEXT_PARALLAX;
  let tx = 0;
  let ty = 0;
  switch (direction) {
    case "zoom-in": ty = -driftPx * progress; break;
    case "zoom-out": ty = driftPx * progress; break;
    case "pan-left": tx = driftPx * progress; break;
    case "pan-right": tx = -driftPx * progress; break;
  }
  // Text starts slightly larger than bg, settles to 1.0 — reinforces depth
  const scale = 1 + scaleOffset * (1 - progress);
  return (
    <AbsoluteFill style={{ transform: `translate(${tx}px, ${ty}px) scale(${scale})` }}>
      {children}
    </AbsoluteFill>
  );
};

/** Renders the correct component for a given slide type. */
const SlideRenderer: React.FC<{
  type: string;
  props: GitaVerseProps;
  theme: ThemeColors;
  image: string;
  duration: number;
  fps: number;
  kbDirection: KenBurnsDirection;
}> = ({ type, props, theme, image, duration, fps }) => {
  const motion = getSlideMotion(type);
  // Pass text length so overlay adapts for readability on text-heavy slides
  const slideText: Record<string, string | undefined> = {
    english: props.overallSummary,
    dailyLife: props.dailyLifeExample,
    punchline: props.punchline,
    setup: props.setup,
    commentary: props.commentaryHighlight?.text,
  };
  const overlay = buildSlideOverlay(type, theme.background, slideText[type]?.length);
  const englishImages = props.englishImages;
  const useCycling =
    type === "english" && englishImages && englishImages.length > 1;
  const bg = useCycling ? (
    <CyclingKenBurnsBackground
      images={englishImages}
      durationInFrames={duration}
      overlay={overlay}
      crossfadeDuration={15}
      alt={`Bhagavad Gita ${props.chapter}.${props.verse} - english slide`}
    />
  ) : (
    <KenBurnsImage
      src={image}
      durationInFrames={duration}
      direction={motion.direction}
      zoomAmount={motion.zoom}
      panAmount={motion.pan}
      overlay={overlay}
      alt={`Bhagavad Gita ${props.chapter}.${props.verse} - ${type} slide`}
      hueShift={
        VIDEO_CONFIG.COLOR_TEMPERATURE.enabled
          ? (VIDEO_CONFIG.COLOR_TEMPERATURE[type] as number) ?? 0
          : 0
      }
    />
  );

  const renderContent = (): React.ReactNode => {
    switch (type) {
      case "hook":
        return (
          <HookSlide
            overallSummary={props.overallSummary}
            hookText={props.hookQuestion || props.overallSummary}
            label={null}
            verseBadge={undefined}
            theme={theme}
            durationInFrames={duration}
          />
        );

      case "sanskrit":
        return (
          <AbsoluteFill
            style={{
              justifyContent: "center",
              alignItems: "center",
              padding: `${VIDEO_CONFIG.SPACING.slideTop}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px ${VIDEO_CONFIG.SPACING.slideBottom}px ${VIDEO_CONFIG.SPACING.slideHorizontal}px`,
            }}
          >
            {/* Brief darken pulse at the start: creates a reverent pause before Sanskrit appears */}
            <SanskritPulse durationInFrames={duration} fps={fps} />
            <SanskritText
              lines={props.sanskritLines}
              fontSize={VIDEO_CONFIG.FONT_SIZES.sanskrit}
              color={theme.sanskritColor}
              transliteration={props.transliteration}
              showTransliteration={true}
              title="श्रीमद्भगवद्गीता"
              subtitle={`अध्याय ${toDevanagariNumerals(props.chapter)} · श्लोक ${toDevanagariNumerals(props.verse)}`}
              accentColor={theme.accent}
              subtitleColor={theme.textSecondary}
            />
          </AbsoluteFill>
        );

      case "english":
        return (
          <EnglishSlide
            chapter={props.chapter}
            verse={props.verse}
            chapterMeaning={props.chapterMeaning}
            chapterNameEnglish={props.chapterNameEnglish}
            yogaPath={props.yogaPath}
            sanskritLines={props.sanskritLines}
            literalTranslation={props.literalTranslation}
            unitLabel={props.verseRef?.unitLabel}
            speaker={props.speaker}
            speakerRole={props.speakerRole}
            overallSummary={props.overallSummary}
            theme={theme}
            fps={fps}
          />
        );

      case "dailyLife":
        return (
          <DailyLifeSlide
            dailyLifeExample={props.dailyLifeExample}
            theme={theme}
            fps={fps}
            durationInFrames={duration}
          />
        );

      case "applyToday":
        return (
          <ApplyTodaySlide
            applyToday={props.applyToday}
            applyTodayContext={props.applyTodayContext}
            applyTodayEmphasis={props.applyTodayEmphasis}
            showLabel={props.showApplyTodayLabel !== false}
            theme={theme}
          />
        );

      case "commentary":
        return (
          <CommentarySlide
            commentaryHighlight={props.commentaryHighlight}
            theme={theme}
          />
        );

      case "outro":
        return <OutroSlide theme={theme} takeaway={props.takeaway} />;

      case "punchline":
        return (
          <KaraokeCaption
            text={props.punchline || props.overallSummary || ""}
            startFrame={0}
            fontSize={VIDEO_CONFIG.FONT_SIZES.punchline}
            highlightColor={theme.text}
            wordsPerSecond={VIDEO_CONFIG.READING_SPEED.english}
            fps={fps}
          />
        );

      case "setup":
        return <SetupSlide setup={props.setup || ""} theme={theme} />;

      case "verseStamp":
        return (
          <VerseStampSlide
            chapter={props.chapter}
            verse={props.verse}
            unitLabel={props.verseRef?.unitLabel}
            sanskritLine={props.sanskritLines?.[0]}
            literalTranslation={props.literalTranslation}
            applyToday={props.applyToday}
            theme={theme}
          />
        );

      default:
        return null;
    }
  };

  const content = renderContent();
  if (!content) return null;

  return (
    <>
      {bg}
      <TextParallaxLayer direction={motion.direction} durationInFrames={duration}>
        {content}
      </TextParallaxLayer>
    </>
  );
};
