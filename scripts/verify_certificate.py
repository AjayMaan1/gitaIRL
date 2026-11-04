#!/usr/bin/env python3
"""
Verify the QA certificate for an angle before render / upload.

Exit 0 = certificate present, schema-valid, no failed checks, and the rendered
text fields hash to the certified value. Exit 1 otherwise (render/upload must abort).

Usage:
    python3 scripts/verify_certificate.py --chapter 2 --verse 47 --angle psychology
    python3 scripts/verify_certificate.py --dir output/2/47/psychology
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fidelity import verify_certificate, enforcing  # noqa: E402
from output_paths import angle_dir  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--angle", type=str)
    ap.add_argument("--dir", type=str, help="Angle directory (alternative to chapter/verse/angle)")
    args = ap.parse_args()
    if args.dir:
        adir = Path(args.dir)
    elif args.chapter and args.verse and args.angle:
        adir = angle_dir(args.chapter, args.verse, args.angle)
    else:
        print("[CERT] need --dir or --chapter/--verse/--angle", file=sys.stderr)
        return 2
    ok, msg = verify_certificate(adir)
    tag = "OK" if ok else "FAIL"
    print(f"[CERT {tag}] {adir.name}: {msg}")
    if ok:
        return 0
    if not enforcing():
        print("[CERT] FIDELITY_MODE=shadow: not blocking")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
