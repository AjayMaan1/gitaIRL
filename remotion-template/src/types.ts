export interface Stanza {
  id: string;
  label: string;
  sanskritLines: string[];
  simplifiedEnglish?: string;
}

export interface ArcMovement {
  label: string;
  lines: string;
  text: string;
}

export interface StructuralArc {
  movements: ArcMovement[];
}

export interface CommentaryHighlight {
  author: string;
  text: string;
}

/** Credited, verbatim translation shown under the Devanagari. Never LLM-edited. */
export interface LiteralTranslation {
  text: string;
  author: string;
  sourceKey?: string;
  tradition?: string;
}

/** Identity + multi-verse unit ("2.62–63"). */
export interface VerseRef {
  id: string;
  unit: string[];
  unitLabel: string;
  numberingScheme?: string;
}

export interface GitaVerseProps extends Record<string, unknown> {
  _id: string;
  chapter: number;
  verse: number;
  chapterName: string;
  chapterNameEnglish: string;
  chapterMeaning: string;
  chapterSummary: string;
  yogaPath: string;
  speaker: string;
  speakerSanskrit: string;
  date: string;
  sanskritLines: string[];
  transliteration: string;
  hindiMeaning: string;
  literalTranslation?: LiteralTranslation;
  verseRef?: VerseRef;
  speakerRole?: "teacher" | "questioner" | "narrator";
  verseMode?: string;
  captionExpansion?: string;
  overallSummary: string;
  takeaway: string;
  stanzas: Stanza[];
  structuralArc: StructuralArc | null;
  hookQuestion: string;
  hookShort?: string;
  punchline?: string;
  setup?: string;
  dailyLifeExample: string;
  applyToday: string;
  applyTodayContext?: string;
  applyTodayEmphasis?: string;
  showApplyTodayLabel?: boolean;
  imageSet: string[];
  englishImages?: string[];
  theme: ThemeName;
  translations: Record<string, string>;
  commentaries: Record<string, Record<string, string>>;
  commentaryHighlight: CommentaryHighlight | null;
  reelFlow: SlideConfig[];
}

export type SlideType = "hook" | "sanskrit" | "english" | "dailyLife" | "applyToday" | "commentary" | "outro" | "punchline" | "setup" | "verseStamp";

export interface SlideConfig {
  type: SlideType;
  durationSeconds?: number;
}

export type ThemeName = "saffron" | "gold" | "blue" | "teal" | "purple" | "crimson";

export interface ThemeColors {
  primary: string;
  secondary: string;
  accent: string;
  background: string;
  overlay: string;
  text: string;
  textSecondary: string;
  sanskritColor: string;
}
