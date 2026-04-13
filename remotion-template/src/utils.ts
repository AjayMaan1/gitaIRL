const DEVANAGARI_DIGITS = "०१२३४५६७८९";

export function toDevanagariNumerals(n: number): string {
  return String(n).replace(/[0-9]/g, (d) => DEVANAGARI_DIGITS[parseInt(d)]);
}

/**
 * Breathing glow textShadow for gold accent elements.
 * Oscillates shadow spread/opacity on a sine cycle — like candlelight.
 */
export function breathingGlow(
  frame: number,
  fps: number,
  color: string,
  cycleDuration = 4,
  minSpread = 8,
  maxSpread = 16,
  minOpacity = 0.2,
  maxOpacity = 0.4,
): string {
  const cycleFrames = fps * cycleDuration;
  const progress = (frame % cycleFrames) / cycleFrames;
  const breath = Math.sin(progress * Math.PI * 2);
  const t = breath * 0.5 + 0.5; // normalize 0..1
  const spread = minSpread + (maxSpread - minSpread) * t;
  const opacity = minOpacity + (maxOpacity - minOpacity) * t;
  const rgb = hexToRgb(color);
  return `0 0 ${spread}px rgba(${rgb}, ${opacity})`;
}

/** Convert hex color (#RRGGBB) to "R, G, B" string for rgba(). */
export function hexToRgb(hex: string): string {
  const h = hex.replace("#", "");
  const r = parseInt(h.substring(0, 2), 16);
  const g = parseInt(h.substring(2, 4), 16);
  const b = parseInt(h.substring(4, 6), 16);
  return `${r}, ${g}, ${b}`;
}

/**
 * Per-slide-type gradient overlay.
 * Dark at top (text zone) → lighter center (image breathes) → dark at bottom (caption zone).
 * Hook is darkest overall for maximum text contrast; English lighter so image shows through.
 */
// Minimum center opacity to meet WCAG AA contrast (4.5:1) on light images
const MIN_CENTER_OPACITY = 0.45;

const SLIDE_OVERLAY_OPACITY: Record<string, [number, number, number, number, number]> = {
  // [top, upper-mid, center, lower-mid, bottom]
  hook:       [0.88, 0.55, 0.45, 0.65, 0.88],
  sanskrit:   [0.82, 0.48, 0.45, 0.55, 0.80],
  english:    [0.82, 0.50, 0.45, 0.58, 0.85],
  dailyLife:  [0.82, 0.50, 0.45, 0.60, 0.82],
  applyToday: [0.82, 0.50, 0.45, 0.60, 0.82],
  commentary: [0.80, 0.48, 0.45, 0.58, 0.80],
  outro:      [0.82, 0.55, 0.48, 0.62, 0.82],
  punchline:  [0.80, 0.45, 0.45, 0.58, 0.85],
  setup:      [0.85, 0.52, 0.45, 0.62, 0.85],
  verseStamp: [0.82, 0.55, 0.50, 0.60, 0.82],
};

/**
 * Build the gradient overlay for a slide. When textLength is provided,
 * long text (>180 chars) gets a slightly darker overlay for readability.
 */
export function buildSlideOverlay(
  slideType: string,
  backgroundHex: string,
  textLength?: number,
): string {
  const rgb = hexToRgb(backgroundHex);
  const base = SLIDE_OVERLAY_OPACITY[slideType] || SLIDE_OVERLAY_OPACITY.english;
  // Bump opacity by up to 0.06 for text-heavy slides
  const boost =
    textLength !== undefined && textLength > 180
      ? Math.min((textLength - 180) / 300, 0.06)
      : 0;
  const opacities = base.map((o, i) => {
    const boosted = Math.min(o + boost, 0.95);
    // Enforce WCAG minimum on center band (index 2)
    return i === 2 ? Math.max(boosted, MIN_CENTER_OPACITY) : boosted;
  }) as [number, number, number, number, number];
  return `linear-gradient(180deg, rgba(${rgb}, ${opacities[0]}) 0%, rgba(${rgb}, ${opacities[1]}) 30%, rgba(${rgb}, ${opacities[2]}) 50%, rgba(${rgb}, ${opacities[3]}) 75%, rgba(${rgb}, ${opacities[4]}) 100%)`;
}
