#!/usr/bin/env python3
"""Legacy version-number helpers (output/YYYY-MM-DD/gita_verse_v{N}.json layout)."""
from __future__ import annotations

from pathlib import Path
from typing import List


def get_active_versions(folder: Path, fallback_max: int = 13) -> List[int]:
    """Version numbers that have a gita_verse_v{N}.json in `folder`, else 1..fallback_max."""
    folder = Path(folder)
    found: List[int] = []
    if folder.is_dir():
        for p in folder.glob("gita_verse_v*.json"):
            num = p.stem[len("gita_verse_v"):]
            if num.isdigit():
                found.append(int(num))
    return sorted(found) if found else list(range(1, fallback_max + 1))
