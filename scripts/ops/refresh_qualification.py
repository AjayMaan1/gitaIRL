#!/usr/bin/env python3
"""
Nightly: re-run the reviewer qualification harness so gate roles never silently drift out of
qualification (HLD §9.3, fixes A5 — "gate roles aren't qualified for the real model" and guards
against a Class-1 prompt change reaching production without re-qualifying).

qualify_reviewers.py is idempotent and safe to run daily: it always re-measures every gate role
against the golden set and records the result keyed by the role's CURRENT prompt hash, so running
it when nothing changed just reconfirms the existing qualification. If ANY requested role fails,
this exits 1 so the timer shows a failed unit and the operator is alerted — gates are not
guess-and-continue.

    python3 scripts/ops/refresh_qualification.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent


def main() -> int:
    r = subprocess.run([sys.executable, str(SCRIPTS_DIR / "qualify_reviewers.py")], cwd=SCRIPTS_DIR.parent)
    if r.returncode != 0:
        print("[refresh_qualification] one or more gate roles FAILED qualification — "
              "publishing will hold (guard.gates_ready()) until this is fixed.", file=sys.stderr)
    else:
        print("[refresh_qualification] all gate roles qualified.")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
