import React from "react";
import {
  AbsoluteFill,
  Sequence,
  useVideoConfig,
} from "remotion";
import { GitaVerseProps } from "./types";
import { getTheme } from "./themes";
import { KenBurnsImage } from "./components/KenBurnsImage";
import { SanskritText } from "./components/SanskritText";
import { KaraokeCaption } from "./components/KaraokeCaption";
import { HookSlide } from "./components/HookSlide";
import { IntroSlide } from "./components/IntroSlide";
import { OutroSlide } from "./components/OutroSlide";
import { ArcSlide } from "./components/ArcSlide";

/**
 * Main AI Reel composition.
 * Flow: Intro 1 (3s) → Intro 2 (3s) → Hook (5s) → Full Sanskrit (6s)
 *       → [per stanza: Beat A (4s) + Beat B (8-12s)] → [Arc if present (8s)] → Outro (3s)
 */
export const GitaVerseAI: React.FC<GitaVerseProps> = (props) => {
  const { fps } = useVideoConfig();
  const theme = getTheme(props.theme);

  // --- Frame calculations ---
  const INTRO1_DURATION = 3 * fps;  // 90 frames
  const INTRO2_DURATION = 3 * fps;
  const HOOK_DURATION = 5 * fps;    // 150 frames
  const SANSKRIT_DURATION = 6 * fps;
  const BEAT_A_DURATION = 4 * fps;  // Sanskrit without caption
  const OUTRO_DURATION = 3 * fps;
  const ARC_DURATION = props.structuralArc ? 8 * fps : 0;

  // Beat B duration scales with word count
  const stanzaDurations = props.stanzas.map((stanza) => {
    const words = (stanza.simplifiedEnglish ?? "").split(/\s+/).length;
    const beatBFrames = Math.ceil((words / 3.5) * fps) + fps; // +1s buffer for sentence gaps
    return { beatA: BEAT_A_DURATION, beatB: beatBFrames };
  });

  // Build timeline
  let cursor = 0;

  const intro1Start = cursor;
  cursor += INTRO1_DURATION;

  const intro2Start = cursor;
  cursor += INTRO2_DURATION;

  const hookStart = cursor;
  cursor += HOOK_DURATION;

  const sanskritStart = cursor;
  cursor += SANSKRIT_DURATION;

  const stanzaStarts = stanzaDurations.map((d) => {
    const start = cursor;
    cursor += d.beatA + d.beatB;
    return start;
  });

  const arcStart = cursor;
  cursor += ARC_DURATION;

  const outroStart = cursor;
  cursor += OUTRO_DURATION;

  // Image assignments
  const images = props.imageSet;
  const intro1Image = images[0] || "";
  const intro2Image = images[1] || images[0] || "";
  const hookImage = images[2] || images[1] || "";

  // Ken Burns direction cycle
  const directions = ["zoom-in", "pan-left", "zoom-out", "pan-right"] as const;

  return (
    <AbsoluteFill style={{ background: theme.background }}>
      {/* Intro Slide 1 */}
      <Sequence from={intro1Start} durationInFrames={INTRO1_DURATION}>
        <KenBurnsImage
          src={intro1Image}
          durationInFrames={INTRO1_DURATION}
          direction="zoom-in"
          overlay={theme.overlay}
        />
        <IntroSlide
          speaker={props.speaker}
          chapter={props.chapter}
          verse={props.verse}
          chapterNameEnglish={props.chapterNameEnglish}
          yogaPath={props.yogaPath}
          theme={theme}
          slideIndex={0}
        />
      </Sequence>

      {/* Intro Slide 2 */}
      <Sequence from={intro2Start} durationInFrames={INTRO2_DURATION}>
        <KenBurnsImage
          src={intro2Image}
          durationInFrames={INTRO2_DURATION}
          direction="pan-right"
          overlay={theme.overlay}
        />
        <IntroSlide
          speaker={props.speaker}
          chapter={props.chapter}
          verse={props.verse}
          chapterNameEnglish={props.chapterNameEnglish}
          yogaPath={props.yogaPath}
          theme={theme}
          slideIndex={1}
        />
      </Sequence>

      {/* Hook */}
      <Sequence from={hookStart} durationInFrames={HOOK_DURATION}>
        <KenBurnsImage
          src={hookImage}
          durationInFrames={HOOK_DURATION}
          direction="zoom-out"
          overlay={theme.overlay}
        />
        <HookSlide overallSummary={props.overallSummary} theme={theme} />
      </Sequence>

      {/* Full Sanskrit Display */}
      <Sequence from={sanskritStart} durationInFrames={SANSKRIT_DURATION}>
        <AbsoluteFill
          style={{
            background: theme.background,
            justifyContent: "center",
            alignItems: "center",
            padding: "80px 40px 420px 40px",
          }}
        >
          <SanskritText
            lines={props.sanskritLines}
            fontSize={64}
            color={theme.sanskritColor}
            transliteration={props.transliteration}
            showTransliteration={true}
          />
        </AbsoluteFill>
      </Sequence>

      {/* Stanzas */}
      {props.stanzas.map((stanza, i) => {
        const stanzaStart = stanzaStarts[i];
        const { beatA, beatB } = stanzaDurations[i];
        const totalDuration = beatA + beatB;
        const stanzaImage = images[2 + i] || images[images.length - 1] || "";
        const direction = directions[i % directions.length];

        return (
          <Sequence
            key={stanza.id}
            from={stanzaStart}
            durationInFrames={totalDuration}
          >
            <KenBurnsImage
              src={stanzaImage}
              durationInFrames={totalDuration}
              direction={direction}
              overlay={theme.overlay}
            />

            {/* Beat A: Sanskrit only */}
            <AbsoluteFill
              style={{
                justifyContent: "center",
                alignItems: "center",
                padding: "80px 40px 420px 40px",
              }}
            >
              <SanskritText
                lines={stanza.sanskritLines}
                fontSize={60}
                color={theme.sanskritColor}
              />
            </AbsoluteFill>

            {/* Beat B: Karaoke caption */}
            <KaraokeCaption
              text={stanza.simplifiedEnglish ?? ""}
              startFrame={beatA}
              fontSize={52}
              highlightColor={theme.text}
            />
          </Sequence>
        );
      })}

      {/* Structural Arc (if present) */}
      {props.structuralArc && (
        <Sequence from={arcStart} durationInFrames={ARC_DURATION}>
          <AbsoluteFill style={{ background: theme.background }} />
          <ArcSlide arc={props.structuralArc} theme={theme} />
        </Sequence>
      )}

      {/* Outro */}
      <Sequence from={outroStart} durationInFrames={OUTRO_DURATION}>
        <OutroSlide theme={theme} />
      </Sequence>
    </AbsoluteFill>
  );
};
