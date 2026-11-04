#!/usr/bin/env python3
"""
Shared credential loader for everything that talks to the Graph API (publish + all collectors).

Default location is scripts/data/instagram_credentials.json for backward compatibility with the
old upload_instagram_reel.py, but HLD §10 recommends moving this outside the repo
(GITA_IG_CREDENTIALS_PATH=~/.config/gitairl/secrets.json, mode 600) before going live. This module
does not care where the file is, only that it is not world-readable when it holds a real token.
"""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from typing import Dict, Optional

DATA_DIR = Path(__file__).resolve().parent / "data"
CREDS_FILE = Path(os.environ.get("GITA_IG_CREDENTIALS_PATH", DATA_DIR / "instagram_credentials.json"))


def load_credentials(path: Optional[Path] = None) -> Optional[Dict[str, str]]:
    p = path or CREDS_FILE
    if not p.exists():
        return None
    creds = json.loads(p.read_text())
    if not creds.get("access_token") or not creds.get("instagram_account_id"):
        return None
    if os.name != "nt":
        mode = stat.S_IMODE(p.stat().st_mode)
        if mode & 0o077:
            print(f"[WARN] {p} is readable by group/other (mode {oct(mode)}); chmod 600 it.", file=sys.stderr)
    return creds
