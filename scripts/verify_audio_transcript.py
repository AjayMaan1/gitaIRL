#!/usr/bin/env python3
"""
Diff rendered narration audio against the approved script.

    python3 scripts/verify_audio_transcript.py --angle-dir output/2/47/psychology --audio narration.wav
    python3 scripts/verify_audio_transcript.py --angle-dir output/2/47/psychology --transcript-json tts-timestamps.json

Exit 1 when WER > 0.10 or when meaning-critical words (negations, death words) differ.
Writes the result into qa-certificate.json -> checks.audio.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from narration import build_narration_script, transcript_check  # noqa: E402


def transcribe(audio: Path) -> str:
    import whisper  # type: ignore
    model = whisper.load_model("base")
    return model.transcribe(str(audio), language="en").get("text", "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--angle-dir", required=True)
    ap.add_argument("--audio")
    ap.add_argument("--transcript-json", help="Whisper output (tts-timestamps.json) instead of audio")
    ap.add_argument("--script-file", help="Use this script text instead of rebuilding from the angle JSON")
    args = ap.parse_args()
    adir = Path(args.angle_dir)
    with open(adir / "gita_verse.json") as f:
        props = json.load(f)
    built = build_narration_script(props)
    script = Path(args.script_file).read_text() if args.script_file else built["text"]
    translation_segment = dict(built["parts"]).get("translation")
    if args.transcript_json:
        with open(args.transcript_json) as f:
            transcript = json.load(f).get("text", "")
    elif args.audio:
        transcript = transcribe(Path(args.audio))
    else:
        print("need --audio or --transcript-json", file=sys.stderr)
        return 2
    ok, msg, wer = transcript_check(script, transcript, translation_segment)
    print(f"[AUDIO {'OK' if ok else 'FAIL'}] {msg}")
    cert = adir / "qa-certificate.json"
    if cert.exists():
        data = json.loads(cert.read_text())
        data.setdefault("checks", {})["audio"] = "pass" if ok else "fail"
        data["audioWER"] = round(wer, 3)
        cert.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
