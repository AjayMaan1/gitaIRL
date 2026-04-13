import React from "react";
import {
  AbsoluteFill,
  Sequence,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { GitaVerseProps } from "./types";
import { getTheme } from "./themes";
import { SanskritText } from "./components/SanskritText";
import { KaraokeCaption } from "./components/KaraokeCaption";
import { HookSlide } from "./components/HookSlide";
import { ArcSlide } from "./components/ArcSlide";
import { OutroSlide } from "./components/OutroSlide";

/**
 * Explained Reel composition — English-first educational format.
 * Flow: Hook → Context → Essence → Stanzas (English hero, Sanskrit ref)
 *       → Commentary Highlight → Arc (if present) → Full Sanskrit → Outro
 */

const ContextSlide: React.FC<{
  props: GitaVerseProps;
  theme: ReturnType<typeof getTheme>;
}> = ({ props, theme }) => {
  const frame = useCurrentFrame();

  const titleOp = interpolate(frame, [0, 15], [0, 1], {
    extrapolateRight: "clamp",
  });
  const detailOp = interpolate(frame, [15, 30], [0, 1], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        background: theme.background,
        justifyContent: "center",
        alignItems: "center",
        padding: "80px 60px 420px 60px",
      }}
    >
      <div
        style={{
          opacity: titleOp,
          fontFamily: "'Inter', sans-serif",
          fontSize: 36,
          fontWeight: 700,
          letterSpacing: 4,
          color: theme.accent,
          textTransform: "uppercase",
          marginBottom: 32,
        }}
      >
        GITA VERSE EXPLAINED
      </div>
      <div
        style={{
          opacity: detailOp,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 12,
        }}
      >
        <div
          style={{
            fontFamily: "'Cormorant Garamond', serif",
            fontSize: 52,
            fontWeight: 700,
            color: theme.text,
          }}
        >
          {props.speaker}
        </div>
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 32,
            color: theme.textSecondary,
          }}
        >
          Chapter {props.chapter}, Verse {props.verse} · {props.chapterNameEnglish}
        </div>
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 28,
            color: theme.textSecondary,
            opacity: 0.7,
          }}
        >
          {props.yogaPath} · {props.date}
        </div>
      </div>
    </AbsoluteFill>
  );
};

const EssenceSlide: React.FC<{
  takeaway: string;
  theme: ReturnType<typeof getTheme>;
}> = ({ takeaway, theme }) => {
  const frame = useCurrentFrame();

  const labelOp = interpolate(frame, [0, 15], [0, 1], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        background: theme.background,
        justifyContent: "center",
        alignItems: "center",
        padding: "80px 60px 420px 60px",
      }}
    >
      <div
        style={{
          opacity: labelOp,
          fontFamily: "'Inter', sans-serif",
          fontSize: 36,
          fontWeight: 700,
          letterSpacing: 4,
          color: theme.accent,
          textTransform: "uppercase",
          marginBottom: 32,
        }}
      >
        THE ESSENCE
      </div>
      <KaraokeCaption
        text={takeaway}
        startFrame={15}
        fontSize={52}
        highlightColor={theme.text}
        wordsPerSecond={2.5}
      />
    </AbsoluteFill>
  );
};

const CommentarySlide: React.FC<{
  author: string;
  text: string;
  theme: ReturnType<typeof getTheme>;
}> = ({ author, text, theme }) => {
  const frame = useCurrentFrame();

  const op = interpolate(frame, [0, 20], [0, 1], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        background: theme.background,
        justifyContent: "center",
        alignItems: "center",
        padding: "80px 60px 420px 60px",
        opacity: op,
      }}
    >
      <div
        style={{
          fontFamily: "'Inter', sans-serif",
          fontSize: 24,
          fontWeight: 600,
          letterSpacing: 3,
          color: theme.accent,
          textTransform: "uppercase",
          marginBottom: 24,
        }}
      >
        WISDOM FROM
      </div>
      <div
        style={{
          fontFamily: "'Cormorant Garamond', serif",
          fontSize: 44,
          fontWeight: 700,
          color: theme.text,
          marginBottom: 32,
        }}
      >
        {author}
      </div>
      <div
        style={{
          fontFamily: "'Cormorant Garamond', serif",
          fontSize: 40,
          fontStyle: "italic",
          color: theme.textSecondary,
          textAlign: "center",
          lineHeight: 1.4,
          maxWidth: 840,
        }}
      >
        "{text}"
      </div>
    </AbsoluteFill>
  );
};

export const GitaVerseExplained: React.FC<GitaVerseProps> = (props) => {
  const { fps } = useVideoConfig();
  const theme = getTheme(props.theme);

  // --- Timing ---
  const HOOK = 5 * fps;
  const CONTEXT = 4 * fps;
  const ESSENCE = 6 * fps;
  const COMMENTARY = props.commentaryHighlight ? 5 * fps : 0;
  const ARC = props.structuralArc ? 8 * fps : 0;
  const FULL_SANSKRIT = 6 * fps;
  const OUTRO = 3 * fps;

  const stanzaDurations = props.stanzas.map((s) => {
    const words = (s.simplifiedEnglish ?? "").split(/\s+/).length;
    return Math.ceil((words / 3) * fps) + 4 * fps; // Sanskrit display + karaoke
  });

  let cursor = 0;
  const hookStart = cursor; cursor += HOOK;
  const contextStart = cursor; cursor += CONTEXT;
  const essenceStart = cursor; cursor += ESSENCE;

  const stanzaStarts = stanzaDurations.map((d) => {
    const s = cursor; cursor += d; return s;
  });

  const commentaryStart = cursor; cursor += COMMENTARY;
  const arcStart = cursor; cursor += ARC;
  const sanskritStart = cursor; cursor += FULL_SANSKRIT;
  const outroStart = cursor; cursor += OUTRO;

  return (
    <AbsoluteFill style={{ background: theme.background }}>
      {/* Hook */}
      <Sequence from={hookStart} durationInFrames={HOOK}>
        <HookSlide overallSummary={props.overallSummary} theme={theme} />
      </Sequence>

      {/* Context */}
      <Sequence from={contextStart} durationInFrames={CONTEXT}>
        <ContextSlide props={props} theme={theme} />
      </Sequence>

      {/* Essence */}
      <Sequence from={essenceStart} durationInFrames={ESSENCE}>
        <EssenceSlide takeaway={props.takeaway} theme={theme} />
      </Sequence>

      {/* Stanzas — English hero with Sanskrit reference */}
      {props.stanzas.map((stanza, i) => {
        const stanzaStart = stanzaStarts[i];
        const duration = stanzaDurations[i];
        const sanskritShowDuration = 3 * fps;

        return (
          <Sequence key={stanza.id} from={stanzaStart} durationInFrames={duration}>
            <AbsoluteFill style={{ background: theme.background }}>
              {/* Sanskrit at top */}
              <div
                style={{
                  position: "absolute",
                  top: 100,
                  left: 40,
                  right: 40,
                }}
              >
                <SanskritText
                  lines={stanza.sanskritLines}
                  fontSize={48}
                  color={theme.sanskritColor}
                />
              </div>

              {/* English karaoke in center-bottom */}
              <KaraokeCaption
                text={stanza.simplifiedEnglish ?? ""}
                startFrame={sanskritShowDuration}
                fontSize={52}
                highlightColor={theme.text}
                wordsPerSecond={2.5}
              />
            </AbsoluteFill>
          </Sequence>
        );
      })}

      {/* Commentary Highlight */}
      {props.commentaryHighlight && (
        <Sequence from={commentaryStart} durationInFrames={COMMENTARY}>
          <CommentarySlide
            author={props.commentaryHighlight.author}
            text={props.commentaryHighlight.text}
            theme={theme}
          />
        </Sequence>
      )}

      {/* Structural Arc */}
      {props.structuralArc && (
        <Sequence from={arcStart} durationInFrames={ARC}>
          <AbsoluteFill style={{ background: theme.background }} />
          <ArcSlide arc={props.structuralArc} theme={theme} />
        </Sequence>
      )}

      {/* Full Sanskrit */}
      <Sequence from={sanskritStart} durationInFrames={FULL_SANSKRIT}>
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

      {/* Outro */}
      <Sequence from={outroStart} durationInFrames={OUTRO}>
        <OutroSlide theme={theme} />
      </Sequence>
    </AbsoluteFill>
  );
};
