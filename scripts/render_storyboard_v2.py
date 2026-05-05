#!/usr/bin/env python3
"""
Render storyboard reel with dynamic per-panel timing.
Pillow burns text (English + optional Sanskrit), ffmpeg handles zoom + transitions.
"""

import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1080, 1920
FPS = 30
FADE_DURATION = 0.8

# Colors (matching Remotion BG 2.3 style)
GOLD = (212, 175, 55)       # #D4AF37
GOLD_MUTED = (229, 192, 123)  # #E5C07B (sanskrit)
WHITE = (255, 255, 255)

# Fonts
HEADING_FONT_PATHS = [
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/System/Library/Fonts/Supplemental/Baskerville.ttc",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
]
ENGLISH_FONT_PATHS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/SFNS.ttf",
]
SANSKRIT_FONT_PATHS = [
    "/System/Library/Fonts/Kohinoor.ttc",
    "/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc",
    "/System/Library/Fonts/Supplemental/DevanagariMT.ttc",
]

# Sequence: (panel_file, english_text, duration, sanskrit_text_or_None, is_title)
SEQUENCE = [
    # TITLE CARD
    ("panel-1-the-battlefield.png",
     "Arjuna's Despair",
     4,
     None,
     True),  # Title slide

    # ACT 1: THE SETUP
    ("panel-2-arjuna-on-his-chariot.png",
     "Arjuna, the greatest archer alive,\nstands in his chariot.\nHis best friend Krishna\nholds the reins.",
     4,
     None,
     False),

    # ACT 2: THE PEOPLE HE CAN'T FIGHT (2.4)
    ("panel-3-he-sees-bhishma.png",
     "Across the field, he sees someone.\nBhishma. His grandfather.",
     3,
     None,
     False),

    ("panel-7-memory-of-bhishma.png",
     "The man who held him as a child.\nWho told him stories at sunset.",
     5,
     None,
     False),

    ("panel-4-he-sees-drona.png",
     "Next to Bhishma stands Drona.\nHis teacher.",
     3,
     None,
     False),

    ("panel-8-learning-from-drona.png",
     "The man who put a bow\nin his hands for the first time.\nWho taught him everything\nhe knows.",
     4,
     None,
     False),

    # ACT 3: THE SPIRAL (2.4 - 2.8)
    ("panel-6-arjunas-question.png",
     "How can I shoot arrows at them?\nThese are people I should be\nbowing to. Not fighting.",
     5,
     "\u0915\u0925\u0902 \u092d\u0940\u0937\u094d\u092e\u092e\u0939\u0902 \u0938\u0919\u094d\u0916\u094d\u092f\u0947 \u0926\u094d\u0930\u094b\u0923\u0902 \u091a \u092e\u0927\u0941\u0938\u0942\u0926\u0928 |\n\u0907\u0937\u0941\u092d\u093f\u0903 \u092a\u094d\u0930\u0924\u093f\u092f\u094b\u0924\u094d\u0938\u094d\u092f\u093e\u092e\u093f \u092a\u0942\u091c\u093e\u0930\u094d\u0939\u093e\u0935\u0930\u093f\u0938\u0942\u0926\u0928 ||2.4||",
     False),

    ("panel-10-blood-stained-feast.png",
     "Even if I won,\nwhat would victory taste like?\nEvery reward\nstained with their blood.",
     5,
     "\u0917\u0941\u0930\u0942\u0928\u0939\u0924\u094d\u0935\u093e \u0939\u093f \u092e\u0939\u093e\u0928\u0941\u092d\u093e\u0935\u093e\u0928\u094d\n\u0936\u094d\u0930\u0947\u092f\u094b \u092d\u094b\u0915\u094d\u0924\u0941\u0902 \u092d\u0948\u0915\u094d\u0937\u094d\u092f\u092e\u092a\u0940\u0939 \u0932\u094b\u0915\u0947 ||2.5||",
     False),

    ("panel-11-arjuna-collapsed.png",
     "I don't know what's right anymore.\nNothing can fix this grief.\nNot a kingdom. Not anything.",
     6,
     "\u0936\u093f\u0937\u094d\u092f\u0938\u094d\u0924\u0947\u2019\u0939\u0902 \u0936\u093e\u0927\u093f \u092e\u093e\u0902 \u0924\u094d\u0935\u093e\u0902 \u092a\u094d\u0930\u092a\u0928\u094d\u0928\u092e\u094d ||2.7||",
     False),

    # ACT 4: THE SILENCE AND THE SMILE (2.9 - 2.10)
    ("panel-12-bow-abandoned.png",
     "I will not fight.\nAnd then... silence.",
     5,
     "\u0928 \u092f\u094b\u0924\u094d\u0938\u094d\u092f \u0907\u0924\u093f \u0917\u094b\u0935\u093f\u0928\u094d\u0926\u092e\u0941\u0915\u094d\u0924\u094d\u0935\u093e\n\u0924\u0942\u0937\u094d\u0923\u0940\u0902 \u092c\u092d\u0942\u0935 \u0939 ||2.9||",
     False),

    ("panel-9-the-silence.png",
     "",
     4,
     None,
     False),

    ("panel-13-krishna-smiles.png",
     "And in that silence,\nbetween two armies,\nKrishna smiled.",
     7,
     "\u0924\u092e\u0941\u0935\u093e\u091a \u0939\u0943\u0937\u0940\u0915\u0947\u0936\u0903\n\u092a\u094d\u0930\u0939\u0938\u0928\u094d\u0928\u093f\u0935 \u092d\u093e\u0930\u0924 ||2.10||",
     False,
     100),  # y_offset: move text down to avoid face
]


def load_font(paths, size):
    for fp in paths:
        try:
            return ImageFont.truetype(fp, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def draw_centered_text(draw, text, y, font, fill, shadow_fill=None, shadow_offset=2):
    """Draw horizontally centered text with optional shadow."""
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    tx = (WIDTH - tw) // 2
    if shadow_fill:
        draw.text((tx + shadow_offset, y + shadow_offset), text, fill=shadow_fill, font=font)
    draw.text((tx, y), text, fill=fill, font=font)
    return bbox[3] - bbox[1]  # return text height


def burn_title(img_path: Path, subtitle: str, output_path: Path):
    """Burn Remotion-style golden title card: BHAGAVAD GITA / Chapter · Verses / line / subtitle."""
    img = Image.open(img_path).convert("RGBA")
    img = img.resize((WIDTH, HEIGHT), Image.LANCZOS)

    # Dark overlay for legibility (heavier than story panels)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 140))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)

    heading_font = load_font(HEADING_FONT_PATHS, 62)
    ref_font = load_font(HEADING_FONT_PATHS, 36)
    subtitle_font = load_font(HEADING_FONT_PATHS, 48)

    gold_fill = (*GOLD, 255)
    gold_shadow = (0, 0, 0, 150)

    # Calculate total block height to center vertically
    heading_h = 70
    ref_h = 50
    divider_h = 1
    subtitle_h = 60
    gap = 24
    total_h = heading_h + gap + ref_h + gap + divider_h + gap + subtitle_h
    start_y = (HEIGHT - total_h) // 2

    # 1. "BHAGAVAD GITA" — gold, uppercase, serif
    draw_centered_text(draw, "BHAGAVAD GITA", start_y, heading_font,
                       fill=gold_fill, shadow_fill=gold_shadow, shadow_offset=2)
    y = start_y + heading_h + gap

    # 2. "Chapter 2 · Verses 4\u201410"
    draw_centered_text(draw, "Chapter 2  \u00b7  Verses 4\u201410", y, ref_font,
                       fill=(*GOLD, 200), shadow_fill=gold_shadow, shadow_offset=1)
    y += ref_h + gap

    # 3. Golden separator line (centered, 500px wide)
    line_w = 500
    line_x = (WIDTH - line_w) // 2
    draw.line([(line_x, y), (line_x + line_w, y)], fill=gold_fill, width=1)
    y += divider_h + gap

    # 4. Subtitle — "Arjuna's Despair"
    draw_centered_text(draw, subtitle, y, subtitle_font,
                       fill=gold_fill, shadow_fill=gold_shadow, shadow_offset=2)

    img.convert("RGB").save(output_path, quality=95)


def burn_text(img_path: Path, english: str, output_path: Path, sanskrit: str = None, y_offset: int = 0):
    """Burn English text (+ optional Sanskrit) centered on lower half with gradient overlay."""
    img = Image.open(img_path).convert("RGBA")
    img = img.resize((WIDTH, HEIGHT), Image.LANCZOS)

    has_english = english and english.strip()
    has_sanskrit = sanskrit and sanskrit.strip()

    if not has_english and not has_sanskrit:
        img.convert("RGB").save(output_path, quality=95)
        return

    # Dark gradient on bottom half
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw_ov = ImageDraw.Draw(overlay)
    grad_start = int(HEIGHT * 0.45)
    for y in range(grad_start, HEIGHT):
        alpha = int(230 * ((y - grad_start) / (HEIGHT - grad_start)))
        draw_ov.line([(0, y), (WIDTH, y)], fill=(0, 0, 0, alpha))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    eng_font = load_font(ENGLISH_FONT_PATHS, 44)
    san_font = load_font(SANSKRIT_FONT_PATHS, 30)

    # Calculate total text block height
    eng_line_h = 58
    san_line_h = 42
    eng_lines = english.split("\n") if has_english else []
    san_lines = sanskrit.split("\n") if has_sanskrit else []

    total_h = len(eng_lines) * eng_line_h
    if has_sanskrit:
        total_h += len(san_lines) * san_line_h + 20  # gap between sanskrit and english

    # Center the text block in the lower portion of the screen
    # Place it centered between 55% and 92% of screen height
    zone_top = int(HEIGHT * 0.55)
    zone_bottom = int(HEIGHT * 0.92)
    zone_center = (zone_top + zone_bottom) // 2
    text_y = zone_center - total_h // 2 - 100 + y_offset

    # Draw Sanskrit first (golden, matching Remotion style)
    if has_sanskrit:
        san_fill = (*GOLD_MUTED, 220)
        san_shadow = (0, 0, 0, 180)
        for line in san_lines:
            draw_centered_text(draw, line, text_y, san_font,
                               fill=san_fill, shadow_fill=san_shadow, shadow_offset=1)
            text_y += san_line_h
        text_y += 20  # gap

    # Draw English (white, centered)
    if has_english:
        eng_fill = (255, 255, 255, 255)
        eng_shadow = (0, 0, 0, 200)
        for line in eng_lines:
            draw_centered_text(draw, line, text_y, eng_font,
                               fill=eng_fill, shadow_fill=eng_shadow, shadow_offset=2)
            text_y += eng_line_h

    img.convert("RGB").save(output_path, quality=95)


def render_clip(img: Path, out: Path, duration: float):
    """Image to video with slow Ken Burns zoom + fade."""
    zoom = (
        f"scale=8000:-1,"
        f"zoompan=z='min(zoom+0.0004,1.08)'"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={int(duration * FPS)}:s={WIDTH}x{HEIGHT}:fps={FPS},"
        f"fade=t=in:st=0:d={FADE_DURATION},"
        f"fade=t=out:st={duration - FADE_DURATION}:d={FADE_DURATION}"
    )
    cmd = [
        "ffmpeg", "-y", "-i", str(img),
        "-filter_complex", zoom,
        "-t", str(duration),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
        str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0


def concat_xfade(clips: list, durations: list, output: Path):
    """Concatenate with xfade transitions using per-clip durations."""
    inputs = []
    for c in clips:
        inputs.extend(["-i", str(c)])

    parts = []
    offset = durations[0] - FADE_DURATION
    parts.append(f"[0:v][1:v]xfade=transition=fade:duration={FADE_DURATION}:offset={offset}[v1]")

    for i in range(2, len(clips)):
        offset += durations[i - 1] - FADE_DURATION
        prev = f"v{i-1}"
        nxt = "out" if i == len(clips) - 1 else f"v{i}"
        parts.append(f"[{prev}][{i}:v]xfade=transition=fade:duration={FADE_DURATION}:offset={offset}[{nxt}]")

    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(parts),
        "-map", "[out]",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
        str(output),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"[ERROR] {r.stderr[-500:]}")
        return False
    return True


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    sb = Path(args.dir)
    out = Path(args.output) if args.output else sb / "arjunas-despair-reel.mp4"

    total_dur = sum(entry[2] for entry in SEQUENCE) - (len(SEQUENCE) - 1) * FADE_DURATION
    print(f"\n{'='*60}")
    print(f"  ARJUNA'S DESPAIR REEL (BG 2.4-2.10)")
    print(f"  {len(SEQUENCE)} panels, ~{total_dur:.0f}s total")
    print(f"  Output: {out}")
    print(f"{'='*60}\n")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        clips = []
        durations = []

        for idx, entry in enumerate(SEQUENCE, 1):
            filename, english, dur = entry[0], entry[1], entry[2]
            sanskrit = entry[3] if len(entry) > 3 else None
            is_title = entry[4] if len(entry) > 4 else False
            y_offset = entry[5] if len(entry) > 5 else 0

            img = sb / filename
            if not img.exists():
                print(f"  [SKIP] {filename} not found")
                continue

            text_img = tmp / f"text-{idx}.png"
            clip = tmp / f"clip-{idx}.mp4"

            tag = " [TITLE]" if is_title else (" +sanskrit" if sanskrit else "")
            print(f"  [{idx}/{len(SEQUENCE)}] {filename} ({dur}s{tag})")

            if is_title:
                burn_title(img, english, text_img)
            else:
                burn_text(img, english, text_img, sanskrit, y_offset=y_offset)

            ok = render_clip(text_img, clip, dur)
            if ok and clip.exists():
                clips.append(clip)
                durations.append(dur)
                print(f"    [OK]")
            else:
                print(f"    [FAIL]")

        if len(clips) < 2:
            print("[ERROR] Need at least 2 clips")
            sys.exit(1)

        print(f"\n  Joining {len(clips)} clips...")
        ok = concat_xfade(clips, durations, out)

    if ok and out.exists():
        mb = out.stat().st_size / (1024 * 1024)
        print(f"\n{'='*60}")
        print(f"  DONE: {out}")
        print(f"  Size: {mb:.1f} MB")
        print(f"  Duration: ~{total_dur:.0f}s")
        print(f"{'='*60}\n")
    else:
        print("[ERROR] Final render failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
