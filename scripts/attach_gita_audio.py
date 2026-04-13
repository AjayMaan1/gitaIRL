#!/usr/bin/env python3
from __future__ import annotations
"""
Attach Sanskrit chanting/recitation audio to the rendered Gita reel for YouTube.

Downloads audio from YouTube via yt-dlp, trims to match reel length,
and merges at low volume with fade in/out.

Usage:
    python scripts/attach_gita_audio.py                          # auto-match from library
    python scripts/attach_gita_audio.py --youtube-id dQw4w9WgXcQ # specific video
    python scripts/attach_gita_audio.py --audio-file path/to.mp3 # local audio file

Requires: yt-dlp, ffmpeg (both must be on PATH)

Output:
    output/YYYY-MM-DD/gita-english-ai-with-audio.mp4
    output/YYYY-MM-DD/gita-audio-meta.json
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"
AUDIO_LIBRARY = PROJECT_ROOT / "scripts" / "data" / "gita-audio-library.json"

AUDIO_VOLUME = 0.30  # 30% volume for background audio
FADE_DURATION = 3    # seconds fade in/out

# Remotion bundles ffmpeg — use it if system ffmpeg is missing
REMOTION_FFMPEG_DIR = PROJECT_ROOT / "remotion-template" / "node_modules" / "@remotion" / "compositor-darwin-arm64"
_ffmpeg_cmd = None
_ffprobe_cmd = None
_ffmpeg_env = None


def _find_ffmpeg():
    """Find ffmpeg binary — system install or Remotion bundle."""
    global _ffmpeg_cmd, _ffprobe_cmd, _ffmpeg_env

    # Try system ffmpeg first
    for cmd in ["ffmpeg", "ffprobe"]:
        try:
            subprocess.run([cmd, "--version"], capture_output=True, check=True)
        except FileNotFoundError:
            break
    else:
        _ffmpeg_cmd = "ffmpeg"
        _ffprobe_cmd = "ffprobe"
        _ffmpeg_env = None
        return

    # Fall back to Remotion's bundled ffmpeg
    remotion_ffmpeg = REMOTION_FFMPEG_DIR / "ffmpeg"
    remotion_ffprobe = REMOTION_FFMPEG_DIR / "ffprobe"
    if remotion_ffmpeg.exists():
        _ffmpeg_cmd = str(remotion_ffmpeg)
        _ffprobe_cmd = str(remotion_ffprobe) if remotion_ffprobe.exists() else str(remotion_ffmpeg)
        _ffmpeg_env = {**os.environ, "DYLD_LIBRARY_PATH": str(REMOTION_FFMPEG_DIR)}
        print(f"  [INFO] Using Remotion's bundled ffmpeg")
        return

    print(f"[ERROR] ffmpeg not found (system or Remotion bundle).", file=sys.stderr)
    sys.exit(1)


def check_dependencies():
    """Verify ffmpeg is available (system or bundled)."""
    _find_ffmpeg()
    # yt-dlp is only needed for YouTube downloads, not local audio files
    # So we don't require it here — check it only when needed


def get_video_duration(video_path: str) -> float:
    """Get duration of a video file in seconds."""
    result = subprocess.run(
        [_ffprobe_cmd, "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", video_path],
        capture_output=True, text=True, env=_ffmpeg_env
    )
    return float(result.stdout.strip())


def load_audio_library() -> dict:
    """Load the audio source library."""
    with open(AUDIO_LIBRARY) as f:
        return json.load(f)


def find_audio_source(chapter: int, verse: int, library: dict) -> dict | None:
    """Find the best audio source for a given verse."""
    verse_key = f"{chapter}.{verse}"

    # 1. Check verse-specific overrides
    if verse_key in library.get("verse_overrides", {}):
        source = library["verse_overrides"][verse_key]
        source["match_type"] = "verse_override"
        return source

    # 2. Check chapter playlists
    ch_key = str(chapter)
    if ch_key in library.get("chapter_playlists", {}):
        source = library["chapter_playlists"][ch_key]
        source["match_type"] = "chapter_playlist"
        return source

    # 3. No match — return None (caller decides fallback)
    return None


def download_audio(youtube_id: str, output_path: str) -> str:
    """Download audio from YouTube video using yt-dlp."""
    print(f"  Downloading audio from YouTube: {youtube_id}")
    audio_file = output_path + ".audio.m4a"

    subprocess.run([
        "yt-dlp",
        "-f", "bestaudio[ext=m4a]/bestaudio",
        "-o", audio_file,
        "--no-playlist",
        "--quiet",
        f"https://www.youtube.com/watch?v={youtube_id}"
    ], check=True)

    return audio_file


def merge_audio_video(video_path: str, audio_path: str, output_path: str,
                      video_duration: float) -> None:
    """Merge audio into video at low volume with fades."""
    print(f"  Merging audio at {int(AUDIO_VOLUME * 100)}% volume with {FADE_DURATION}s fades")

    # Build ffmpeg filter: trim audio to video length, apply volume with fade curves.
    # Use volume expressions instead of afade (Remotion's bundled ffmpeg lacks afade).
    # fade in: ramp from 0 to target over FADE_DURATION
    # fade out: ramp from target to 0 over FADE_DURATION at end
    fade_out_start = max(0, video_duration - FADE_DURATION)
    # volume expression: fade_in * fade_out * base_volume
    vol_expr = (
        f"min(t/{FADE_DURATION},1)"
        f"*if(gt(t,{fade_out_start}),max(0,({video_duration}-t)/{FADE_DURATION}),1)"
        f"*{AUDIO_VOLUME}"
    )

    # If video has no audio track, just use the background audio
    probe = subprocess.run(
        [_ffprobe_cmd, "-v", "quiet", "-select_streams", "a",
         "-show_entries", "stream=codec_type", "-of", "csv=p=0", video_path],
        capture_output=True, text=True, env=_ffmpeg_env
    )
    has_audio = bool(probe.stdout.strip())

    if has_audio:
        audio_filter = (
            f"[1:a]atrim=0:{video_duration},"
            f"volume='{vol_expr}':eval=frame[bg];"
            f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[out]"
        )
        cmd = [
            _ffmpeg_cmd, "-y",
            "-i", video_path,
            "-i", audio_path,
            "-filter_complex", audio_filter,
            "-map", "0:v", "-map", "[out]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            output_path
        ]
    else:
        # No existing audio — just add the background track
        simple_filter = (
            f"atrim=0:{video_duration},"
            f"volume='{vol_expr}':eval=frame"
        )
        cmd = [
            _ffmpeg_cmd, "-y",
            "-i", video_path,
            "-i", audio_path,
            "-af", simple_filter,
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            output_path
        ]

    result = subprocess.run(cmd, capture_output=True, env=_ffmpeg_env)
    if result.returncode != 0:
        print(f"  [ERROR] ffmpeg failed (exit {result.returncode}):", file=sys.stderr)
        print(result.stderr.decode(errors="replace")[-500:], file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Attach audio to Gita reel")
    parser.add_argument("--youtube-id", help="Specific YouTube video ID for audio")
    parser.add_argument("--audio-file", help="Local audio file to use instead of downloading")
    parser.add_argument("--video", help="Override video file path")
    args = parser.parse_args()

    check_dependencies()

    # Load today's verse props
    with open(LATEST_JSON) as f:
        props = json.load(f)

    chapter = props["chapter"]
    verse = props["verse"]
    # Use verse date from JSON, not today's date
    today_str = props.get("date", date.today().strftime("%Y-%m-%d"))
    today_dir = OUTPUT_DIR / today_str
    today_dir.mkdir(parents=True, exist_ok=True)

    # Find the rendered video
    video_path = args.video or str(today_dir / "gita-daily.mp4")
    if not os.path.exists(video_path):
        print(f"[ERROR] Video not found: {video_path}", file=sys.stderr)
        print(f"  Run Step 5 (Remotion render) first.", file=sys.stderr)
        sys.exit(1)

    video_duration = get_video_duration(video_path)
    print(f"[AUDIO] Attaching audio to BG {chapter}.{verse} reel ({video_duration:.1f}s)")

    video_stem = Path(video_path).stem
    output_path = str(today_dir / f"{video_stem}-with-audio.mp4")
    meta = {
        "chapter": chapter,
        "verse": verse,
        "date": today_str,
        "video_duration_sec": round(video_duration, 1),
        "audio_volume": AUDIO_VOLUME,
        "fade_duration_sec": FADE_DURATION,
    }

    # Determine audio source
    audio_path = None
    if args.audio_file:
        audio_path = args.audio_file
        meta["source"] = "local_file"
        meta["audio_file"] = args.audio_file
    elif args.youtube_id:
        audio_path = download_audio(args.youtube_id, str(today_dir / "audio"))
        meta["source"] = "youtube_override"
        meta["youtube_id"] = args.youtube_id
        meta["youtube_url"] = f"https://www.youtube.com/watch?v={args.youtube_id}"
    else:
        library = load_audio_library()
        source = find_audio_source(chapter, verse, library)
        if source and source.get("youtube_id"):
            audio_path = download_audio(source["youtube_id"], str(today_dir / "audio"))
            meta["source"] = source.get("match_type", "library")
            meta["youtube_id"] = source["youtube_id"]
            meta["title"] = source.get("title", "")
        else:
            print(f"  [WARN] No audio source found for BG {chapter}.{verse}")
            print(f"  Add entries to gita-audio-library.json or use --youtube-id")
            print(f"  Skipping audio attachment.")
            meta["source"] = "none"
            meta["skipped"] = True

    if audio_path and os.path.exists(audio_path):
        merge_audio_video(video_path, audio_path, output_path, video_duration)
        meta["output"] = output_path
        print(f"  Output: {output_path}")

        # Clean up temp audio file
        if audio_path.endswith(".audio.m4a"):
            os.remove(audio_path)
    elif not meta.get("skipped"):
        print(f"  [ERROR] Audio file not found: {audio_path}", file=sys.stderr)

    # Write metadata
    meta_path = today_dir / "gita-audio-meta.json"
    with open(meta_path, "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"  Metadata: {meta_path}")


if __name__ == "__main__":
    main()
