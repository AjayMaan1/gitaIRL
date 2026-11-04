/**
 * Centralized configuration for Gita Daily video rendering.
 * All timing, sizing, and animation constants in one place.
 */

export const VIDEO_CONFIG = {
  // Video specs
  FPS: 30,
  DIMENSIONS: {
    width: 1080,
    height: 1920, // 9:16 portrait for Reels
  },
  COVER_DIMENSIONS: {
    width: 1080,
    height: 1080, // Square for Instagram/YouTube thumbnail
  },

  // Slide durations (seconds) - based on Instagram Reels research
  // Algorithm prioritizes: Shares > Completion > Likes
  // Duration is content-driven — never cut slides to hit a time target
  // Prefer concise English to shorten duration; allow longer reels if needed
  SLIDE_DURATIONS: {
    hook: 3,       // Reduced from 4s - hook must be immediate
    // hindi removed — always use sanskrit
    sanskrit: 2,   // DEFAULT: 2s flash (curiosity gap, not comprehension)
                   // Override to 4s for metaphysical, 5s for famous verses only
    english: 0,    // Auto-calculated from content length - NO MAX CAP
    englishMax: 999, // Effectively unlimited - let content dictate duration
    dailyLife: 5,  // The "oh shit" moment - what gets shared
    applyToday: 4, // Save trigger - actionable insight
    commentary: 5, // For metaphysical verses only
    outro: 3,      // Minimal - don't waste time on branding
    punchline: 0,  // Auto-calculated from content (like english)
    setup: 5,      // Fixed - static text micro-scenario
    verseStamp: 3, // Fixed - verse ref + applyToday closing
  },

  // Crossfade between slides (frames) — variable per transition type
  CROSSFADE_FRAMES: 10,        // Default for standard (30s reels)
  CROSSFADE_FRAMES_SHORT: 6,   // Default for short reels (< 20s)
  // Per-slide transition: type + frame count for how each slide EXITS
  // The next slide's entrance mirrors this exit transition
  TRANSITION_PER_SLIDE: {
    "hook":       { type: "lightleak", frames: 8 },    // Warm bloom out (cinematic, not harsh cut)
    "sanskrit":   { type: "dissolve",  frames: 10 },   // Sacred dissolve
    "english":    { type: "lightleak", frames: 14 },   // Warm bloom into next slide
    "dailyLife":  { type: "dissolve",  frames: 12 },   // Smooth cinematic
    "applyToday": { type: "dissolve",  frames: 0 },    // Last slide — no exit transition
    "commentary": { type: "dissolve",  frames: 12 },   // Smooth cinematic
    "outro":      { type: "dissolve",  frames: 0 },    // No transition (end)
    "punchline":  { type: "scalezoom", frames: 8 },    // Zoom into impact
    "setup":      { type: "dissolve",  frames: 8 },    // Smooth
    "verseStamp": { type: "dissolve",  frames: 0 },    // No transition (closing)
  } as Record<string, { type: string; frames: number }>,

  // Text animation timing (frames) - optimized for Instagram 3s hold rate
  ANIMATION_TIMING: {
    labelFadeIn: 1,     // Minimal fade to avoid interpolation errors (was 0)
    textFadeIn: 3,      // Instant read — hook must be fully visible by frame 3 (0.1s)
    textSlideDistance: 20, // Reduced from 30 for snappier feel
    stanzaLabelFadeIn: 12,
    stanzaTextFadeIn: 18,
    captionFadeIn: 10,
  },

  // Typography
  FONTS: {
    heading: "'Cormorant Garamond', serif",
    body: "'Inter', sans-serif",
    sanskrit: "'Noto Serif Devanagari', serif",
  },

  // Text sizing (optimized for Instagram - 85% watch without sound)
  FONT_SIZES: {
    hook: {
      small: 52,    // +18% from 44 (long text, 120+ chars)
      medium: 60,   // +15% from 52 (90-120 chars)
      large: 68,    // +13% from 60 (60-90 chars)
      xlarge: 76,   // +12% from 68 (under 60 chars)
    },
    sanskrit: 60,   // +15% from 52
    // hindi removed — always use sanskrit
    english: 60,    // +15% from 52
    hookShort: 80,  // Bigger for short reels (fewer chars)
    punchline: 60,  // Same as english (uses KaraokeCaption)
    setup: 64,      // Slightly larger, static text
    caption: 42,    // +17% from 36
    label: 42,      // +17% from 36
  },

  // English slide layout — sacred/premium golden hierarchy on cinematic background
  // Flex column with margin-based spacing from JSON spec
  ENGLISH_SLIDE: {
    // 1. "BHAGAVAD GITA" — golden, all-caps, 0.118em letter spacing
    brandFontSize: 62,
    brandLetterSpacing: "0.118em",
    brandTop: 240,
    // 2. "CHAPTER X · VERSE Y" — golden, all-caps, 0.12em letter spacing
    refFontSize: 39,
    refLetterSpacing: "0.12em",
    refMarginTop: 5,
    // 3. Separator line — golden horizontal rule, 650px wide
    dividerWidth: 650,
    dividerHeight: 1,
    dividerMarginTop: 20,
    // 4. Sanskrit verse — warm amber Devanagari, 1.29x leading, 60px side margins
    sanskritFontSize: 58,
    sanskritLineHeight: 1.29,
    sanskritMaxLines: 4,
    sanskritMarginTop: 35,
    sanskritMarginHorizontal: 60,
    // 4b. Literal translation — credited, verbatim, warm white serif under the Devanagari
    literalFontSize: 34,
    literalLineHeight: 1.35,
    literalMarginTop: 26,
    literalMarginHorizontal: 90,
    literalColor: "rgba(255, 248, 235, 0.92)",
    literalCreditFontSize: 24,
    literalCreditColor: "rgba(212, 175, 55, 0.8)",
    summaryLabel: "In today's words",
    // 5. Chapter name — golden italic (was yogaPath; chapter names are the correct labels)
    attributionFontSize: 32,
    attributionMarginTop: 10,
    // 6. English translation — white, regular weight, no pill, above IG UI zone
    captionBottom: 520,
    captionFontSize: 50,
    captionLineHeight: 1.3,
    captionFontWeight: 400,
    captionPadding: 50,
    captionBlur: 12,
    captionBgOpacity: 0.35,
    captionBorderRadius: 20,
    captionShadow: "0px 6px 15px rgba(0,0,0,0.7)",
    captionBorder: "1px solid rgba(212, 175, 55, 0.3)",
    // Colors
    goldColor: "#D4AF37",
    sanskritColor: "#E5C07B",
  },

  // Hook text sizing thresholds
  HOOK_SIZE_THRESHOLDS: {
    small: 120, // chars > 120 = 44px
    medium: 90, // chars > 90 = 52px
    large: 60, // chars > 60 = 60px
    // else = 68px
  },

  // Reading speed (words per second)
  READING_SPEED: {
    english: 2.8,
    englishExplained: 2.8,
  },

  // Ken Burns animation — content-aware motion per slide type
  KEN_BURNS: {
    zoomAmount: 0.15,
    panAmount: 5, // percentage
    directions: ["zoom-in", "pan-left", "zoom-out", "pan-right"] as const,
    // Slide-type-aware: each type gets a preferred direction + intensity
    slideMotion: {
      // Motion arc: in → out → left → right → in → out (breathing rhythm, never repeat direction)
      hook:       { direction: "zoom-in",   zoom: 0.12, pan: 0 },    // Gentle pull-in — 0.25 was too aggressive, competed with text snap
      sanskrit:   { direction: "zoom-out",  zoom: 0.06, pan: 0 },    // Sacred pull-back, reveals full verse
      english:    { direction: "zoom-in",   zoom: 0.03, pan: 0 },    // Very slow zoom-in (not pan — pan conflicts with reading eye movement)
      dailyLife:  { direction: "pan-right", zoom: 0.06, pan: 6 },    // Contrast — modern world movement
      applyToday: { direction: "zoom-in",   zoom: 0.10, pan: 0 },    // Pull back toward focus
      commentary: { direction: "pan-left",  zoom: 0.05, pan: 3 },    // Gentle drift, wider perspective
      outro:      { direction: "zoom-out",  zoom: 0.08, pan: 0 },    // Pulling away — closing
      punchline:  { direction: "zoom-in",   zoom: 0.16, pan: 0 },    // Aggressive pull-in for impact
      setup:      { direction: "pan-right", zoom: 0.06, pan: 5 },    // Gentle drift, modern scene
      verseStamp: { direction: "zoom-out",  zoom: 0.04, pan: 0 },    // Slow pull-back, closing
    } as Record<string, { direction: string; zoom: number; pan: number }>,
  },

  // Film grain overlay — unifies AI-generated images under one aesthetic
  FILM_GRAIN: {
    opacity: 0.07,       // Visible on mobile after Instagram re-encoding (was 0.04, invisible)
    animate: true,        // Shift grain pattern per-frame for organic feel
  },

  // Vignette — draws eye to center, creates depth
  VIGNETTE: {
    intensity: 0.10,     // Reduced from 0.18 — was stacking with slide overlay to black out corners
    size: 0.7,           // Radius of the light center (0-1)
  },

  // Letterbox bars on hook slide — signals "cinematic" in first 0.5s
  LETTERBOX: {
    height: 30,          // px, thin bars at top and bottom
    enabledSlides: ["hook"],  // Only on hook slide
  },

  // Hook text snap animation — spring-based scale for scroll-stop
  HOOK_SNAP: {
    enabled: true,        // Re-enabled with spring physics (settles in ~6 frames, no longer fights KB zoom)
    scaleFrom: 1.04,
    scaleTo: 1.0,
    durationFrames: 9,
  },

  // Spring physics configs — organic deceleration without visible bounce
  SPRING_CONFIGS: {
    textEntrance: { damping: 18, stiffness: 120, mass: 0.8 },   // ~15 frames settle, general text slide-up
    scaleSettle:  { damping: 14, stiffness: 170, mass: 0.5 },   // ~6 frames settle, hook snap / scale pops
    accentReveal: { damping: 20, stiffness: 100, mass: 1.0 },   // ~20 frames settle, decorative elements
  },

  // Animated color grading — images warm up subtly over each slide's duration
  COLOR_GRADE: {
    enabled: true,
    sepiaRange: [0.04, 0.12] as readonly [number, number],
    saturateRange: [1.0, 1.15] as readonly [number, number],
    brightnessRange: [0.98, 1.02] as readonly [number, number],
  },

  // Hook staggered word entrance — words appear one by one for scroll-stop effect
  HOOK_STAGGER: {
    enabled: true,
    frameOffsetPerWord: 1,  // 1 frame between each word
    slideDistance: 6,       // px per-word slide-up
  },

  // Floating dust motes — subtle light particles for organic atmosphere
  FLOATING_MOTES: {
    enabled: true,
    count: 10,
    minSize: 2,
    maxSize: 4,
    minOpacity: 0.08,
    maxOpacity: 0.15,
  },

  // Text parallax — opposing drift between text and background for depth
  TEXT_PARALLAX: {
    driftPx: 12,         // Increased from 3 — visible on mobile after IG compression
    scaleOffset: 0.008,  // Text starts slightly larger, settles to 1.0
  },

  // Per-slide color temperature shift (hue-rotate degrees on background image)
  COLOR_TEMPERATURE: {
    enabled: true,
    hook: -3,        // slightly cool (tension)
    sanskrit: 5,     // warm golden (sacred)
    english: 0,      // neutral
    dailyLife: -2,   // slightly cool (modern)
    applyToday: 4,   // warm (inspirational)
    commentary: 2,   // slightly warm
    outro: 3,        // warm closing
    punchline: 0,    // neutral
    setup: -2,       // slightly cool
    verseStamp: 3,   // warm
  } as Record<string, number | boolean>,

  // Ambient light overlay — warm radial gradient drifting across frame
  AMBIENT_LIGHT: {
    enabled: true,
    opacity: 0.05,
    size: 80, // percent of viewport
  },

  // Padding/spacing — tuned for Instagram Reels safe zones
  // Instagram overlays: top ~100px, bottom ~350px, right ~120px (y=800-1500)
  SPACING: {
    slideHorizontal: 60,
    slideTop: 80,
    slideBottom: 420,
    captionBottom: 300,     // Clears Instagram caption zone (bottom ~350px)
    captionHorizontal: 60,  // Left margin for karaoke caption
    captionRight: 154,      // Extra right margin to clear IG buttons
  },
} as const;

// Type exports for use in components
export type KenBurnsDirection = (typeof VIDEO_CONFIG.KEN_BURNS.directions)[number];
