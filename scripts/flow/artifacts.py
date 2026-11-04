"""
Artifacts: the only thing that crosses a node boundary.

Rules
  * every write is atomic (tmp file + os.replace) — a crash never leaves a half-written JSON
  * every artifact can be fingerprinted; fingerprints drive resume/skip decisions
  * no node reads a "latest_*" pointer file; identity (chapter, verse) is in the run context
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable


def atomic_write_json(path: Path, data: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def read_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        raise FileNotFoundError(path)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fingerprint(*parts: Any) -> str:
    """Stable content hash of arbitrary JSON-able parts (and of files when given a Path)."""
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, Path):
            h.update(b"path:")
            if p.exists():
                if p.is_dir():
                    for child in sorted(p.rglob("*")):
                        if child.is_file():
                            h.update(child.name.encode())
                            h.update(str(child.stat().st_size).encode())
                else:
                    with open(p, "rb") as f:
                        for chunk in iter(lambda: f.read(1 << 16), b""):
                            h.update(chunk)
            else:
                h.update(b"<missing>")
        else:
            h.update(json.dumps(p, sort_keys=True, ensure_ascii=False, default=str).encode())
        h.update(b"\x00")
    return h.hexdigest()[:16]


def all_exist(paths: Iterable[Path]) -> bool:
    return all(Path(p).exists() for p in paths)
