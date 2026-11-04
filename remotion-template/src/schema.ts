/**
 * Zod schemas for runtime validation of GitaVerse props.
 * Catches data shape errors before they cause rendering issues.
 */
import { z } from "zod";

export const StanzaSchema = z.object({
  id: z.string(),
  label: z.string(),
  sanskritLines: z.array(z.string()),
  simplifiedEnglish: z.string(),
});

export const ArcMovementSchema = z.object({
  label: z.string(),
  lines: z.string(),
  text: z.string(),
});

export const StructuralArcSchema = z.object({
  movements: z.array(ArcMovementSchema),
});

export const CommentaryHighlightSchema = z.object({
  author: z.string(),
  text: z.string(),
});

export const SlideConfigSchema = z.object({
  type: z.enum([
    "hook",
    "hindi",
    "sanskrit",
    "english",
    "dailyLife",
    "applyToday",
    "commentary",
    "outro",
    "punchline",
    "setup",
    "verseStamp",
  ]),
  durationSeconds: z.number().optional(),
});

export const LiteralTranslationSchema = z.object({
  text: z.string(),
  author: z.string(),
  sourceKey: z.string().optional(),
  tradition: z.string().optional(),
});

export const VerseRefSchema = z.object({
  id: z.string(),
  unit: z.array(z.string()),
  unitLabel: z.string(),
  numberingScheme: z.string().optional(),
});

export const GitaVersePropsSchema = z.object({
  _id: z.string(),
  chapter: z.number(),
  verse: z.number(),
  chapterName: z.string(),
  chapterNameEnglish: z.string(),
  chapterMeaning: z.string(),
  chapterSummary: z.string(),
  yogaPath: z.string(),
  speaker: z.string(),
  speakerSanskrit: z.string(),
  date: z.string(),
  sanskritLines: z.array(z.string()),
  transliteration: z.string(),
  hindiMeaning: z.string(),
  literalTranslation: LiteralTranslationSchema.optional(),
  verseRef: VerseRefSchema.optional(),
  speakerRole: z.enum(["teacher", "questioner", "narrator"]).optional(),
  verseMode: z.string().optional(),
  captionExpansion: z.string().optional(),
  overallSummary: z.string(),
  takeaway: z.string(),
  stanzas: z.array(StanzaSchema),
  structuralArc: StructuralArcSchema.nullable(),
  hookQuestion: z.string(),
  dailyLifeExample: z.string(),
  applyToday: z.string(),
  applyTodayContext: z.string().optional(),
  applyTodayEmphasis: z.string().optional(),
  showApplyTodayLabel: z.boolean().optional(),
  imageSet: z.array(z.string()),
  englishImages: z.array(z.string()).optional(),
  theme: z.enum(["saffron", "gold", "blue", "teal", "purple", "crimson"]),
  translations: z.record(z.string(), z.string()),
  commentaries: z.record(z.string(), z.record(z.string(), z.string())),
  commentaryHighlight: CommentaryHighlightSchema.nullable(),
  reelFlow: z.array(SlideConfigSchema),
});

/**
 * Validates and parses GitaVerse props.
 * Throws descriptive error if validation fails.
 */
export function validateGitaVerseProps(props: unknown) {
  return GitaVersePropsSchema.parse(props);
}

/**
 * Safe validation that returns a result object instead of throwing.
 */
export function safeValidateGitaVerseProps(props: unknown) {
  return GitaVersePropsSchema.safeParse(props);
}
