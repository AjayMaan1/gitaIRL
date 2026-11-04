#!/usr/bin/env python3
"""Write a 512x512 tileable monochrome noise PNG for FilmGrainOverlayTiled (remotion-template/public/grain-512.png)."""
from __future__ import annotations

import sys
from pathlib import Path


def make_grain_tile(out: Path, size: int = 512, seed: int = 7) -> Path:
    try:
        from PIL import Image
        import random as _r
        rnd = _r.Random(seed)
        img = Image.new("L", (size, size))
        img.putdata([max(0, min(255, int(rnd.gauss(128, 38)))) for _ in range(size * size)])
    except ImportError:
        raise SystemExit("Pillow is required: pip install Pillow")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG", optimize=True)
    return out


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "remotion-template" / "public" / "grain-512.png"
    print(make_grain_tile(dest))
