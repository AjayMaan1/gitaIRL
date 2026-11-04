#!/usr/bin/env python3
"""
Generate TTS narration for a Gita reel via Gemini API + Whisper word timestamps.

Uses Gemini's TTS model to generate audio, then Whisper to extract word-level
timestamps for syncing text display with narration in the video.

Usage:
    python scripts/generate_tts_gemini.py --props output/2/4/scholar/gita_verse.json
    python scripts/generate_tts_gemini.py --props ... --voice Charon
    python scripts/generate_tts_gemini.py --text "Custom text" --output tts.wav
    python scripts/generate_tts_gemini.py --props ... --dry-run
    python scripts/generate_tts_gemini.py --list-voices
"""

import argparse
import json
import os
import sys
import wave
from pathlib import Path

# --- Config ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
TTS_MODEL = "gemini-2.5-flash-preview-tts"

# Gemini TTS voices — see https://ai.google.dev/gemini-api/docs/speech-generation
VOICES = [
    "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede",
    "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba",
    "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar",
    "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi",
    "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat",
]
DEFAULT_VOICE = "Orus"  # deep, warm male voice

sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None


def load_api_key():
    """Load GEMINI_API_KEY from .env file or environment."""
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        return key
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                return v.strip().strip('"').strip("'")
    return None


def build_narration_text(props: dict) -> str:
    """Build narration text from verse JSON (credited literal translation included, no persona)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from narration import build_narration_script, validate_narration_script
    script = build_narration_script(props)
    problems = validate_narration_script(script["parts"])
    if problems:
        raise SystemExit("[ERROR] narration script rejected: " + "; ".join(problems))
    return script["text"]


def generate_tts(text: str, voice: str, output_path: Path, api_key: str) -> bool:
    """Generate TTS audio via Gemini API and save as WAV."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    # Add style direction in the prompt
    prompt = (
        f"Read the following aloud. Speak in a warm, calm, storytelling voice. "
        f"Natural pace with pauses between paragraphs. No background music.\n\n"
        f"{text}"
    )

    print(f"  Calling Gemini TTS ({TTS_MODEL}, voice={voice})...")

    response = client.models.generate_content(
        model=TTS_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=voice,
                    )
                )
            ),
        )
    )

    # Extract audio data
    audio_data = response.candidates[0].content.parts[0].inline_data.data

    if not audio_data or len(audio_data) < 1000:
        print(f"  [ERROR] No audio data returned (got {len(audio_data) if audio_data else 0} bytes)")
        return False

    # Write PCM data as WAV (24kHz, mono, 16-bit)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(audio_data)

    fsize = output_path.stat().st_size
    duration = len(audio_data) / (24000 * 2)  # bytes / (sample_rate * bytes_per_sample)
    print(f"  [OK] Audio saved: {output_path} ({fsize:,} bytes, {duration:.1f}s)")
    return True


def run_whisper(audio_path: Path, output_dir: Path) -> dict | None:
    """Run Whisper on audio to get word-level timestamps."""
    print(f"\n[WHISPER] Transcribing for word timestamps...")

    import whisper

    model = whisper.load_model("base")
    result = model.transcribe(
        str(audio_path),
        word_timestamps=True,
        language="en",
    )

    # Extract word-level timestamps
    words = []
    for segment in result.get("segments", []):
        for word_info in segment.get("words", []):
            words.append({
                "word": word_info["word"].strip(),
                "start": round(word_info["start"], 3),
                "end": round(word_info["end"], 3),
            })

    timestamps = {
        "text": result.get("text", ""),
        "language": result.get("language", "en"),
        "duration": round(result["segments"][-1]["end"], 3) if result.get("segments") else 0,
        "segments": [
            {
                "id": seg["id"],
                "start": round(seg["start"], 3),
                "end": round(seg["end"], 3),
                "text": seg["text"].strip(),
            }
            for seg in result.get("segments", [])
        ],
        "words": words,
    }

    # Save timestamps JSON
    ts_path = output_dir / "tts-timestamps.json"
    with open(ts_path, "w") as f:
        json.dump(timestamps, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"  [OK] {len(words)} words, {len(timestamps['segments'])} segments")
    print(f"  [OK] Timestamps saved: {ts_path}")

    # Print a preview
    for seg in timestamps["segments"]:
        print(f"    [{seg['start']:.1f}s - {seg['end']:.1f}s] {seg['text']}")

    return timestamps


def main():
    parser = argparse.ArgumentParser(description="Generate TTS + word timestamps via Gemini API")
    parser.add_argument("--props", type=str, help="Path to gita_verse.json or render_props.json")
    parser.add_argument("--text", type=str, help="Override narration text directly")
    parser.add_argument("--voice", type=str, default=DEFAULT_VOICE, help=f"Gemini voice name (default: {DEFAULT_VOICE})")
    parser.add_argument("--output", type=str, help="Override output WAV path")
    parser.add_argument("--skip-whisper", action="store_true", help="Skip Whisper timestamp extraction")
    parser.add_argument("--dry-run", action="store_true", help="Show narration text only")
    parser.add_argument("--list-voices", action="store_true", help="List available voices")
    args = parser.parse_args()

    if args.list_voices:
        print("Available Gemini TTS voices:")
        for v in VOICES:
            marker = " (default)" if v == DEFAULT_VOICE else ""
            print(f"  {v}{marker}")
        return

    if not args.props and not args.text:
        parser.error("Provide --props (verse JSON) or --text (direct text)")

    # Build narration
    if args.text:
        narration = args.text
        output_dir = Path(".")
    else:
        props_path = Path(args.props)
        if not props_path.exists():
            print(f"[ERROR] File not found: {props_path}", file=sys.stderr)
            sys.exit(1)
        with open(props_path) as f:
            props = json.load(f)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from fidelity import verify_certificate, enforcing
        cert_ok, cert_msg = verify_certificate(props_path.parent)
        print(f"[CERT {'OK' if cert_ok else 'FAIL'}] {cert_msg}")
        if not cert_ok and enforcing() and not args.dry_run:
            print("[ERROR] Narration refused: angle is not certified by qa_content.py", file=sys.stderr)
            sys.exit(1)
        narration = build_narration_text(props)
        output_dir = props_path.parent

    output_path = Path(args.output) if args.output else output_dir / "tts.wav"

    verse_id = ""
    if args.props:
        with open(args.props) as f:
            p = json.load(f)
        verse_id = p.get("_id", "")

    print(f"\n{'=' * 60}")
    print(f"  GEMINI TTS + WHISPER SYNC")
    if verse_id:
        print(f"  Verse: {verse_id}")
    print(f"  Voice: {args.voice}")
    print(f"  Words: ~{len(narration.split())}")
    print(f"  Output: {output_path}")
    print(f"{'=' * 60}\n")

    print(f"[NARRATION]\n{narration}\n")

    if args.dry_run:
        return

    # Step 1: Load API key
    api_key = load_api_key()
    if not api_key:
        print("[ERROR] No GEMINI_API_KEY found in .env or environment", file=sys.stderr)
        sys.exit(1)

    # Step 2: Generate TTS
    print("[STEP 1] Generating TTS audio...")
    if not generate_tts(narration, args.voice, output_path, api_key):
        sys.exit(1)

    # Step 3: Whisper timestamps
    if not args.skip_whisper:
        print("[STEP 2] Extracting word timestamps with Whisper...")
        timestamps = run_whisper(output_path, output_dir)
        if timestamps:
            print(f"\n{'=' * 60}")
            print(f"  TTS: {output_path}")
            print(f"  Duration: {timestamps['duration']:.1f}s")
            print(f"  Timestamps: {output_dir / 'tts-timestamps.json'}")
            print(f"{'=' * 60}")
    else:
        print("\n  [SKIP] Whisper timestamps skipped (--skip-whisper)")

    print(f"\n  To attach to video:")
    print(f"  python scripts/attach_gita_audio.py --audio-file {output_path} --video <reel.mp4>")


if __name__ == "__main__":
    main()
