#!/usr/bin/env python3
"""
collect_comments: pull comments on recent posts and label them (HLD §4.2, §4.4 trust guardrail).

Labels: praise, question, wrong_meaning, disrespect, sectarian, spam, ai_slop. `wrong_meaning`,
`disrespect` and `sectarian` feed the trust breaker (guard/circuit breakers, Phase 1); this module
only collects and labels — it does not decide to freeze anything.

The classifier is a blind LLM call through the same bounded client every other role uses
(llm.call_judge_json), so it is cheap to route to a fast model. It is a SIGNAL, not a GATE: a
classification failure labels the comment "unclassified" rather than blocking collection. Before
this label feeds the trust breaker in anger, qualify it the same way every gate role is qualified
(scripts/data/comment-classifier-fixtures.json + a qualify step) — not yet wired in Phase 0;
tracked as a Phase-1 item so the breaker isn't built on an unmeasured classifier.

    python3 scripts/collect/comments.py --sweep                 # posts at 24h/72h without comments yet
    python3 scripts/collect/comments.py --media-id 123
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ig_credentials import load_credentials  # noqa: E402
from llm import call_judge_json  # noqa: E402
from publish import graph_api  # noqa: E402
from warehouse.db import connect  # noqa: E402
from warehouse.writers import record_comment  # noqa: E402

LABELS = ["praise", "question", "wrong_meaning", "disrespect", "sectarian", "spam", "ai_slop"]

CLASSIFY_TEMPLATE = """Classify this Instagram comment on a Bhagavad Gita teaching reel into exactly one label:
praise, question, wrong_meaning (claims the reel misrepresents the verse), disrespect (mocking, rude),
sectarian (attacking a tradition/school), spam, ai_slop (accuses the content of being low-effort AI content),
or other.

COMMENT: {text}

Return ONLY valid JSON: {{"label": "praise"}}"""


def classify_comment(text: str) -> str:
    try:
        res = call_judge_json(CLASSIFY_TEMPLATE.format(text=text[:1000]))
        label = str(res.get("label", "")).strip().lower() if isinstance(res, dict) else ""
        return label if label in LABELS else "other"
    except Exception:  # noqa: BLE001 — a labelling failure must not stop collection (LLMError or otherwise)
        return "unclassified"


def _due_media(con, horizons=(24, 72), force: bool = False) -> List[str]:
    rows = con.execute("SELECT media_id, posted_at FROM posts WHERE posted_at IS NOT NULL").fetchall()
    now = datetime.now()
    out = []
    for media_id, posted_at in rows:
        posted = posted_at if isinstance(posted_at, datetime) else datetime.fromisoformat(str(posted_at))
        if force or any(now >= posted + timedelta(hours=h) for h in horizons):
            out.append(media_id)
    return out


def collect_for_media(backend, media_id: str) -> int:
    comments = backend.comments(media_id)
    for c in comments:
        label = classify_comment(c.get("text", ""))
        record_comment(media_id, c["id"], c.get("text", ""), label, c.get("timestamp"))
    return len(comments)


def sweep(force: bool = False) -> Dict[str, Any]:
    creds = load_credentials()
    backend = graph_api.get_backend(creds)
    with connect() as con:
        media_ids = _due_media(con, force=force)
    total = 0
    for mid in media_ids:
        try:
            total += collect_for_media(backend, mid)
        except Exception as e:  # noqa: BLE001
            print(f"[collect_comments] {mid}: {e}", file=sys.stderr)
    return {"posts": len(media_ids), "comments": total}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--media-id")
    ap.add_argument("--force", action="store_true", help="SANDBOX ONLY: ignore the 24h/72h horizons")
    args = ap.parse_args()
    if args.media_id:
        creds = load_credentials()
        backend = graph_api.get_backend(creds)
        n = collect_for_media(backend, args.media_id)
        print(f"[collect_comments] {args.media_id}: {n} comment(s)")
        return 0
    result = sweep(force=args.force)
    print(f"[collect_comments] posts checked={result['posts']} comments recorded={result['comments']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
