#!/usr/bin/env python3
"""
Insight report (HLD §4.6) — FACTS layer. Deterministic SQL → markdown + JSON, plus templated
hypotheses that each carry the id of the query that produced them. The LLM "analyst" narrative
(Phase 2) may only cite these query ids; until then the facts stand on their own.

Hypotheses are INFORMATIONAL: they are written to the Playbook's `hypotheses` list and to the report
for the owner. Nothing here changes an arm, a prompt or a gate — a hypothesis becomes a change only
through the Class-0/1 paths (L1 posteriors / challenger pipeline).
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REPORTS_DIR = Path(__import__("os").environ.get("GITA_REPORTS_DIR", PROJECT_ROOT / "reports"))

QUERIES = {
    "Q1_reward_by_tone": """
        SELECT json_extract_string(features, '$.tone') AS arm, COUNT(*) AS n, ROUND(AVG(reward), 3) AS mean_reward,
               ROUND(STDDEV_SAMP(reward), 3) AS sd FROM post_rewards GROUP BY 1 ORDER BY mean_reward DESC""",
    "Q2_reward_by_hook_family": """
        SELECT json_extract_string(features, '$.hook_family') AS arm, COUNT(*) AS n, ROUND(AVG(reward), 3) AS mean_reward,
               ROUND(STDDEV_SAMP(reward), 3) AS sd FROM post_rewards GROUP BY 1 ORDER BY mean_reward DESC""",
    "Q3_reward_by_cta": """
        SELECT json_extract_string(features, '$.cta_intent') AS arm, COUNT(*) AS n, ROUND(AVG(reward), 3) AS mean_reward
        FROM post_rewards GROUP BY 1 ORDER BY mean_reward DESC""",
    "Q4_reward_by_visual_style": """
        SELECT json_extract_string(features, '$.visual_style') AS arm, COUNT(*) AS n, ROUND(AVG(reward), 3) AS mean_reward
        FROM post_rewards GROUP BY 1 ORDER BY mean_reward DESC""",
    "Q5_qa_failures_by_tone": """
        SELECT json_extract_string(features, '$.tone') AS tone, stage, outcome, COUNT(*) AS n FROM qa_events
        WHERE (stage = 'judge' AND (outcome = 'veto' OR CAST(json_extract(features, '$.score') AS INTEGER) < 3))
           OR (stage = 'red_team' AND outcome = 'accepted_hit') OR stage = 'repair'
        GROUP BY 1, 2, 3 ORDER BY n DESC""",
    "Q6_pairs": """
        SELECT p.pair_id, p.media_a, p.media_b, ra.reward AS reward_a, rb.reward AS reward_b
        FROM pairs p LEFT JOIN post_rewards ra ON ra.media_id = p.media_a LEFT JOIN post_rewards rb ON rb.media_id = p.media_b""",
    "Q7_trust": """
        SELECT label, COUNT(*) AS n FROM comments GROUP BY 1 ORDER BY n DESC""",
    "Q8_peer_outliers": """
        SELECT username, COUNT(*) AS posts, SUM(CASE WHEN outlier THEN 1 ELSE 0 END) AS outliers FROM peer_posts GROUP BY 1""",
    "Q9_peer_patterns": """
        SELECT json_extract_string(extracted_patterns, '$.hookForm') AS hook_form, COUNT(*) AS n
        FROM peer_posts WHERE outlier GROUP BY 1 ORDER BY n DESC""",
    "Q10_admissibility": """
        SELECT factor, arm, verse_mode, uses, failures, admissibility FROM arm_admissibility ORDER BY factor, arm""",
}


def run_facts(con) -> Dict[str, Any]:
    facts: Dict[str, Any] = {}
    for qid, sql in QUERIES.items():
        try:
            cur = con.execute(sql)
            cols = [d[0] for d in cur.description]
            facts[qid] = {"columns": cols, "rows": [list(r) for r in cur.fetchall()]}
        except Exception as e:  # noqa: BLE001 — a missing table on a young warehouse is not an error
            facts[qid] = {"columns": [], "rows": [], "error": str(e)}
    return facts


def hypotheses(facts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Templated, evidence-linked. Every item cites the query id that produced it (HLD §4.6 contract)."""
    out: List[Dict[str, Any]] = []
    for qid, factor in (("Q1_reward_by_tone", "tone"), ("Q2_reward_by_hook_family", "hook_family"),
                        ("Q3_reward_by_cta", "cta_intent"), ("Q4_reward_by_visual_style", "visual_style")):
        rows = [r for r in facts.get(qid, {}).get("rows", []) if r[0] is not None and r[1] >= 3]
        if len(rows) >= 2:
            best, second = rows[0], rows[1]
            out.append({"claim": f"{factor}={best[0]} leads {factor}={second[0]} on mean reward ({best[2]} vs {second[2]})",
                        "evidence_query_id": qid, "effect": round(float(best[2]) - float(second[2]), 3),
                        "n": int(best[1]) + int(second[1]), "change_class": 0,
                        "note": "posteriors already absorb this via L1; listed so the owner can see what the bandit sees",
                        "confidence": "low" if int(best[1]) < 30 else "medium"})
    q5 = facts.get("Q5_qa_failures_by_tone", {}).get("rows", [])
    if q5:
        tone, stage, outcome, n = q5[0]
        out.append({"claim": f"most QA failures recently come from tone={tone} ({stage}/{outcome}, n={n})",
                    "evidence_query_id": "Q5_qa_failures_by_tone", "effect": None, "n": int(n), "change_class": 1,
                    "note": "feeds L3 writerGuidance and L1 admissibility", "confidence": "medium" if n >= 5 else "low"})
    q9 = facts.get("Q9_peer_patterns", {}).get("rows", [])
    if q9 and q9[0][0]:
        total = sum(int(r[1]) for r in q9)
        out.append({"claim": f"{q9[0][1]} of {total} peer outlier posts use hookForm={q9[0][0]}",
                    "evidence_query_id": "Q9_peer_patterns", "effect": None, "n": total, "change_class": 1,
                    "note": "candidate experiment on hook_family; NOT applied automatically (similar content → hypothesis only)",
                    "confidence": "low"})
    q7 = facts.get("Q7_trust", {}).get("rows", [])
    bad = sum(int(n) for lbl, n in q7 if lbl in ("wrong_meaning", "disrespect", "sectarian"))
    tot = sum(int(n) for _, n in q7)
    if tot:
        out.append({"claim": f"trust-negative comment share is {bad}/{tot} = {bad / tot:.0%}", "evidence_query_id": "Q7_trust",
                    "effect": round(bad / tot, 3), "n": tot, "change_class": 0, "note": "guardrail input (breaker at > p90 history)",
                    "confidence": "medium"})
    return out


def _md_table(block: Dict[str, Any]) -> str:
    cols, rows = block.get("columns", []), block.get("rows", [])
    if block.get("error"):
        return f"_unavailable: {block['error']}_"
    if not rows:
        return "_no data yet_"
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols)
    body = "\n".join("| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows[:25])
    return head + "\n" + body


def write_report(con, pb: Dict[str, Any], guidance_stats: Dict[str, Any], label: str = None) -> Path:
    facts = run_facts(con)
    hyps = hypotheses(facts)
    week = label or date.today().strftime("%G-W%V")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    md = [f"# Insight report {week}", "",
          f"Playbook: `{pb.get('version')}` (hash `{pb.get('hash')}`) · guidance bullets: {len((pb.get('generation') or {}).get('writerGuidance', []))} "
          f"· exemplar bank: {len((pb.get('generation') or {}).get('exemplarBank', []))} · QA mining: {guidance_stats}", "",
          "## Hypotheses (evidence-linked; informational)", ""]
    if hyps:
        for h in hyps:
            md.append(f"- **{h['claim']}** — evidence `{h['evidence_query_id']}`, n={h['n']}, class {h['change_class']}, confidence {h['confidence']}. {h['note']}")
    else:
        md.append("_not enough data for any hypothesis yet_")
    md += ["", "## Arm posteriors (what L1 sees)", "", "| factor | arm | mu | sd | n | admissibility |", "|---|---|---|---|---|---|"]
    for f, arms in pb["arms"].items():
        for a, v in arms.items():
            md.append(f"| {f} | {a} | {round(v['mu'], 3)} | {round(float(v['var']) ** 0.5, 3)} | {v['n']} | {json.dumps(v.get('admissibility', {}))} |")
    md += ["", "## Writer guidance in force (L3)", ""]
    md += [f"- {b}" for b in (pb.get("generation") or {}).get("writerGuidance", [])] or ["_none_"]
    md += ["", "## Facts", ""]
    for qid, block in facts.items():
        md += [f"### {qid}", "", _md_table(block), ""]
    path = REPORTS_DIR / f"insights-{week}.md"
    path.write_text("\n".join(md) + "\n")
    (REPORTS_DIR / f"insights-{week}.json").write_text(json.dumps({"week": week, "playbook": pb.get("version"), "facts": facts,
                                                                    "hypotheses": hyps}, indent=2, ensure_ascii=False, default=str) + "\n")
    return path
