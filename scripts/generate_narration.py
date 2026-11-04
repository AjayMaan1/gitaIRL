#!/usr/bin/env python3
"""
Generate narration audio for a CERTIFIED angle (no persona, no Hinglish).

    python3 scripts/generate_narration.py --angle-dir output/2/47/psychology [--voice Orus] [--dry-run]

Pipeline: verify certificate -> build script (hook, credited literal translation, summary, apply)
-> validate (no first person outside the translation) -> Gemini TTS (via generate_tts_gemini)
-> Whisper transcript -> transcript_check (WER <= 0.10) -> record in certificate.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fidelity import verify_certificate, enforcing  # noqa: E402
from narration import build_narration_script, validate_narration_script, transcript_check  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--angle-dir", required=True)
    ap.add_argument("--voice", default="Orus")
    ap.add_argument("--dry-run", action="store_true", help="Print the script only")
    args = ap.parse_args()
    adir = Path(args.angle_dir)

    ok, msg = verify_certificate(adir)
    if not ok:
        print(f"[CERT FAIL] {msg}")
        if enforcing():
            return 1
    with open(adir / "gita_verse.json") as f:
        props = json.load(f)
    script = build_narration_script(props)
    problems = validate_narration_script(script["parts"])
    if problems:
        for p in problems:
            print(f"[SCRIPT FAIL] {p}")
        return 1
    (adir / "narration-script.txt").write_text(script["text"] + "\n")
    print(script["text"])
    if args.dry_run:
        return 0

    import generate_tts_gemini as tts  # noqa: E402
    api_key = tts.load_api_key() if hasattr(tts, "load_api_key") else None
    out = adir / "narration.wav"
    if not tts.generate_tts(script["text"], args.voice, out, api_key):
        print("[ERROR] TTS failed")
        return 1
    ts = tts.run_whisper(out, adir)
    if ts is None:
        print("[ERROR] transcript unavailable; audio cannot be certified")
        return 1
    ok, msg, wer = transcript_check(script["text"], ts.get("text", ""), dict(script["parts"]).get("translation"))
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
