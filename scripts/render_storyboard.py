#!/usr/bin/env python3
"""
Render a storyboard reel from panel images using Pillow + ffmpeg.
Pillow burns text onto images, ffmpeg handles zoom + transitions.
"""

import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


# Text for each panel (simple, for a 16-year-old)
PANEL_TEXT = {
    1: "Two armies. One battlefield.\nThe biggest war the world has ever seen\nis about to begin.",
    2: "Arjuna, the greatest archer alive,\nstands in his chariot.\nHis best friend Krishna\nholds the reins.",
    3: "Across the field, he sees Bhishma.\nHis grandfather.\nThe man who raised him\nas a child.",
    4: "Next to him stands Drona.\nHis teacher.\nThe man who taught him\neverything he knows.",
    5: "Arjuna looks down at his arrows.\nThe same skills his teacher gave him.\nNow meant to be used\nagainst that teacher.",
    6: "How can I fight them, Krishna?\nThese are people I should be\nbowing to, not fighting.",
}

PANEL_DURATION = 5
FADE_DURATION = 0.8
FPS = 30
WIDTH, HEIGHT = 1080, 1920


def burn_text_on_image(img_path: Path, text: str, output_path: Path):
    """Burn text onto the bottom portion of an image with a gradient overlay."""
    img = Image.open(img_path).convert("RGBA")
    img = img.resize((WIDTH, HEIGHT), Image.LANCZOS)

    # Create a dark gradient overlay on the bottom third
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw_overlay = ImageDraw.Draw(overlay)
    gradient_start = int(HEIGHT * 0.55)
    for y in range(gradient_start, HEIGHT):
        alpha = int(200 * ((y - gradient_start) / (HEIGHT - gradient_start)))
        draw_overlay.line([(0, y), (WIDTH, y)], fill=(0, 0, 0, alpha))

    img = Image.alpha_composite(img, overlay)

    # Draw text
    draw = ImageDraw.Draw(img)

    # Try to find a good font
    font_paths = [
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNSText.ttf",
        "/System/Library/Fonts/SFNS.ttf",
    ]

    font = None
    for fp in font_paths:
        try:
            font = ImageFont.truetype(fp, 44)
            break
        except (OSError, IOError):
            continue

    if font is None:
        font = ImageFont.load_default()

    # Calculate text position (centered, bottom quarter)
    lines = text.split("\n")
    line_height = 58
    total_text_height = len(lines) * line_height
    text_y = HEIGHT - int(HEIGHT * 0.12) - total_text_height

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        text_width = bbox[2] - bbox[0]
        text_x = (WIDTH - text_width) // 2

        # Shadow
        draw.text((text_x + 2, text_y + 2), line, fill=(0, 0, 0, 200), font=font)
        draw.text((text_x - 1, text_y + 3), line, fill=(0, 0, 0, 160), font=font)
        # Main text
        draw.text((text_x, text_y), line, fill=(255, 255, 255, 255), font=font)
        text_y += line_height

    # Convert back to RGB for saving
    final = img.convert("RGB")
    final.save(output_path, quality=95)
    return True


def render_panel_clip(panel_img: Path, output: Path, duration: float):
    """Render a single panel image as a video clip with slow zoom."""
    zoom_filter = (
        f"scale=8000:-1,"
        f"zoompan=z='min(zoom+0.0004,1.08)'"
        f":x='iw/2-(iw/zoom/2)'"
        f":y='ih/2-(ih/zoom/2)'"
        f":d={int(duration * FPS)}"
        f":s={WIDTH}x{HEIGHT}"
        f":fps={FPS},"
        f"fade=t=in:st=0:d={FADE_DURATION},"
        f"fade=t=out:st={duration - FADE_DURATION}:d={FADE_DURATION}"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", str(panel_img),
        "-filter_complex", zoom_filter,
        "-t", str(duration),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        str(output),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"    [WARN] ffmpeg: {result.stderr[-300:]}")
        return False
    return True


def concat_with_xfade(clips: list, output: Path, duration: float):
    """Concatenate clips with crossfade transitions."""
    if len(clips) == 1:
        subprocess.run(["cp", str(clips[0]), str(output)])
        return True

    inputs = []
    for c in clips:
        inputs.extend(["-i", str(c)])

    filter_parts = []
    offset = duration - FADE_DURATION

    # First pair
    filter_parts.append(
        f"[0:v][1:v]xfade=transition=fade:duration={FADE_DURATION}:offset={offset}[v1]"
    )
    current_offset = offset + duration - FADE_DURATION

    for i in range(2, len(clips)):
        prev = f"v{i-1}"
        nxt = "out" if i == len(clips) - 1 else f"v{i}"
        filter_parts.append(
            f"[{prev}][{i}:v]xfade=transition=fade:duration={FADE_DURATION}:offset={current_offset}[{nxt}]"
        )
        current_offset += duration - FADE_DURATION

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[out]",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        str(output),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ERROR] Concat: {result.stderr[-500:]}")
        return False
    return True


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Render storyboard reel")
    parser.add_argument("--dir", required=True, help="Storyboard directory")
    parser.add_argument("--output", help="Output path")
    parser.add_argument("--duration", type=float, default=PANEL_DURATION)
    args = parser.parse_args()

    sb_dir = Path(args.dir)
    out = Path(args.output) if args.output else sb_dir / "storyboard-reel.mp4"
    dur = args.duration

    panels = sorted(sb_dir.glob("panel-*.png"))
    if not panels:
        print("[ERROR] No panel images found")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  STORYBOARD REEL RENDERER")
    print(f"  {len(panels)} panels, {dur}s each")
    print(f"  Output: {out}")
    print(f"{'='*60}\n")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        clips = []

        for pf in panels:
            num = int(pf.name.split("-")[1])
            text = PANEL_TEXT.get(num, "")

            # Step 1: burn text onto image
            text_img = tmp / f"text-{num}.png"
            print(f"  [Panel {num}] Burning text...")
            burn_text_on_image(pf, text, text_img)

            # Step 2: render as video clip with zoom
            clip = tmp / f"clip-{num}.mp4"
            print(f"  [Panel {num}] Rendering clip with zoom...")
            ok = render_panel_clip(text_img, clip, dur)
            if ok and clip.exists():
                clips.append(clip)
                print(f"    [OK] clip-{num}.mp4")
            else:
                print(f"    [FAIL] Panel {num}")

        if not clips:
            print("[ERROR] No clips rendered")
            sys.exit(1)

        # Step 3: join with crossfade
        print(f"\n  Joining {len(clips)} clips with crossfade...")
        ok = concat_with_xfade(clips, out, dur)

    if ok and out.exists():
        mb = out.stat().st_size / (1024 * 1024)
        total = len(panels) * dur - (len(panels) - 1) * FADE_DURATION
        print(f"\n{'='*60}")
        print(f"  DONE: {out}")
        print(f"  Size: {mb:.1f} MB")
        print(f"  Duration: ~{total:.1f}s")
        print(f"{'='*60}\n")
    else:
        print("[ERROR] Final render failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
