#!/usr/bin/env python3
from __future__ import annotations
"""
Generate Gemini image prompts for today's Gita reel.

Reads the enriched props JSON and produces tailored prompts that:
- Open with a HOOK image that stops the scroll
- Tell a visual story connected to the verse's actual meaning
- Scale dynamically: number of images follows the verse structure

The slide count is NEVER hardcoded. It emerges from:
  1 hook  (always — this is slide 1, the scroll-stopper)
  + N stanza images  (one per stanza in the props — could be 1, 2, 3…)
  + 0-1 speaker image  (only when the verse involves dialogue or a dramatic speaker moment)
  + 0-1 context/world image  (only when the chapter setting matters for understanding)
  + 0-1 arc image  (only if structuralArc is present)

Usage:
    python scripts/generate_image_prompts.py                    # from latest props
    python scripts/generate_image_prompts.py --props path.json  # from specific file

Output:
    output/YYYY-MM-DD/image-prompts.md    (human-readable prompts to paste into Gemini)
    output/YYYY-MM-DD/image-prompts.json  (structured for automation)
"""

import argparse
import json
import math
import re as _re
import sys
import traceback
from datetime import date
from pathlib import Path

# Ensure scripts directory is on path for cross-script imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"

# ─── Style anchor ────────────────────────────────────────────────────────
# Appended to every prompt so all images share a visual language.

BASE_STYLE = (
    "Cinematic digital painting, painterly textures, volumetric light rays. "
    "Portrait 9:16 (1080x1920). No text, no UI, no watermarks. "
    "Subject centered. Top 40% dark and atmospheric for text overlay. "
    "Bottom 25% dark moody space for captions. "
    "Keep details 10% from edges (animation will crop). "
    "Deep depth of field with bokeh on background."
)

# Visual style rotation — prevents monotony across daily posts.
# Each style produces a distinct aesthetic while maintaining cinematic quality.
VISUAL_STYLES = {
    "classical": (
        "Indian classical aesthetic: rich fabrics, ornate jewelry, temple architecture. "
        "Warm amber and gold tones with deep shadows. "
        "Inspired by Raja Ravi Varma and Ajanta murals, not flat miniature style."
    ),
    "minimal": (
        "Minimal composition: single bold subject against vast negative space. "
        "Ink-wash quality with controlled splashes of color. "
        "Inspired by Japanese sumi-e meets Indian miniature. Sparse, powerful, meditative."
    ),
    "photorealistic": (
        "Photorealistic style as if captured by a cinema camera. "
        "Natural lighting with lens flare and atmospheric haze. "
        "Skin textures, fabric weave, dust particles all visible. "
        "Inspired by Deakins cinematography meets Indian mythological realism."
    ),
}

# Default to classical for backwards compatibility
CLASSICAL_STYLE = VISUAL_STYLES["classical"]


def _select_visual_style(day_seed: int) -> tuple[str, str]:
    """Rotate visual style daily for variety. Returns (style_name, style_text)."""
    import random
    rng = random.Random(day_seed)
    style_name = rng.choice(list(VISUAL_STYLES.keys()))
    return style_name, VISUAL_STYLES[style_name]

# ─── Speaker visual descriptions ─────────────────────────────────────────

KRISHNA_VISUAL_TRADITIONS = {
    "north_indian": {
        "appearance": (
            "Young divine figure with blue-tinged skin, golden crown with peacock feather, "
            "yellow silk dhoti, sacred Vaijayanti garland, gentle yet commanding presence, "
            "eyes radiating calm wisdom"
        ),
        "label": "North Indian / ISKCON",
    },
    "south_indian": {
        "appearance": (
            "Dark-complexioned divine figure with rich dark skin, ornate gold temple jewelry, "
            "tall Vaishnava tilakam on forehead, silk veshti with zari border, "
            "standing in tribhanga pose, inspired by Thanjavur and Mysore painting traditions"
        ),
        "label": "South Indian / Dravidian",
    },
    "abstract": {
        "appearance": (
            "Divine presence suggested through light and color rather than literal form: "
            "radiant blue-gold aura, peacock feather motif dissolving into cosmic patterns, "
            "suggestion of a figure within light rays, beyond physical depiction"
        ),
        "label": "Abstract / Universal",
    },
}


def _select_krishna_tradition(day_seed: int) -> dict:
    """Rotate Krishna's visual tradition daily to prevent homogenized depictions."""
    import random
    traditions = list(KRISHNA_VISUAL_TRADITIONS.keys())
    rng = random.Random(day_seed)
    key = rng.choice(traditions)
    return KRISHNA_VISUAL_TRADITIONS[key]


SPEAKER_VISUAL = {
    "Sri Krishna": {
        "appearance": (
            "Young divine figure with blue-tinged skin, golden crown with peacock feather, "
            "yellow silk dhoti, sacred Vaijayanti garland, gentle yet commanding presence, "
            "eyes radiating calm wisdom"
        ),
        "charioteer": (
            "standing on Arjuna's magnificent war chariot drawn by four white horses, the Hanuman banner above, "
            "holding only the reins and whip, unarmed and unarmoured as Parthasarathi, "
            "the vast Kurukshetra battlefield stretching behind"
        ),
    },
    "Arjuna": {
        "appearance": (
            "Tall, muscular Kshatriya warrior with long dark hair tied back, "
            "silver-white Gandiva bow across his shoulder, jeweled arm guards, "
            "conflicted soulful eyes, royal bearing despite inner turmoil"
        ),
    },
    "Sanjaya": {
        "appearance": (
            "Middle-aged royal advisor in simple white robes, serene face, "
            "eyes half-closed as if seeing distant events through divine vision, "
            "seated in the dim torch-lit palace of Hastinapura"
        ),
    },
    "Dhritarashtra": {
        "appearance": (
            "Elderly king, blind from birth, eyes unfocused and clouded, face uncovered, "
            "on an ornate golden throne in Hastinapura, jeweled crown, "
            "hands gripping the armrests with anxious tension as he listens to Sanjaya, "
            "shadows of flickering oil lamps across his worried face"
        ),
    },
}

# Theme → color direction for Gemini
# ─── Camera direction per slide type ─────────────────────────────────────
# Each slide type gets specific framing guidance so images work WITH
# the Ken Burns animation (which zooms/pans during playback).

CAMERA_DIRECTION = {
    "hook": (
        "CAMERA: Extreme close-up or dramatic low angle. Single bold subject. "
        "High contrast — deep shadows, one strong light source. "
        "Shallow depth of field, background crushed to bokeh. "
        "Composition: subject slightly off-center (rule of thirds), "
        "strong negative space in the upper half for text overlay. "
        "The image will ZOOM IN during playback — center the focal point."
    ),
    "speaker": (
        "CAMERA: Medium close-up, slightly low angle (heroic framing). "
        "Shallow depth of field — face tack-sharp, background soft. "
        "Rembrandt lighting: one side lit, other in shadow. "
        "Eyes are the focal point. Catch light in the eyes. "
        "Composition: face at the upper-third intersection, "
        "looking space on one side. Environmental details blurred behind."
    ),
    "context": (
        "CAMERA: Wide establishing shot or aerial/crane angle. "
        "Deep depth of field — everything sharp from foreground to horizon. "
        "Epic scale: tiny figures against vast landscape. "
        "Leading lines drawing the eye to the center (paths, rivers, army lines). "
        "Atmospheric perspective: layers of haze creating depth. "
        "The image will PAN during playback — place interesting details at both edges."
    ),
    # Stanza has multiple camera options — rotated per stanza index to avoid visual monotony
    "stanza": (
        "CAMERA: Varies by stanza position (see note below). "
        "Moderate depth of field — subject sharp, mid-ground visible, background soft. "
        "Composition: strong diagonal lines or circular forms guiding the eye. "
        "Warm rim lighting on the subject, darker ambient fill. "
        "Leave the bottom third dark and atmospheric for caption overlay. "
        "The image will slowly DRIFT during playback — ensure composition works at slight offset."
    ),
    "stanza_wide": (
        "CAMERA: Wide shot or bird's eye view — reveals the full scene or symbolic landscape. "
        "Deep depth of field, everything sharp from foreground to horizon. "
        "Composition: rule of thirds with leading lines drawing eye to center. "
        "Leave top 40% dark/atmospheric for text overlay. "
        "Epic scale: the teaching feels vast."
    ),
    "stanza_abstract": (
        "CAMERA: Symbolic abstract composition — NOT a literal scene. "
        "A visual metaphor for the teaching: hands, objects, light, elements. "
        "Extreme close-up of a symbolic detail (hands, flame, water, eyes). "
        "High contrast, limited color palette, almost monochromatic with one accent. "
        "The image IS the concept, not an illustration of it."
    ),
    "stanza_overhead": (
        "CAMERA: Top-down / overhead view — looking straight down. "
        "Creates a sense of divine perspective, seeing the whole from above. "
        "Objects arranged in mandala-like composition on a dark surface. "
        "Shallow depth of field with blur at edges."
    ),
    "daily_life": (
        "CAMERA: Eye-level medium shot, cinematic shallow depth of field. "
        "Natural available light: window light, screen glow, desk lamp — NOT studio lit. "
        "Composition: subject at rule of thirds, environmental storytelling around them. "
        "Muted warm tones, one color accent from the theme palette. "
        "The image will PAN RIGHT during playback — place the subject at left-third "
        "so they're revealed during the pan."
    ),
}

# Theme → color direction for Gemini
THEME_COLOR_DIRECTION = {
    "saffron": "warm saffron, deep amber, burnished gold, hints of copper — like a fire at dusk",
    "gold": "luminous gold, divine yellow, cream white, honey tones — like temple light on polished brass",
    "blue": "deep Krishna-blue, sapphire, midnight indigo, silver starlight — like a monsoon sky at twilight",
    "teal": "sage green, teal, aquamarine, pearl white — like morning mist over a sacred river",
    "purple": "deep violet, twilight indigo, lavender, silver — like the sky between two worlds",
    "crimson": "deep crimson, blood red, maroon, dark bronze — like war drums and funeral pyres",
}


# ─── Helper functions ─────────────────────────────────────────────────────

def _get_verse_meaning(props: dict) -> str:
    """Extract the best available meaning text for image direction."""
    parts = []
    if props.get("hookQuestion"):
        parts.append(props["hookQuestion"])
    if props.get("overallSummary"):
        parts.append(props["overallSummary"])
    for stanza in props.get("stanzas", []):
        if stanza.get("simplifiedEnglish"):
            parts.append(stanza["simplifiedEnglish"])
    if not parts:
        for _, text in props.get("translations", {}).items():
            parts.append(text)
            if len(parts) >= 2:
                break
    if props.get("dailyLifeExample"):
        parts.append(props["dailyLifeExample"])
    if props.get("takeaway"):
        parts.append(props["takeaway"])
    return " ".join(parts)[:800]


def _get_speaker_desc(speaker: str, chapter: int, day_seed: int = 0) -> str:
    vis = SPEAKER_VISUAL.get(speaker, SPEAKER_VISUAL["Sri Krishna"])
    if speaker == "Sri Krishna":
        tradition = _select_krishna_tradition(day_seed)
        appearance = tradition["appearance"]
        charioteer = vis.get("charioteer", "")
        if chapter == 11:
            return (
                f"{appearance}, revealing his cosmic Vishwarupa form — "
                "multiple arms, faces, the entire universe visible within his body, "
                "blinding light emanating outward"
            )
        return f"{appearance}, {charioteer}"
    return vis["appearance"]


def _infer_emotion(meaning: str) -> str:
    """Map verse meaning to the dominant emotion the hook should evoke."""
    m = meaning.lower()
    # Order matters: more specific checks first
    if any(w in m for w in ["war", "fight", "battle", "kill", "slay", "destroy"]):
        return "Moral weight. The terrible gravity of doing what must be done."
    if any(w in m for w in ["death", "die", "soul", "eternal", "born", "perish", "indestructible"]):
        return "Awe at the infinite. The smallness of one life against the eternal."
    if any(w in m for w in ["desire", "attachment", "fruit", "result", "outcome", "craving"]):
        return "The quiet ache of letting go. Releasing what you desperately want to hold."
    if any(w in m for w in ["peace", "calm", "still", "meditat", "equanim", "tranquil"]):
        return "Deep inner stillness. The silence AFTER the storm."
    if any(w in m for w in ["devot", "love", "surrender", "refuge", "worship"]):
        return "Tender surrender. The relief of finally giving in to something greater."
    if any(w in m for w in ["duty", "action", "work", "karma", "right"]):
        return "Quiet resolve. The steel in someone who has chosen their path."
    if any(w in m for w in ["cosmic", "infinite", "everywhere", "pervade", "creation"]):
        return "Cosmic wonder. That vertigo when you glimpse how large reality actually is."
    if any(w in m for w in ["ignorance", "delusion", "darkness", "blind", "illusion"]):
        return "The suffocating weight of not-knowing. Darkness just before dawn."
    if any(w in m for w in ["anger", "lust", "greed", "enemy"]):
        return "Burning intensity. Something dangerous that must be recognized before it consumes you."
    if any(w in m for w in ["joy", "bliss", "liberat", "free", "moksha"]):
        return "Radiant release. The lightness of a burden finally set down."
    return "Profound stillness. A moment suspended between understanding and surrender."


def _suggest_hook_visuals(meaning: str, speaker: str) -> str:
    """Suggest 3-4 concrete visual subjects for the hook image."""
    m = meaning.lower()
    ideas = []

    if any(w in m for w in ["fruit", "result", "outcome", "reward"]):
        ideas.append("A warrior's hand slowly opening, letting grain scatter into wind, seeds catching golden light")
        ideas.append("A ripe mango hanging untouched from a branch, backlit, nobody reaching for it")
    if any(w in m for w in ["action", "work", "duty", "karma"]):
        ideas.append("Arjuna's hands gripping the bowstring — knuckles white, muscles taut, total focus")
        ideas.append("A blacksmith's hammer frozen mid-strike, sparks suspended in air like stars")
    if any(w in m for w in ["soul", "self", "atman", "eternal", "indestructible"]):
        ideas.append("A tiny unwavering flame in absolute darkness — no wind, no flicker, just being")
        ideas.append("Warrior's armor being peeled away layer by layer, light glowing beneath the skin")
    if any(w in m for w in ["surrender", "devot", "love", "refuge"]):
        ideas.append("Cupped hands receiving sacred water, the sky reflected in the palms")
        ideas.append("A single lotus floating on black water, the first ray of dawn touching its petals")
    if any(w in m for w in ["peace", "still", "calm", "meditat"]):
        ideas.append("A lake so still it's indistinguishable from the sky it reflects")
        ideas.append("Morning fog over a river, the faintest outline of a figure sitting motionless within it")
    if any(w in m for w in ["cosmic", "infinite", "creation", "pervade"]):
        ideas.append("The cosmos reflected in a single open eye — galaxies spiraling inside a pupil")
        ideas.append("A conch shell spiraling inward endlessly, each layer revealing another universe")
    if any(w in m for w in ["anger", "lust", "greed", "enemy", "desire"]):
        ideas.append("A clenched fist wreathed in shadow-fire, the knuckles cracking, veins glowing")
        ideas.append("A beautiful golden cup overflowing with dark liquid that stains everything it touches")
    if any(w in m for w in ["death", "die", "perish", "destroy"]):
        ideas.append("A single arrow embedded in empty earth, no body, no blood — just the arrow and silence")
        ideas.append("Sunset bleeding crimson across a battlefield where the weapons have been abandoned")
    if any(w in m for w in ["mind", "thought", "restless", "control"]):
        ideas.append("A wild horse rearing against a golden thread — mane flying, muscles rippling, thread holding")
        ideas.append("A whirlpool of light and shadow inside a human silhouette, one still point at the center")

    if not ideas:
        ideas.append(f"Close-up of chariot wheel spokes — worn wood, iron rim, dust particles suspended in a shaft of light")
        ideas.append(f"{speaker}'s profile silhouetted against a setting sun, utterly still, the world moving behind")
        ideas.append("Sacred fire reflected in polished bronze, doubled and infinite")

    return " | ".join(ideas[:4])


def _build_visual_metaphor(meaning: str, label: str, speaker: str, chapter: int) -> str:
    """Build a specific visual metaphor for a stanza image."""
    m = meaning.lower()

    if "fire" in m or "burn" in m or "yajna" in m or "sacrifice" in m:
        return (
            "A sacred yajna fire — intense, controlled, flames climbing in a perfect spiral. "
            "The person tending it is barely visible, face lit from below. "
            "The fire IS the subject. Embers floating upward like tiny suns."
        )
    if "ocean" in m or "wave" in m or "sea" in m or "waters" in m:
        return (
            "A vast dark ocean at night, waves rolling with slow power. "
            "Moonlight creating a silver path across the water. "
            "A small figure stands at the shore — the ocean dwarfs everything."
        )
    if "tree" in m or "root" in m or "branch" in m or "banyan" in m:
        return (
            "An ancient banyan tree — impossibly large, aerial roots descending like curtains. "
            "Light filtering through the canopy. The roots reach both up and down. "
            "A figure sits in meditation among the roots."
        )
    if "sword" in m or "weapon" in m or "cut" in m or "sever" in m:
        return (
            "A blade being drawn from its sheath — the metal catching light in a razor-thin line. "
            "Extreme close-up. The hand holding it is perfectly steady. "
            "Symbolic: discrimination, wisdom that cuts through illusion."
        )
    if any(w in m for w in ["fruit", "result", "harvest", "reward", "outcome"]):
        return (
            "A warrior's hand held open, palm up — seeds scattering into wind. "
            "The seeds catch golden light as they fly. The hand is utterly relaxed. "
            "Behind: the blurred outline of a battlefield. Letting go of fruits."
        )
    if any(w in m for w in ["action", "work", "duty", "right to work", "karma"]):
        return (
            f"{speaker} on the chariot — focus on the HANDS. "
            "One hand gripping the reins (action), the other hand open and relaxed (no attachment). "
            "The battlefield is a blur of movement, but the hands are the still point. "
            "Split lighting: warm side (action), cool side (detachment)."
        )
    if any(w in m for w in ["soul", "self", "atman", "eternal", "indestructible"]):
        return (
            "A single point of golden light at the center of a dark human silhouette. "
            "The body is translucent, ghostly. The light is tiny but blindingly bright. "
            "Layers peeling away — armor, cloth, skin — revealing only light."
        )
    if any(w in m for w in ["surrender", "refuge", "take shelter", "bow"]):
        return (
            "A warrior kneeling, helmet removed, placing his weapon on the ground before a figure "
            "whose feet glow with soft light. Low angle — the kneeling figure fills the frame, "
            "the divine figure is only visible as radiance from above."
        )
    if any(w in m for w in ["equal", "same", "everywhere", "see god in all", "pervade"]):
        return (
            "A single scene split into translucent layers: a king and a beggar, a warrior and a sage, "
            "a flower and a stone — all overlapping, all sharing the same golden light. "
            "The message: everything is one."
        )
    if any(w in m for w in ["mind", "thought", "control", "restless", "wander"]):
        return (
            "A wild horse straining against a single thin golden thread — eyes wide, mane flying, "
            "muscles rippling. But the thread holds. The person holding it is calm, centered. "
            "The horse is the mind. The thread is discipline."
        )
    if any(w in m for w in ["dark", "ignorance", "delusion", "blind", "illusion"]):
        return (
            "A figure walking through dense fog on a battlefield littered with abandoned weapons. "
            "They can barely see their own hand. But ahead — the faintest glow, "
            "a crack in the fog where light is breaking through."
        )
    if any(w in m for w in ["anger", "lust", "greed", "enemy", "gate.*hell"]):
        return (
            "Three gates in a wall of shadow — one burning red (lust), one sickly gold (greed), "
            "one black and smoking (anger). A figure stands before them, one foot inside. "
            "The gates are beautiful and terrible."
        )
    if any(w in m for w in ["joy", "bliss", "liberat", "free", "moksha"]):
        return (
            "A figure standing at the edge of a cliff at sunrise, arms relaxed at their sides, "
            "armor discarded behind them. Ahead: a vast golden sky with no ground, no horizon. "
            "They are about to step into pure light."
        )
    if any(w in m for w in ["food", "eat", "sattvic", "rajasic", "tamasic"]):
        return (
            "Three offering plates side by side: one glowing with fresh fruits and grains (pure light), "
            "one spiced and overflowing (restless heat), one stale and dark (dull heaviness). "
            "The hands reaching for each plate tell the story."
        )
    if any(w in m for w in ["chariot", "horse", "rein", "body.*vehicle"]):
        return (
            "An ornate war chariot seen from behind — the driver (intellect) holding the reins, "
            "five horses (senses) pulling in different directions, one passenger (soul) sitting still. "
            "The chariot IS the body. Epic scale, mythic lighting."
        )
    if any(w in m for w in ["birth", "rebirth", "born again", "transmigrate"]):
        return (
            "A worn set of clothes falling from a figure as they step forward, "
            "while new radiant garments materialize around them — mid-transformation. "
            "The old body discarded like fabric, the new one forming from light."
        )

    # Fallback: speaker in the act of teaching this specific truth
    return (
        f"{speaker} in the moment of speaking this truth — "
        "captured mid-word, one hand raised in explanation. "
        "The listener (Arjuna) is partially visible, leaning forward. "
        "Between them: the space where the teaching lives, filled with light."
    )


# ─── English slide multi-image support ───────────────────────────────────
# The English slide is the longest in the reel (10-16+ seconds). A single
# image with slow Ken Burns gets monotonous. These functions determine how
# many images to generate and split the on-screen text into segments so each
# image prompt is tied to specific sentences the viewer will be reading.

_FPS = 30
_WPS = 3.5  # words per second, matches KaraokeCaption and VIDEO_CONFIG.READING_SPEED.english


def compute_english_image_count(overall_summary: str) -> int:
    """
    Determine how many images the English slide needs.

    Replicates the duration logic from GitaVerseDaily.tsx computeEnglishDuration:
    sentences split by [.!?], 3.5 wps, inter-sentence pauses, 1s buffer.
    Then: floor(duration_seconds / 5), clamped to [2, 4].

    Minimum 2 images ensures visual variety via CyclingKenBurnsBackground.
    Minimum 5 seconds per image ensures each is perceived (not just flashed).
    Maximum 4 images avoids visual noise on even the longest slides.
    """
    if not overall_summary or not overall_summary.strip():
        return 2

    sentences = _re.split(r'(?<=[.!?])\s+', overall_summary.strip())
    sentences = [s for s in sentences if s.strip()]

    total_frames = 0
    for i, sent in enumerate(sentences):
        words = len(sent.split())
        total_frames += math.ceil((words / _WPS) * _FPS)
        if i < len(sentences) - 1:
            last_char = sent.strip()[-1]
            gap = 0.8 if last_char == '?' else 0.5
            total_frames += math.ceil(_FPS * gap)

    total_frames += _FPS  # 1s buffer
    duration_seconds = total_frames / _FPS

    count = int(duration_seconds // 5)
    return max(2, min(count, 4))


def _split_summary_for_images(overall_summary: str, image_count: int) -> list[str]:
    """
    Split overallSummary sentences into image_count groups.

    Each group becomes the 'on-screen text' context for that image's prompt,
    so the image visually amplifies the words the viewer is reading.
    """
    sentences = _re.split(r'(?<=[.!?])\s+', overall_summary.strip())
    sentences = [s for s in sentences if s.strip()]

    if not sentences:
        return [overall_summary] * image_count

    if len(sentences) <= image_count:
        groups = [[s] for s in sentences]
        while len(groups) < image_count:
            groups.append([sentences[-1]])
        return [' '.join(g) for g in groups]

    # Distribute sentences across images as evenly as possible
    groups: list[list[str]] = [[] for _ in range(image_count)]
    per_group = len(sentences) / image_count
    for i, sent in enumerate(sentences):
        group_idx = min(int(i / per_group), image_count - 1)
        groups[group_idx].append(sent)

    return [' '.join(g) for g in groups]


# Visual arc definitions for multi-image English slides.
# Each arc position has an emotional register and camera direction that
# creates a mini narrative: tension builds, insight arrives, understanding lands.
ENGLISH_VISUAL_ARC = {
    2: [
        {
            "role": "setup",
            "label": "SETUP",
            "emotional_register": "tension, weight, the unresolved question",
            "camera": (
                "CAMERA: Close-up or medium close-up. Intimate framing. "
                "Something unresolved, a question hanging in the air. "
                "Shallow depth of field. Subject slightly off-center. "
                "The image will ZOOM IN during display."
            ),
        },
        {
            "role": "resolution",
            "label": "RESOLUTION",
            "emotional_register": "clarity, release, understanding arrived",
            "camera": (
                "CAMERA: Medium-wide or symbolic composition. Opening out. "
                "Light entering the frame. The same visual world as image 1, "
                "but transformed. Broader perspective. "
                "The image will PAN LEFT during display."
            ),
        },
    ],
    3: [
        {
            "role": "setup",
            "label": "SETUP",
            "emotional_register": "the human condition this verse addresses",
            "camera": (
                "CAMERA: Close-up. Personal. A moment of being stuck or searching. "
                "Shallow depth of field. The subject is in their world before the teaching. "
                "The image will ZOOM IN during display."
            ),
        },
        {
            "role": "teaching",
            "label": "TEACHING",
            "emotional_register": "the insight breaking through, something shifting",
            "camera": (
                "CAMERA: Medium shot. Revelation. The frame opens wider than image 1. "
                "Dynamic lighting, something changing in the scene. "
                "The image will PAN LEFT during display."
            ),
        },
        {
            "role": "landing",
            "label": "LANDING",
            "emotional_register": "the transformed understanding, calm, breadth",
            "camera": (
                "CAMERA: Wide or symbolic. Calm. Breath. The world after the insight. "
                "Deep depth of field, expansive. The tension from image 1 has resolved. "
                "The image will ZOOM OUT during display."
            ),
        },
    ],
    4: [
        {
            "role": "ground",
            "label": "GROUND",
            "emotional_register": "where we start, the ordinary human situation",
            "camera": (
                "CAMERA: Eye-level medium. Grounded. Real. "
                "Familiar setting, relatable moment. "
                "The image will ZOOM IN during display."
            ),
        },
        {
            "role": "challenge",
            "label": "CHALLENGE",
            "emotional_register": "the obstacle, the misunderstanding, tension rising",
            "camera": (
                "CAMERA: Slightly lower angle. Tension in the composition. "
                "Shadows deepening, contrast increasing. "
                "The image will PAN LEFT during display."
            ),
        },
        {
            "role": "turning_point",
            "label": "TURNING POINT",
            "emotional_register": "the verse's insight breaking through",
            "camera": (
                "CAMERA: Dynamic angle or close-up on a transformative detail. "
                "Light breaking through. The moment of shift. "
                "The image will ZOOM OUT during display."
            ),
        },
        {
            "role": "new_seeing",
            "label": "NEW SEEING",
            "emotional_register": "the world after understanding",
            "camera": (
                "CAMERA: Wide. Breath. Light. Resolution. "
                "The same world as image 1, seen with new eyes. Expansive, peaceful. "
                "The image will PAN RIGHT during display."
            ),
        },
    ],
}


def _generate_english_image_prompts(
    props: dict,
    image_count: int,
    style_text: str,
    color_dir: str,
    dynamic_visuals: dict | None = None,
    reel_continuity: str = "",
) -> list[dict]:
    """
    Generate image prompts for the English slide's multi-image sequence.

    Each prompt is tied to specific sentences the viewer will be reading,
    and follows a visual arc (setup -> teaching -> resolution) so the images
    feel like consecutive shots from the same scene in a film.
    """
    chapter = props.get("chapter", 1)
    verse = props.get("verse", 1)
    overall_summary = props.get("overallSummary", "")
    verse_meaning = _get_verse_meaning(props)

    arc = ENGLISH_VISUAL_ARC.get(image_count, ENGLISH_VISUAL_ARC[3])
    if image_count not in ENGLISH_VISUAL_ARC:
        arc = arc[:image_count]

    text_segments = _split_summary_for_images(overall_summary, image_count)

    # Use dynamic visuals from Gemini if available
    dyn_english = []
    if dynamic_visuals:
        dyn_english = dynamic_visuals.get("english_visuals", [])

    continuity_block = (
        f"VISUAL CONTINUITY (CRITICAL):\n"
        f"This is part of a {image_count}-image visual sequence for the English teaching slide.\n"
        f"All images in this sequence MUST share:\n"
        f"  Same color palette: {color_dir}\n"
        f"  Same artistic style: {style_text}\n"
        f"  Same visual world (if image 1 shows a battlefield at dusk, image 2 shows the same battlefield)\n"
        f"  Same level of abstraction (don't jump from photorealistic to symbolic)\n"
        f"  Same character if one appears (consistent appearance, different pose/moment)\n"
        f"The images should feel like consecutive shots from the same scene in a film, "
        f"NOT like unrelated paintings."
    )

    prompts = []
    for i, arc_position in enumerate(arc):
        segment_text = text_segments[i] if i < len(text_segments) else text_segments[-1]

        # Use dynamic visual if available for this position
        visual_direction = ""
        if i < len(dyn_english) and dyn_english[i]:
            visual_direction = (
                f"Specific visual direction (from verse analysis):\n"
                f"{dyn_english[i]}\n\n"
            )
        else:
            # Fall back to meaning-based metaphor
            metaphor = _build_visual_metaphor(
                segment_text, f"English segment {i+1}",
                props.get("speaker", "Sri Krishna"), chapter
            )
            visual_direction = f"Visual concept: {metaphor}\n\n"

        prompt_text = (
            f"ROLE: {arc_position['label']} (image {i+1} of {image_count})\n"
            f"EMOTION: {arc_position['emotional_register']}\n\n"
            f"{arc_position['camera']}\n\n"
            f"While this image is showing, the viewer will be reading:\n"
            f"\"{segment_text}\"\n"
            f"The image must emotionally amplify these words.\n\n"
            f"The verse's core meaning: \"{verse_meaning[:300]}\"\n\n"
            f"{visual_direction}"
            f"{continuity_block}\n\n"
            f"Text will be overlaid, so the image needs:\n"
            f"  Dark/moody atmospheric quality in the upper 40% for text\n"
            f"  Dark bottom 25% for caption overlay\n"
            f"  Subject works even partially obscured by text\n\n"
            f"Color palette: {color_dir}.\n"
            f"{BASE_STYLE} {style_text}"
        )

        if reel_continuity:
            prompt_text += f"\n\n{reel_continuity}"

        prompts.append({
            "slide": f"english_{i + 1}",
            "position": 0,  # will be set by caller
            "filename": f"english-{i + 1}-{chapter}-{verse}.png",
            "role": f"ENGLISH SLIDE {arc_position['label']} ({i+1}/{image_count})",
            "prompt": prompt_text,
        })

    return prompts


# ─── Dynamic visual generation via Gemini ─────────────────────────────────

def _generate_dynamic_visuals(props, page):
    """
    Generate verse-specific visual concepts via Gemini web chat (Playwright).

    Instead of keyword matching, this sends the actual verse content
    (hook, summary, stanzas, daily life example) to Gemini and gets back
    visual descriptions that are specific to THIS verse's meaning.

    Args:
        props: Enriched verse props dict
        page: Playwright page with active Gemini session

    Returns dict with:
        hook_emotion: str
        hook_visuals: list[str]
        stanza_visuals: list[str]   (one per stanza)
        daily_life_visual: str | None
    Or None on failure.
    """
    chapter = props.get("chapter", "?")
    verse = props.get("verse", "?")
    speaker = props.get("speaker", "Sri Krishna")
    theme = props.get("theme", "saffron")
    yoga_path = props.get("yogaPath", "")

    # Gather the actual content
    hook = props.get("hookQuestion", "") or props.get("hookShort", "")
    summary = props.get("overallSummary", "")
    takeaway = props.get("takeaway", "")
    daily_life = props.get("dailyLifeExample", "")
    apply_today = props.get("applyToday", "")
    punchline = props.get("punchline", "")

    stanza_texts = []
    for s in props.get("stanzas", []):
        label = s.get("label", "Verse")
        sanskrit = " ".join(s.get("sanskritLines", []))
        english = s.get("simplifiedEnglish", "")
        stanza_texts.append(f"{label}: {sanskrit[:80]}... | {english}")

    stanza_block = "\n".join(f"  Stanza {i+1}: {t}" for i, t in enumerate(stanza_texts))
    if not stanza_block:
        stanza_block = "  (single verse, no stanza breakdown)"

    num_stanzas = max(1, len(props.get("stanzas", [{"id": "s1"}])))

    # Determine how many english-slide images we need
    eng_count = compute_english_image_count(summary)
    eng_segments = _split_summary_for_images(summary, eng_count) if eng_count > 1 else []
    eng_visuals_schema = ""
    if eng_count > 1:
        eng_entries = ',\n    '.join(
            f'"For segment {i+1} (\"{seg[:60]}...\"): A specific visual that emotionally amplifies these words (2-3 sentences)"'
            for i, seg in enumerate(eng_segments)
        )
        eng_visuals_schema = f',\n  "english_visuals": [\n    {eng_entries}\n  ]'

    llm_prompt = f"""You are the art director for @GitaIRL, an Instagram channel that makes Bhagavad Gita verses relatable to modern life. You are creating image directions for Bhagavad Gita Chapter {chapter}, Verse {verse}.

Speaker: {speaker}
Theme: {theme}
Yoga path: {yoga_path}

HERE IS THE ACTUAL CONTENT THAT WILL APPEAR ON SCREEN:

Hook (first thing viewers read): "{hook}"
Summary (main explanation): "{summary}"
Punchline: "{punchline}"
Daily life example: "{daily_life}"
Apply today: "{apply_today}"
Takeaway: "{takeaway}"

Stanzas:
{stanza_block}

YOUR JOB: Generate specific, emotionally resonant visual concepts for each image that DIRECTLY connect to the actual text above. The images must feel like they BELONG with the words on screen.

RULES:
- Be SPECIFIC. Not "person meditating" but "exhausted runner sitting on a park bench at dawn, shoes untied, staring at the sky with relief."
- The hook image must stop someone mid-scroll. Think emotional gut punch, not pretty illustration.
- Stanza visuals should literally depict what the verse says. If it talks about fire, show fire. If it talks about the soul being indestructible, show something indestructible.
- Daily life visual must feel like a still from a modern film, not a stock photo. Real situation, real emotion.
- English slide visuals: The summary text plays for 10-16 seconds with karaoke text. We need {eng_count} images that transition with crossfade. Each image should feel like a consecutive shot from the same scene, creating a visual arc: setup (tension) -> teaching (insight) -> landing (resolution).
- Each visual should feel like it was made for THIS verse, not any generic spiritual verse.
- Never describe text or UI elements in the image. Only describe the visual scene.

Return ONLY valid JSON (no markdown, no backticks):
{{
  "hook_emotion": "One vivid sentence describing the specific emotion this verse should hit the viewer with",
  "hook_visuals": [
    "Visual idea 1: A vivid, specific scene description (2-3 sentences)",
    "Visual idea 2: A different vivid scene (2-3 sentences)",
    "Visual idea 3: A third option (2-3 sentences)"
  ],
  "stanza_visuals": [
    "For stanza 1: A specific visual metaphor that represents what this stanza ACTUALLY says (2-3 sentences)"{"," if num_stanzas > 1 else ""}
    {"" if num_stanzas <= 1 else '"For stanza 2: Another specific visual (2-3 sentences)"'}
  ],
  "daily_life_visual": "A modern cinematic scene description that captures: {daily_life[:100]}... (2-3 sentences)"{eng_visuals_schema}
}}"""

    print(f"  [DYNAMIC] Sending prompt to Gemini web chat for verse-specific visuals...")
    try:
        from generate_images_gemini_web import send_text_and_get_response

        raw = send_text_and_get_response(page, llm_prompt, timeout_s=120)
        if not raw:
            print(f"  [WARN] No response from Gemini web chat")
            return None

        # Strip markdown code fences if present
        raw = _re.sub(r"^```(?:json)?\s*", "", raw, flags=_re.MULTILINE)
        raw = _re.sub(r"\s*```\s*$", "", raw, flags=_re.MULTILINE)

        # Try to extract JSON object from response
        json_match = _re.search(r'\{[^{}]*"hook_emotion".*\}', raw, _re.DOTALL)
        if json_match:
            raw = json_match.group()

        result = json.loads(raw)
        eng_vis_count = len(result.get('english_visuals', []))
        print(f"  [DYNAMIC] Got visuals: hook_emotion + {len(result.get('hook_visuals', []))} hook ideas + {len(result.get('stanza_visuals', []))} stanza visuals + {eng_vis_count} english visuals")
        return result

    except json.JSONDecodeError as e:
        print(f"  [WARN] Gemini returned invalid JSON: {e}")
        print(f"  [WARN] Raw response (first 300 chars): {raw[:300] if raw else '(empty)'}")
        return None
    except ImportError:
        print(f"  [WARN] playwright or generate_images_gemini_web not available")
        return None
    except Exception as e:
        print(f"  [WARN] Gemini web chat failed: {type(e).__name__}: {e}")
        traceback.print_exc()
        return None


# ─── Slide decision logic ────────────────────────────────────────────────
# The point: these functions DECIDE what slides are needed, not a fixed list.

def _needs_speaker_slide(props: dict) -> bool:
    """Does this verse benefit from a dedicated speaker image?"""
    speaker = props.get("speaker", "Sri Krishna")
    chapter = props.get("chapter", 1)

    # Chapter boundaries — new speaker or dramatic speaker moment
    if props.get("verse", 1) == 1:
        return True
    # Non-Krishna speakers are rare and worth highlighting
    if speaker != "Sri Krishna":
        return True
    # Vishwarupa chapter — always show the cosmic form
    if chapter == 11:
        return True
    # Multi-stanza (grouped verses) — more room, include speaker
    if len(props.get("stanzas", [])) > 1:
        return True
    return False


def _needs_context_slide(props: dict) -> bool:
    """Does this verse need a wide establishing shot of the world/setting?"""
    chapter = props.get("chapter", 1)
    stanzas = props.get("stanzas", [])

    # First verse of any chapter — always establish the setting
    if props.get("verse", 1) == 1:
        return True
    # Chapter 1 (pre-war) and 11 (cosmic vision) are intensely visual
    if chapter in (1, 11):
        return True
    # Multi-stanza specials have the runtime for it
    if len(stanzas) > 1:
        return True
    # Chapter transitions (first 3 verses of each chapter)
    verse_num = props.get("verse_number", props.get("verse", 99))
    if isinstance(verse_num, str):
        try:
            verse_num = int(verse_num.split(".")[-1]) if "." in str(verse_num) else 99
        except (ValueError, IndexError):
            verse_num = 99
    if verse_num <= 3:
        return True
    return False


def _get_chapter_setting(chapter: int, yoga_path: str) -> str:
    """Return a setting description based on chapter."""
    if chapter == 1:
        return (
            "The vast Kurukshetra battlefield at dawn. Two enormous armies stretching to the horizon. "
            "War elephants, chariots, thousands of banners. Dust rising. Conch shells about to sound. "
            "The moment before the greatest war in history begins."
        )
    if chapter <= 6:
        return (
            "The Kurukshetra battlefield frozen in time — both armies standing still, "
            "as if the universe has paused to listen to Krishna's teaching. "
            "Arjuna's chariot stands between the two armies. "
            "Golden light breaks through dust clouds like divine attention."
        )
    if chapter == 11:
        return (
            "The sky cracking open with impossible light. The entire cosmos visible — "
            "galaxies, suns, all of creation and destruction happening simultaneously. "
            "Warriors on both sides shielding their eyes. The ground trembling."
        )
    if chapter <= 15:
        return (
            "A transcendent version of the battlefield — the physical war fading into metaphor. "
            "The chariot floating above a symbolic landscape: "
            "a banyan tree with roots in heaven, three gunas swirling as colored light, "
            "the eternal soul as a tiny flame in vast darkness."
        )
    return (
        "The final moments of the teaching. Sun setting over Kurukshetra. "
        "The battlefield glows amber. Krishna and Arjuna silhouetted on the chariot, "
        "intimate and small against the vast canvas of sky."
    )


# ─── Main generator ──────────────────────────────────────────────────────

from iconography import negative_block as _icon_negative, speaker_must as _icon_must  # noqa: E402


def _apply_iconography(prompts: list, speaker: str, chapter: int) -> list:
    """Append the NEGATIVE iconography block to every prompt and record the rules on the entry."""
    neg = _icon_negative(speaker, chapter)
    must = _icon_must(speaker, chapter)
    for p in prompts:
        if "ICONOGRAPHY (NEGATIVE" not in p.get("prompt", ""):
            p["prompt"] = p["prompt"].rstrip() + "\n\n" + neg
        p["negative"] = neg
        p["iconographyMust"] = must
    return prompts


def generate_prompts(props, dynamic_visuals=None, angle_slug: str | None = None):
    """
    Generate image prompts driven by the verse structure.
    Slide count is determined by the verse, not a template.

    If dynamic_visuals is provided (from Gemini text API), uses those
    verse-specific visual concepts instead of hardcoded keyword matching.
    """
    speaker = props.get("speaker", "Sri Krishna")
    chapter = props.get("chapter", 1)
    verse = props.get("verse", 1)
    theme = props.get("theme", "saffron")
    yoga_path = props.get("yogaPath", "")
    chapter_name = props.get("chapterNameEnglish", "")
    stanzas = props.get("stanzas", [])
    verse_meaning = _get_verse_meaning(props)
    color_dir = THEME_COLOR_DIRECTION.get(theme, THEME_COLOR_DIRECTION["saffron"])

    prompts = []
    slide_num = 0

    # Rotate visual style daily for variety
    day_seed = int(date.today().strftime('%Y%m%d'))  # deterministic (str hash is salted per process)
    style_name, style_text = _select_visual_style(day_seed)
    # L1 arm (HLD §4.5): when select_daily_strategy assigned a visual_style arm, it wins over the rotation.
    _arm = ((props.get("armAssignments") or {}).get("visual_style") or {}).get("arm")
    if _arm in VISUAL_STYLES:
        style_name, style_text = _arm, VISUAL_STYLES[_arm]
    speaker_desc = _get_speaker_desc(speaker, chapter, day_seed)

    def _style_block(is_modern=False):
        if is_modern:
            return f"Color palette: muted warm tones with one {color_dir.split(',')[0].strip()} accent.\n{BASE_STYLE}"
        return f"Color palette: {color_dir}.\n{BASE_STYLE} {style_text}"

    # Reel-level visual continuity — appended to EVERY prompt so all images
    # feel like frames from the same cinematic short film.
    reel_continuity = (
        f"REEL VISUAL CONTINUITY (CRITICAL):\n"
        f"This image is part of a cinematic reel. "
        f"ALL images in this reel MUST feel like frames from the same film:\n"
        f"  Same color palette throughout: {color_dir}\n"
        f"  Same artistic style: {style_text}\n"
        f"  Same visual world (if slide 1 is a battlefield at dusk, all slides share that world)\n"
        f"  Same level of abstraction (don't jump from photorealistic to symbolic)\n"
        f"  Consistent lighting direction and time of day across all frames\n"
        f"  If characters appear, they must look the same across slides\n"
        f"The reel tells a visual story: HOOK (tension) -> TEACHING (revelation) -> ACTION (resolve).\n"
        f"This image's place in that arc is described above."
    )

    # ── 1. HOOK — always first, always present ────────────────────────────
    # This is the scroll-stopper. The first frame viewers see.
    # It must be arresting, emotionally loaded, and connected to the verse.
    slide_num += 1

    # Use dynamic visuals from Gemini if available, else fall back to static
    if dynamic_visuals:
        hook_emotion = dynamic_visuals.get("hook_emotion", _infer_emotion(verse_meaning))
        dyn_hook_ideas = dynamic_visuals.get("hook_visuals", [])
        hook_visuals = " | ".join(dyn_hook_ideas[:4]) if dyn_hook_ideas else _suggest_hook_visuals(verse_meaning, speaker)
    else:
        hook_emotion = _infer_emotion(verse_meaning)
        hook_visuals = _suggest_hook_visuals(verse_meaning, speaker)

    # Include the actual on-screen text so Gemini Imagen knows what the image accompanies
    hook_text = props.get("hookQuestion", "") or props.get("hookShort", "")
    on_screen_context = ""
    if hook_text:
        on_screen_context = (
            f"THE TEXT ON THIS SLIDE: \"{hook_text}\"\n"
            f"The image must emotionally match and amplify these words.\n\n"
        )

    prompts.append({
        "slide": "hook",
        "position": slide_num,
        "filename": f"hook-{chapter}-{verse}.png",
        "role": "HOOK — SCROLL STOPPER",
        "prompt": (
            f"THE SINGLE MOST IMPORTANT IMAGE. This is the first frame of a 30-second reel. "
            f"It must make someone stop scrolling IMMEDIATELY.\n\n"
            f"{CAMERA_DIRECTION['hook']}\n\n"
            f"{on_screen_context}"
            f"The verse's core meaning: \"{verse_meaning[:400]}\"\n\n"
            f"Emotion to hit the viewer with: {hook_emotion}\n\n"
            f"The image should punch you in the gut — not pretty, not decorative, "
            f"but emotionally arresting. Think the opening frame of a Terrence Malick film "
            f"or a Salgado photograph. One clear subject, one clear feeling.\n\n"
            f"Text will be overlaid, so the image needs:\n"
            f"  - Dark/moody atmospheric quality (not bright or busy)\n"
            f"  - Breathing room in the upper half for large text\n"
            f"  - A subject that works even partially obscured\n"
            f"  - Strong silhouettes or high-contrast shapes that read at thumbnail size\n\n"
            f"Visual ideas (pick the one that hits hardest):\n{hook_visuals}\n\n"
            f"{_style_block()}\n\n"
            f"{reel_continuity}"
        ),
    })

    # ── 2. SPEAKER — only when the verse warrants it ──────────────────────
    if _needs_speaker_slide(props):
        slide_num += 1
        speaker_expression = {
            "Sri Krishna": "calm authority and divine certainty — he already knows the answer",
            "Arjuna": "deep inner conflict and searching — he is breaking apart but asking the right question",
            "Sanjaya": "awestruck gravity — he is witnessing cosmic events through divine sight",
            "Dhritarashtra": "anxious dread — a father who knows the answer but cannot bear to hear it",
        }.get(speaker, "weight and presence")

        prompts.append({
            "slide": "speaker",
            "position": slide_num,
            "filename": f"speaker-{chapter}-{verse}.png",
            "role": f"SPEAKER — {speaker.upper()}",
            "prompt": (
                f"{CAMERA_DIRECTION['speaker']}\n\n"
                f"Scene: {speaker_desc}.\n\n"
                f"Chapter {chapter} ({chapter_name}): {speaker} is about to speak about "
                f"{verse_meaning[:200]}.\n\n"
                f"Expression: {speaker_expression}.\n\n"
                f"This is a PORTRAIT of a person about to say something that will change everything. "
                f"Every detail of the crown, jewelry, fabric should feel real enough to touch.\n\n"
                f"{_style_block()}\n\n"
                f"{reel_continuity}"
            ),
        })

    # ── 3. CONTEXT/WORLD — only when setting matters ──────────────────────
    if _needs_context_slide(props):
        slide_num += 1
        setting = _get_chapter_setting(chapter, yoga_path)

        prompts.append({
            "slide": "context",
            "position": slide_num,
            "filename": f"context-{chapter}-{verse}.png",
            "role": "WORLD — ESTABLISHING THE SETTING",
            "prompt": (
                f"{CAMERA_DIRECTION['context']}\n\n"
                f"Scene: {setting}\n\n"
                f"Chapter {chapter}: {chapter_name} ({yoga_path}).\n\n"
                f"This shot answers: WHERE are we? It should feel cinematic — "
                f"like a crane shot in a Ridley Scott epic. Scale, atmosphere, awe.\n\n"
                f"{_style_block()}\n\n"
                f"{reel_continuity}"
            ),
        })

    # ── 4. STANZA IMAGES — one per stanza, driven by meaning ─────────────
    # Rotate camera direction per stanza to avoid visual monotony
    stanza_camera_keys = ["stanza", "stanza_wide", "stanza_abstract", "stanza_overhead"]

    for i, stanza in enumerate(stanzas):
        slide_num += 1
        stanza_meaning = stanza.get("simplifiedEnglish", "")
        if not stanza_meaning:
            translations = props.get("translations", {})
            stanza_meaning = next(iter(translations.values()), verse_meaning) if translations else verse_meaning

        stanza_sanskrit = " ".join(stanza.get("sanskritLines", []))
        stanza_label = stanza.get("label", f"Verse {i + 1}")

        # Use dynamic visuals from Gemini if available for this stanza
        dyn_stanza_visuals = dynamic_visuals.get("stanza_visuals", []) if dynamic_visuals else []
        if i < len(dyn_stanza_visuals) and dyn_stanza_visuals[i]:
            visual_metaphor = dyn_stanza_visuals[i]
        else:
            visual_metaphor = _build_visual_metaphor(stanza_meaning, stanza_label, speaker, chapter)

        # For multi-stanza reels, each stanza image should feel like the NEXT chapter
        # of a visual story, not a disconnected illustration
        continuity_note = ""
        if len(stanzas) > 1:
            if i == 0:
                continuity_note = (
                    "This is the FIRST of a multi-part teaching. "
                    "The image should open the visual story — set up the tension or question."
                )
            elif i == len(stanzas) - 1:
                continuity_note = (
                    "This is the FINAL stanza. The image should feel like resolution — "
                    "the answer, the release, the arrival."
                )
            else:
                continuity_note = (
                    "This is a MIDDLE stanza. The image should deepen the tension "
                    "or complicate the question — things aren't resolved yet."
                )

        # Rotate camera direction for visual variety
        cam_key = stanza_camera_keys[i % len(stanza_camera_keys)]
        cam_direction = CAMERA_DIRECTION.get(cam_key, CAMERA_DIRECTION["stanza"])

        # Include the actual text viewers will read over this image
        stanza_text_context = ""
        if stanza_meaning:
            stanza_text_context = (
                f"THE TEXT ON THIS SLIDE: \"{stanza_meaning[:300]}\"\n"
                f"The image must visually reinforce these exact words.\n\n"
            )

        prompts.append({
            "slide": f"stanza_{i + 1}",
            "position": slide_num,
            "filename": f"stanza-{i + 1}-{chapter}-{verse}.png",
            "role": f"TEACHING — {stanza_label.upper()}",
            "prompt": (
                f"{cam_direction}\n\n"
                f"This image must visually represent what the verse ACTUALLY SAYS.\n\n"
                f"{stanza_text_context}"
                f"Stanza: \"{stanza_label}\"\n"
                f"Sanskrit: {stanza_sanskrit[:120]}\n"
                f"Meaning: \"{stanza_meaning[:400]}\"\n\n"
                f"Visual concept: {visual_metaphor}\n\n"
                f"{continuity_note}\n\n"
                f"Rules:\n"
                f"  - Be LITERAL first, then poetic. Fire means fire. Ocean means ocean.\n"
                f"  - Text will be overlaid on the upper half and a caption bar at the bottom.\n"
                f"    Keep the image dark/moody in those zones — subject in the center.\n"
                f"  - Don't default to 'person meditating' or 'glowing temple' — "
                f"find the specific image inside THIS verse.\n\n"
                f"{_style_block()}\n\n"
                f"{reel_continuity}"
            ),
        })

    # ── 5. ENGLISH SLIDE IMAGES — visual storytelling for the teaching ─────
    # The English slide is 10-16+ seconds. Multiple images with crossfade
    # create a breathing visual rhythm that keeps viewers engaged.
    # Always generates at least 2 images for CyclingKenBurnsBackground.
    english_count = compute_english_image_count(props.get("overallSummary", ""))
    english_prompts = _generate_english_image_prompts(
        props, english_count, style_text, color_dir, dynamic_visuals, reel_continuity
    )
    for ep in english_prompts:
        slide_num += 1
        ep["position"] = slide_num
        prompts.append(ep)

    # ── 6. APPLY TODAY — closing action frame ─────────────────────────────
    # Dedicated image for the applyToday slide — moment of clarity before action.
    slide_num += 1
    apply_today = props.get("applyToday", "")
    apply_emphasis = props.get("applyTodayEmphasis", apply_today)

    prompts.append({
        "slide": "apply_today",
        "position": slide_num,
        "filename": f"apply-today-{chapter}-{verse}.png",
        "role": "APPLY TODAY — CLOSING ACTION",
        "prompt": (
            f"This is the FINAL frame of the reel. The viewer has just absorbed the teaching "
            f"and is now being asked to act.\n\n"
            f"THE TEXT ON THIS SLIDE: \"{apply_emphasis}\"\n"
            f"The image must feel like a moment of clarity, the instant before action.\n\n"
            f"The verse's core meaning: \"{verse_meaning[:300]}\"\n\n"
            f"Visual direction: warm, hopeful, centered. A single subject in a moment of "
            f"resolve or awakening. Think the last shot before the credits, not dramatic, "
            f"but quietly powerful. Light breaking through, a figure facing forward, "
            f"an open door, a hand reaching out.\n\n"
            f"Text will be overlaid (large bold text in lower half, muted context above). "
            f"Keep upper 40% atmospheric and dark enough for text.\n\n"
            f"{_style_block()}\n\n"
            f"{reel_continuity}"
        ),
    })

    # ── 7. DAILY LIFE — modern scene for the DailyLifeSlide ────────────────
    if props.get("dailyLifeExample"):
        slide_num += 1
        daily_life = props["dailyLifeExample"][:300]

        # Use dynamic visual from Gemini if available
        dyn_daily = dynamic_visuals.get("daily_life_visual", "") if dynamic_visuals else ""
        daily_scene_direction = ""
        if dyn_daily:
            daily_scene_direction = (
                f"Specific scene direction (from verse content analysis):\n"
                f"{dyn_daily}\n\n"
            )

        prompts.append({
            "slide": "daily_life",
            "position": slide_num,
            "filename": f"daily-life-{chapter}-{verse}.png",
            "role": "DAILY LIFE — MODERN CONNECTION",
            "prompt": (
                f"{CAMERA_DIRECTION['daily_life']}\n\n"
                f"THE TEXT ON THIS SLIDE: \"{daily_life}\"\n"
                f"The image must feel like a visual companion to these exact words.\n\n"
                f"{daily_scene_direction}"
                f"Cinematic modern-life scene representing:\n"
                f"\"{daily_life}\"\n\n"
                f"NOT classical Indian art. Modern cinematic photography feel.\n"
                f"The scene should feel specific and real, like a still from a film.\n"
                f"The TEXT is the hero, not the image. Keep it moody and uncluttered.\n\n"
                f"{_style_block()}\n\n"
                f"{reel_continuity}"
            ),
        })

    # ── 7. ARC — only if structuralArc exists ─────────────────────────────
    if props.get("structuralArc"):
        slide_num += 1
        arc = props["structuralArc"]
        arc_summary = " → ".join(
            f"{m['label']}: {m['text']}" for m in arc.get("movements", [])
        )

        prompts.append({
            "slide": "arc",
            "position": slide_num,
            "filename": f"arc-{chapter}-{verse}.png",
            "role": "RESOLUTION — THE BIG PICTURE",
            "prompt": (
                f"Wide aerial or panoramic. The camera pulling OUT to reveal the bigger truth.\n\n"
                f"The arc of this teaching:\n{arc_summary}\n\n"
                f"This is the FINAL image before the outro. It should feel like the last shot "
                f"of an epic film — scale, silence, understanding. The journey from "
                f"'{arc['movements'][0]['label']}' to '{arc['movements'][-1]['label']}' "
                f"resolved in a single frame.\n\n"
                f"Think aerial battlefield at golden hour, or the cosmos seen from outside, "
                f"or a symbolic landscape that encodes the whole teaching.\n\n"
                f"{_style_block()}\n\n"
                f"{reel_continuity}"
            ),
        })

    # Per-angle filenames: every angle used to write hook-{ch}-{vs}.png into one shared images/ dir, and the
    # image generator skips existing files, so angles 2..N silently reused angle 1's pictures.
    slug = angle_slug or props.get("angleSlug")
    if slug:
        for p in prompts:
            p["filename"] = f"{slug}-{p['filename']}"

    return prompts


# ─── Output formatting ───────────────────────────────────────────────────

def format_as_markdown(prompts: list[dict], props: dict) -> str:
    chapter = props.get("chapter", "?")
    verse = props.get("verse", "?")
    chapter_name = props.get("chapterNameEnglish", "")

    lines = [
        f"# Image Prompts — BG {chapter}.{verse}",
        f"**{chapter_name}** · {props.get('yogaPath', '')} · {date.today().isoformat()}",
        f"**Speaker:** {props.get('speaker', '')}",
        f"**Theme:** {props.get('theme', 'saffron')}",
        f"**Total images:** {len(prompts)}",
        "",
        "---",
        "",
        "> Copy each prompt into Gemini Imagen. Generate at **1080x1920** (portrait 9:16).",
        "> Save with the suggested filename to `library/generated/`.",
        "> Then update `imageSet` in `output/latest_gita_verse.json`.",
        "",
    ]

    for p in prompts:
        lines.append(f"## Slide {p['position']}. {p['role']}")
        lines.append(f"**Filename:** `{p['filename']}`")
        lines.append("")
        lines.append("```")
        lines.append(p["prompt"])
        lines.append("```")
        lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("### imageSet update")
    lines.append("```json")
    filenames = [f"library/generated/{p['filename']}" for p in prompts]
    lines.append(f'"imageSet": {json.dumps(filenames, indent=2)}')
    lines.append("```")

    return "\n".join(lines)


def main():
    from output_paths import (
        verse_dir as _verse_dir, list_angles as _list_angles,
        current_verse as _current_verse, legacy_date_dir,
    )

    parser = argparse.ArgumentParser(description="Generate image prompts for Gita reel")
    parser.add_argument("--props", help="Path to props JSON (default: latest)")
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    parser.add_argument("--dynamic", action="store_true",
                        help="Use Gemini text API for dynamic visuals (default: static keyword matching, faster)")
    parser.add_argument("--angles", type=str,
                        help="Comma-separated angle slugs to generate prompts for (e.g., career-professional,relationships)")
    # Legacy compat
    parser.add_argument("--versions", type=str,
                        help="(Legacy) Comma-separated version IDs")
    args = parser.parse_args()

    # Resolve chapter/verse and output dir
    ch, vs = args.chapter, args.verse
    if ch is None or vs is None:
        cv = _current_verse()
        if cv:
            ch, vs = cv

    if ch is not None and vs is not None:
        out_dir = _verse_dir(ch, vs)
    else:
        today_str = date.today().strftime("%Y-%m-%d")
        out_dir = legacy_date_dir(today_str)

    # Determine which angles/versions to process
    if args.angles:
        angle_ids = [a.strip() for a in args.angles.split(",")]
        print(f"[PROMPTS] Generating for selected angles: {', '.join(angle_ids)}\n")
        version_ids = angle_ids  # reuse loop variable
    elif args.versions:
        version_ids = [v.strip() for v in args.versions.split(",")]
        print(f"[PROMPTS] Generating for selected versions: {', '.join(version_ids)}\n")
    elif ch is not None and vs is not None:
        # Auto-detect angles from subdirectories
        angles = _list_angles(ch, vs)
        if angles:
            version_ids = angles
            print(f"[PROMPTS] Auto-detected angles: {', '.join(angles)}\n")
        else:
            version_ids = [None]
            print(f"[PROMPTS] No angles found, using single version mode\n")
    else:
        version_ids = [None]
        print(f"[PROMPTS] Generating for single version (legacy mode)\n")

    today_dir = out_dir  # compat alias for rest of function

    day_seed = int(date.today().strftime('%Y%m%d'))  # deterministic (str hash is salted per process)
    style_name, _ = _select_visual_style(day_seed)
    tradition = _select_krishna_tradition(day_seed)
    print(f"  Visual style: {style_name} (rotates daily)")
    print(f"  Krishna tradition: {tradition['label']} (rotates daily)")

    # Generate dynamic visuals via Gemini web chat (opt-in with --dynamic)
    # Only do this once, reuse for all versions
    dynamic_visuals = None
    if args.dynamic:
        try:
            from playwright.sync_api import sync_playwright
            from generate_images_gemini_web import create_gemini_session

            print(f"  [DYNAMIC] Launching browser for Gemini web chat...")
            with sync_playwright() as pw:
                browser, page = create_gemini_session(pw)
                try:
                    # Load first version for dynamic visuals generation
                    if version_ids[0] is None:
                        props_path = args.props or str(LATEST_JSON)
                    else:
                        props_path = today_dir / f"gita_verse_{version_ids[0]}.json"

                    with open(props_path) as f:
                        props_sample = json.load(f)

                    dynamic_visuals = _generate_dynamic_visuals(props_sample, page)
                finally:
                    browser.close()

            if dynamic_visuals:
                print(f"  Mode: DYNAMIC (verse-specific visuals from Gemini)")
            else:
                print(f"  Mode: STATIC fallback (Gemini call failed)")
        except ImportError:
            print(f"  Mode: STATIC (playwright not installed)")
        except RuntimeError as e:
            print(f"  Mode: STATIC fallback (browser launch failed: {e})")
    else:
        print(f"  Mode: STATIC (default, use --dynamic for Gemini-generated visuals)")

    # Process each version/angle
    for version_id in version_ids:
        if version_id is None:
            # Legacy single-version mode
            props_path = args.props or str(LATEST_JSON)
            suffix = ""
            print(f"\nProcessing single version from {props_path}")
        elif (today_dir / version_id / "gita_verse.json").exists():
            # New angle-based layout
            props_path = today_dir / version_id / "gita_verse.json"
            suffix = f"-{version_id}"
            print(f"\nProcessing angle {version_id} from {props_path}")
        else:
            # Legacy version-numbered file
            props_path = today_dir / f"gita_verse_{version_id}.json"
            suffix = f"-{version_id}"
            print(f"\nProcessing {version_id} from {props_path}")

        if not Path(props_path).exists():
            print(f"  [ERROR] Props file not found: {props_path}")
            print(f"  Skipping {version_id or 'single version'}")
            continue

        with open(props_path) as f:
            props = json.load(f)

        chapter = props.get("chapter", "?")
        verse = props.get("verse", "?")
        print(f"  Verse: BG {chapter}.{verse}")

        prompts = generate_prompts(props, dynamic_visuals=dynamic_visuals, angle_slug=version_id)

        # FIX (ARCHITECTURE audit B8): the visual style and Krishna tradition were chosen above and
        # printed, but never written anywhere structured — only the log line knew them, so no later
        # analysis could ever attribute a reel's performance to its visual style. Record them on the
        # angle JSON (same object the post manifest reads) so they survive into post-manifest.json.
        if version_id is not None and (today_dir / version_id / "gita_verse.json").exists():
            _arm = ((props.get("armAssignments") or {}).get("visual_style") or {}).get("arm")
            props["_visualStyle"] = _arm if _arm in VISUAL_STYLES else style_name
            props["_krishnaTradition"] = tradition.get("label", tradition) if isinstance(tradition, dict) else tradition
            with open(today_dir / version_id / "gita_verse.json", "w") as f:
                json.dump(props, f, ensure_ascii=False, indent=2)

        # Show what was decided
        print(f"  Slides: {len(prompts)}")
        for p in prompts:
            print(f"    {p['position']}. {p['role']:40s} → {p['filename']}")

        # Write outputs
        today_dir.mkdir(parents=True, exist_ok=True)

        md_path = today_dir / f"image-prompts{suffix}.md"
        with open(md_path, "w") as f:
            f.write(format_as_markdown(prompts, props))
        print(f"  ✓ Written: {md_path}")

        json_path = today_dir / f"image-prompts{suffix}.json"
        with open(json_path, "w") as f:
            json.dump(prompts, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"  ✓ Written: {json_path}")

    print(f"\n{'=' * 70}")
    print(f"PROMPTS GENERATED")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
