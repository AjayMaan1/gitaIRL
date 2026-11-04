"""
The GitaIRL daily pipeline as a DAG (replaces the step ladder in the old daily_pipeline.py).

  fetch ─► lock ─► [research] ─► strategy ─► generate ─► screen(+judge) ─► review ─► select(top-2) ─► qa_content
  preflight (advisory, parallel to lock)                                                              │
                                                    ┌─────────────────────────────────────────────────┴────┐
                                                    ▼                                                      ▼
                                              image_prompts ─► visual_editor ─► assets ◄───────────── captions
                                                          (per angle: images → render, pipelined)        │
                                                                                                      qa_render ─► commit

Stage modules are imported and awaited. Where a module only exposes main(), it runs as a NON-blocking
subprocess whose full output is kept in output/{ch}/{vs}/logs/. LLM calls from legacy modules are routed
through one bounded AsyncLLM via the sync bridge (see llm.py), so concurrency, budget and telemetry are
global. Image generation is sequential by design (single Gemini tab).

Fingerprint rule: a node's `key` must come from INPUTS that can change outside the DAG (CLI flags, the
verse's sourceHash). Never hash a file that the node itself or a later node writes (gita_verse.json is
mutated by lock, strategy and images) or the node self-invalidates every run. Dependencies are already
part of the fingerprint, so most nodes need no key.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from .artifacts import atomic_write_json, read_json          # noqa: E402
from .dag import Flow, Policy                                 # noqa: E402
from .llm import AsyncLLM, CliBackend, install_sync_bridge    # noqa: E402

log = logging.getLogger("flow.pipeline")

# Legacy --resume-from / --stop-after names → DAG nodes (kept so muscle memory and tests keep working)
STEP_ALIASES = {
    "preprocess": "preflight", "meaning-lock": "lock", "research": "research", "strategy": "strategy",
    "content-gen": "select", "content-qa": "qa_content", "prompts": "image_prompts", "prompts-qa": "image_prompts",
    "prompts-panel": "visual_editor", "prompt-review": "visual_editor", "images": "assets", "render": "assets",
    "qa": "qa_render", "summary": "commit",
}


# ── Run context: replaces module-level globals and the latest_gita_verse.json pointer ─────────────────

@dataclass
class RunContext:
    chapter: int
    verse: int
    llm: AsyncLLM
    auto: bool = False                 # auto-select top N instead of asking
    auto_select: int = 2               # angles that get images + render (reviewers.json selection.top)
    full_mode: bool = False
    include_created: bool = False
    strict_qa: bool = False
    skip_panel: bool = False           # skip the visual editor (image prompt review)
    with_research: bool = False
    with_thumbnails: bool = False
    vision_qa: bool = True             # vision LLM review of images and contact sheets
    force_ops: bool = False            # continue past OPERATIONAL blocks; never fidelity
    skip_images: bool = False          # CI / sandbox
    skip_render: bool = False
    explicit_verse: bool = False       # --chapter/--verse given → tracker untouched
    selected_ids: Optional[List[str]] = None
    publish: bool = False              # run the publish node (HLD §4.1); default off, fully backward compatible
    publish_now: bool = False          # bypass the slot queue and post immediately (manual runs / tests)
    publish_slots: List[str] = field(default_factory=lambda: ["06:00", "19:00"])
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def vdir(self) -> Path:
        from output_paths import verse_dir
        return verse_dir(self.chapter, self.verse)

    @property
    def base_path(self) -> Path:
        return self.vdir / "gita_verse.json"

    @property
    def tv_path(self) -> Path:
        return self.vdir / "text-variants.json"

    @property
    def logs_dir(self) -> Path:
        d = self.vdir / "logs"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def angles(self) -> List[str]:
        from output_paths import list_angles
        return list_angles(self.chapter, self.verse)

    def load_base(self) -> Dict[str, Any]:
        from verse_context import load_base
        return load_base(self.chapter, self.verse)

    def load_tv(self) -> Dict[str, Any]:
        return read_json(self.tv_path)

    def save_tv(self, tv: Dict[str, Any]) -> None:
        atomic_write_json(self.tv_path, tv)


async def _script(ctx: RunContext, name: str, *args: Any, timeout: float = 1200, log_name: str = "") -> str:
    """Non-blocking subprocess for stages that only expose main(). Full output → logs/{name}.log."""
    cmd = [sys.executable, str(SCRIPTS_DIR / name), *map(str, args)]
    proc = await asyncio.create_subprocess_exec(*cmd, cwd=PROJECT_ROOT, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.STDOUT)
    try:
        out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"{name} timed out after {timeout}s")
    out = out_b.decode(errors="replace")
    (ctx.logs_dir / f"{log_name or name.replace('.py', '')}.log").write_text(out)
    if proc.returncode != 0:
        tail = "\n".join(out.strip().splitlines()[-12:])
        raise RuntimeError(f"{name} exit {proc.returncode}:\n{tail}")
    return out


flow = Flow("gita-daily")


# ── identity + preflight ───────────────────────────────────────────────────────────────────────────────

@flow.node("fetch", outputs=lambda c: [c.base_path], key=lambda c: (c.chapter, c.verse))
async def fetch(ctx: RunContext) -> Dict[str, Any]:
    await _script(ctx, "fetch_gita_verse.py", "--no-advance", "--chapter", ctx.chapter, "--verse", ctx.verse)
    base = ctx.load_base()
    print(f"  PASS  Verse identity locked for this run: {base['_id']}")
    from verse_context import update_state
    from fidelity import mode as fidelity_mode
    update_state(ctx.chapter, ctx.verse, "pipeline_start", "ok", fidelityMode=fidelity_mode())
    return {"verse": base["_id"], "sourceHash": (base.get("sourceHash") or "")[:12]}


@flow.node("preflight", deps=["fetch"], policy=Policy.ADVISORY, skippable=False)
async def preflight(ctx: RunContext) -> Dict[str, Any]:
    """Calendar + weekly consistency. Operational checks: advisory, and they run while the lock is in flight."""
    notes = []
    cal = SCRIPTS_DIR / "content_calendar.py"
    if cal.exists():
        try:
            await _script(ctx, "content_calendar.py", "--enforce")
        except RuntimeError as e:
            if not ctx.force_ops:
                raise RuntimeError(f"content calendar blocked today's run (use --force-ops to override): {e}")
            notes.append("calendar overridden by --force-ops")
    else:
        notes.append("content_calendar.py not present; skipped")
    try:
        await _script(ctx, "weekly_consistency_check.py")
    except RuntimeError:
        notes.append("weekly consistency flagged repetition (see logs/weekly_consistency_check.log)")
    return {"notes": "; ".join(notes) or "ok"}


# ── lock ───────────────────────────────────────────────────────────────────────────────────────────────

@flow.node("lock", deps=["fetch"], key=lambda c: read_json(c.base_path).get("sourceHash"))
async def lock(ctx: RunContext) -> Dict[str, Any]:
    from lock_verse_meaning import run_meaning_panel, save_locked
    from fidelity import enforcing
    base = ctx.load_base()
    # The legacy panel mixes a sync LLM call (philology_gate) into a coroutine and uses get_event_loop();
    # give it its own loop in a worker thread (as its main() does). Its LLM calls still go through the bridge.
    try:
        locked = await asyncio.to_thread(lambda: asyncio.run(run_meaning_panel(base)))
        save_locked(ctx.chapter, ctx.verse, base, locked)
    except Exception as e:  # noqa: BLE001
        if enforcing():
            raise
        log.warning("meaning lock failed but FIDELITY_MODE=shadow: continuing uncertified (%s)", e)
        return {"status": "unlocked (shadow)"}
    return {"status": locked["status"], "consensus": locked.get("expertConsensus")}


@flow.node("research", deps=["lock"], policy=Policy.ADVISORY, key=lambda c: c.with_research)
async def research(ctx: RunContext) -> Dict[str, Any]:
    if not ctx.with_research:
        return {"skipped": "not in the daily path (--with-research)"}
    await _script(ctx, "generate_verse_research.py", "--chapter", ctx.chapter, "--verse", ctx.verse)
    return {"written": "verse-research.md"}


# ── strategy (three scripts that rewrite the same pointer file: serial; Phase-2 debt) ───────────────────

def _playbook_hash() -> Optional[str]:
    try:
        from playbook import current_hash
        return current_hash()
    except Exception:  # noqa: BLE001
        return None


@flow.node("strategy", deps=["research"], key=lambda c: _playbook_hash())   # new Playbook version → re-run
async def strategy(ctx: RunContext) -> Dict[str, Any]:
    await _script(ctx, "select_daily_strategy.py")
    await _script(ctx, "classify_reel_structure.py", "--ab-test")
    try:
        await _script(ctx, "classify_hook_type.py")            # informational; types assigned during generation
    except RuntimeError as e:
        log.warning("hook type classification had issues (non-fatal): %s", str(e).splitlines()[0])
    from output_paths import LATEST_VERSE_FILE
    from verse_context import save_base
    latest = read_json(LATEST_VERSE_FILE, default={})
    base = ctx.load_base()
    synced = 0
    if latest.get("_id") == base.get("_id"):
        for k in ("activeStrategy", "preferredHookTypes", "activeVisualNote", "reelFlow", "reelStructure",
                  "toneAssignments", "armAssignments", "playbookVersion", "playbookHash"):
            if k in latest:
                base[k] = latest[k]
                synced += 1
        save_base(ctx.chapter, ctx.verse, base)
    arms = base.get("armAssignments") or {}
    return {"synced_fields": synced, "tones": ",".join(base.get("toneAssignments") or [base.get("activeStrategy", "")]),
            "arms": ",".join(f"{f}={v.get('arm')}" for f, v in arms.items()) or "-", "playbook": base.get("playbookVersion") or "-"}


# ── generate + the ONE repair helper ───────────────────────────────────────────────────────────────────

@flow.node("generate", deps=["strategy"], outputs=lambda c: [c.tv_path], key=lambda c: (c.full_mode, c.include_created, _playbook_hash()))
async def generate(ctx: RunContext) -> Dict[str, Any]:
    from generate_text_variants import generate_text_variants, save_text_variants
    base = ctx.load_base()
    variants = await asyncio.to_thread(generate_text_variants, base, None, ctx.full_mode, ctx.include_created)
    if not variants:
        raise RuntimeError("no variants generated (all failed or all angles gated)")
    await asyncio.to_thread(save_text_variants, variants, base)
    from verse_context import update_state
    update_state(ctx.chapter, ctx.verse, "generate", "ok", count=len(variants))
    return {"variants": len(variants)}


async def _regenerate_fresh(ctx: RunContext, ids: List[str], feedback: Dict[str, List[str]], label: str) -> List[Dict[str, Any]]:
    """Regenerate the given variants with reviewer feedback. Pure: returns fresh variant dicts, touches no state
    except the feedback file. Was duplicated in daily_pipeline, screen_variants and the QA repair."""
    from generate_text_variants import generate_text_variants
    atomic_write_json(ctx.vdir / f"repair-feedback-{label}.json", feedback)
    print(f"  ...   Regenerate {len(ids)} variant(s) [{label}]: {', '.join(ids)}")
    base = ctx.load_base()
    return await asyncio.to_thread(generate_text_variants, base, None, ctx.full_mode, True, ids, feedback)


def _merge_fresh(tv: Dict[str, Any], fresh: List[Dict[str, Any]], feedback: Dict[str, List[str]]) -> List[str]:
    by_id = {v["id"]: v for v in tv["variants"]}
    for v in fresh:
        v["repairRound"] = int(by_id.get(v["id"], {}).get("repairRound", 0)) + 1
        v["repairFeedback"] = feedback.get(v["id"], [])
        by_id[v["id"]] = v
    tv["variants"] = list(by_id.values())
    return [v["id"] for v in fresh]


async def _regenerate(ctx: RunContext, ids: List[str], feedback: Dict[str, List[str]], label: str) -> List[str]:
    fresh = await _regenerate_fresh(ctx, ids, feedback, label)
    tv = ctx.load_tv()
    out = _merge_fresh(tv, fresh, feedback)
    ctx.save_tv(tv)
    return out


async def _rescreen(ctx: RunContext, ids: List[str], label: str = "rescreen") -> None:
    """Regenerated text goes through the full screen (lint + entailment, repair rounds, rejects dropped)."""
    await _screen_loop(ctx, ids=set(ids), label=label)


async def _screen_loop(ctx: RunContext, ids: Optional[set] = None, label: str = "screen",
                       judge_early: bool = False) -> List[str]:
    """Lint + entailment with repair rounds. With judge_early, variants that pass a round are judged
    (Fidelity Judge ‖ Red Team) while the repairable ones are being regenerated — the repair tail no longer
    delays the judging of everything else (PERFORMANCE-PLAN E3)."""
    from screen_variants import screen_one
    from fidelity import text_fields_hash
    from reviewers import repair_config

    rounds = int(repair_config().get("screenRounds", 2))
    base = ctx.load_base()
    for rnd in range(rounds + 1):
        tv = ctx.load_tv()
        pending = [v for v in tv["variants"] if (ids is None or v["id"] in ids)
                   and (v.get("screen") or {}).get("textHash") != text_fields_hash(v)]
        if not pending:
            break
        print(f"  Screening {len(pending)} variant(s){' (round ' + str(rnd) + ')' if rnd else ''}...")
        results = await asyncio.gather(*(asyncio.to_thread(screen_one, v, base) for v in pending))
        to_repair: Dict[str, List[str]] = {}
        passed_now: List[Dict[str, Any]] = []
        for v, res in zip(pending, results):
            _apply_screen(v, res)
            tag = {"pass": "PASS", "repair": "REPAIR", "reject": "REJECT"}[res["status"]]
            print(f"    [{tag}] {v['id']}: {len(res['issues'])} issue(s)" + (f" — {res['issues'][0][:110]}" if res["issues"] else ""))
            if res["status"] == "pass":
                passed_now.append(v)
            elif res["status"] == "repair" and int(v.get("repairRound", 0)) < rounds:
                to_repair[v["id"]] = res["issues"]
        rejected = {v["id"] for v in tv["variants"] if (ids is None or v["id"] in ids) and (
            (v.get("screen") or {}).get("status") == "reject"
            or ((v.get("screen") or {}).get("status") == "repair" and int(v.get("repairRound", 0)) >= rounds))}
        tv["variants"] = [v for v in tv["variants"] if v["id"] not in rejected]
        if rejected:
            print(f"  Dropped (rejected by screen): {', '.join(sorted(rejected))}")
        repairing = bool(to_repair) and rnd < rounds
        jobs = []
        if judge_early and passed_now:
            jobs.append(_judge(ctx, passed_now))
        if repairing:
            jobs.append(_regenerate_fresh(ctx, list(to_repair), to_repair, f"{label}-r{rnd + 1}"))
        outcomes = await asyncio.gather(*jobs) if jobs else []
        if repairing:
            _merge_fresh(tv, outcomes[-1], to_repair)
        ctx.save_tv(tv)
        if not repairing:
            break
    tv = ctx.load_tv()
    return [v["id"] for v in tv["variants"] if (ids is None or v["id"] in ids) and (v.get("screen") or {}).get("status") == "pass"]


def _apply_screen(v: Dict[str, Any], res: Dict[str, Any]) -> None:
    v["screen"] = res
    fid = v.setdefault("fidelity", {})
    fid["entailment"] = res["entailment"]
    fid["lint"] = {"pass": not any(x.startswith("lint:") for x in res["issues"]),
                   "hits": [x for x in res["issues"] if x.startswith("lint:")] + res["warnings"]}
    fid["panelStage"] = "pending"


async def _judge(ctx: RunContext, variants: List[Dict[str, Any]], only_pending: bool = True) -> None:
    """Fidelity Judge + Red Team for the given variants — every call fanned out, all gated fail-closed."""
    import review_variants as rv
    from fidelity import judge_gate, text_fields_hash
    from reviewers import is_qualified
    base = ctx.load_base()
    hazard = rv.hazard_for(base)
    judge_ok = is_qualified("fidelity_judge", rv.JUDGE_HASH)
    rt_ok = is_qualified("red_team", rv.RED_TEAM_HASH)
    todo = []
    for v in variants:
        scr = v.get("screen") or {}
        fid = v.setdefault("fidelity", {})
        if scr.get("status") != "pass" or scr.get("textHash") != text_fields_hash(v):
            fid.update({"panelStage": "done", "vetoed": True, "gatePassed": False, "vetoReasons": ["screen_not_passed"]})
            continue
        if only_pending and fid.get("panelStage") == "done" and (v.get("judgements") or {}).get("textHash") == text_fields_hash(v):
            continue
        todo.append(v)
    js, rts = await asyncio.gather(
        asyncio.gather(*(asyncio.to_thread(rv.judge_variant, v, base, hazard) for v in todo)),
        asyncio.gather(*(asyncio.to_thread(rv.red_team, v, base, hazard) for v in todo)))
    for v, j, rt in zip(todo, js, rts):
        ent_ok = bool((v.get("screen") or {}).get("entailmentQualified", True))
        v["judgements"] = {"fidelity": j, "redTeam": rt, "textHash": text_fields_hash(v),
                           "judgeQualified": judge_ok and rt_ok and ent_ok}
        gate = judge_gate(v, hazard=bool(hazard))
        status = "BLOCKED" if gate["vetoed"] else "eligible"
        print(f"    [{status}] {v['id']}: {j.get('scores')}" + (f" — {', '.join(gate['vetoReasons'])}" if gate["vetoReasons"] else ""))


def _feedback_from_reviews(v: Dict[str, Any]) -> List[str]:
    fid = v.get("fidelity") or {}
    notes = [f"gate: {r}" for r in fid.get("vetoReasons", [])]
    notes += [f"screen: {x}" for x in (v.get("screen") or {}).get("issues", [])[:6]]
    fj = (v.get("judgements") or {}).get("fidelity") or {}
    for crit, sent in (fj.get("driving") or {}).items():
        if fj.get("scores", {}).get(crit, 4) < 3 and sent:
            notes.append(f"judge {crit} scored {fj['scores'][crit]}/4 because of: \"{sent}\"")
    if fj.get("reasoning"):
        notes.append(f"judge: {fj['reasoning']}")
    for h in ((v.get("judgements") or {}).get("redTeam") or {}).get("accepted", [])[:3]:
        notes.append(f"red team (accepted): reads as '{h.get('misreading', '')}' at \"{h.get('quote', '')}\"")
    return notes[:12]


# ── screen: lint + entailment, fanned out per variant (was 56 serial LLM calls) ────────────────────────

@flow.node("screen", deps=["generate"])
async def screen(ctx: RunContext) -> Dict[str, Any]:
    from fidelity import enforcing
    from verse_context import update_state
    passed = await _screen_loop(ctx, judge_early=True)
    tv = ctx.load_tv()
    update_state(ctx.chapter, ctx.verse, "screen", "ok", passed=passed, total=len(tv["variants"]))
    print(f"  Screen complete: {len(passed)}/{len(tv['variants'])} pass")
    if not passed and enforcing():
        raise RuntimeError("No variant passed the screen (lint + entailment against the source text).")
    return {"passed": len(passed), "total": len(tv["variants"])}


# ── review: judge ‖ red team per variant, repair round, pairwise rank — fanned out (was 34 serial) ────

async def _pairwise(ctx: RunContext, eligible: List[Dict[str, Any]], base: Dict[str, Any]) -> Dict[str, Any]:
    """Same maths as review_variants.pairwise_rank with the LLM calls fanned out.
    (Phase 2: split pairwise_rank into prompts()/tally() in review_variants and delete this.)"""
    import itertools, math, random
    import review_variants as rv
    from reviewers import registry, rank_weights
    n = len(eligible)
    if n == 0:
        return {"pairs": [], "strengths": {}, "rankScore": {}, "weights": {}}
    if n == 1:
        return {"pairs": [], "strengths": {eligible[0]["id"]: {"cold_viewer": 1.0, "home_viewer": 1.0}},
                "rankScore": {eligible[0]["id"]: 10.0}, "weights": {}}
    pairs = list(itertools.combinations(range(n), 2))
    if n > 6:
        budget = max(n, int(n * math.log2(n)) + 1)
        random.Random(base.get("_id", "")).shuffle(pairs)
        pairs = pairs[:budget]
    personas = {k: r.get("persona", "") for k, r in registry()["roles"].items() if r.get("stage") == "rank"}

    def prompt_for(a: int, b: int) -> str:
        fa, fb = rv._fields(eligible[a]), rv._fields(eligible[b])
        return rv.PAIRWISE_TEMPLATE.format(
            cold=personas.get("cold_viewer", ""), home=personas.get("home_viewer", ""),
            a_hook=fa["hook"], a_summary=fa["summary"], a_takeaway=fa["takeaway"], a_daily=fa["daily"], a_apply=fa["apply"],
            b_hook=fb["hook"], b_summary=fb["summary"], b_takeaway=fb["takeaway"], b_daily=fb["daily"], b_apply=fb["apply"])

    answers = await asyncio.gather(*(ctx.llm.json(prompt_for(a, b), judge=True, tag="pairwise") for a, b in pairs),
                                   return_exceptions=True)
    wins: Dict[str, List] = {k: [] for k in personas}
    records = []
    for (a, b), res in zip(pairs, answers):
        rec = {"a": eligible[a]["id"], "b": eligible[b]["id"]}
        if isinstance(res, Exception):
            rec["error"] = str(res)
        else:
            for k in personas:
                pick = str(res.get(k, "")).strip().upper() if isinstance(res, dict) else ""
                if pick in ("A", "B"):
                    wins[k].append((a, b) if pick == "A" else (b, a))
                    rec[k] = pick
        records.append(rec)
    weights = rank_weights()
    strengths = {v["id"]: {} for v in eligible}
    combined = [0.0] * n
    for k in personas:
        p = rv.bradley_terry(n, wins[k])
        for i, v in enumerate(eligible):
            strengths[v["id"]][k] = round(p[i], 4)
            combined[i] += weights.get(k, 0.0) * p[i]
    top = max(combined) if combined else 1.0
    rank_score = {v["id"]: round(10.0 * combined[i] / top, 1) if top else 0.0 for i, v in enumerate(eligible)}
    return {"pairs": records, "strengths": strengths, "rankScore": rank_score, "weights": weights}


@flow.node("review", deps=["screen"])
async def review(ctx: RunContext) -> Dict[str, Any]:
    import review_variants as rv
    from fidelity import is_vetoed, enforcing
    from reviewers import is_qualified, role, repair_config
    from verse_context import update_state

    base = ctx.load_base()
    judge_ok = is_qualified("fidelity_judge", rv.JUDGE_HASH)
    rt_ok = is_qualified("red_team", rv.RED_TEAM_HASH)
    max_rounds = int(repair_config().get("judgeRounds", 1))
    print(f"  Fidelity Judge qualified={judge_ok}  Red Team qualified={rt_ok}")

    tv = ctx.load_tv()
    pending = [v for v in tv["variants"] if (v.get("fidelity") or {}).get("panelStage") != "done"]
    print(f"  {len(tv['variants']) - len(pending)} variant(s) already judged during screening; judging {len(pending)} more...")
    await _judge(ctx, tv["variants"])
    ctx.save_tv(tv)

    for rnd in range(1, max_rounds + 1):
        tv = ctx.load_tv()
        blocked = [v for v in tv["variants"] if is_vetoed(v) and (v.get("fidelity") or {}).get("panelStage") == "done"
                   and int(v.get("repairRound", 0)) < max_rounds + int(repair_config().get("screenRounds", 2))]
        if not blocked:
            break
        ids = [v["id"] for v in blocked]
        print(f"  ...   Repair round {rnd}: {len(ids)} blocked variant(s) → regenerating with judge/red-team feedback: {', '.join(ids)}")
        feedback = {v["id"]: _feedback_from_reviews(v) for v in blocked}
        fresh = await _regenerate(ctx, ids, feedback, f"panel-r{rnd}")
        await _rescreen(ctx, fresh, label=f"panel-r{rnd}-screen")   # screened again before it is judged
        tv = ctx.load_tv()
        await _judge(ctx, [v for v in tv["variants"] if v["id"] in fresh])
        ctx.save_tv(tv)

    tv = ctx.load_tv()
    variants = tv["variants"]
    still = [v["id"] for v in variants if is_vetoed(v)]
    if still:
        print(f"  WARN  Still blocked after repair: {', '.join(still)} (not selectable)")
    eligible = [v for v in variants if not (v.get("fidelity") or {}).get("vetoed") and (v.get("fidelity") or {}).get("panelStage") == "done"]
    rank = await _pairwise(ctx, eligible, base)
    penalty = float(role("red_team").get("rules", {}).get("contestedRankPenalty", 0.2))
    for v in variants:
        rs = rank["rankScore"].get(v["id"])
        if rs is not None and (v.get("fidelity") or {}).get("contested"):
            rs = round(rs * (1 - penalty), 1)
        v["scores"] = {"rankScore": rs, "strengths": rank["strengths"].get(v["id"], {})}
        for k in ("aiRating", "finalScore", "panelReviews"):
            v.pop(k, None)
    tv["rank"] = {"pairs": rank["pairs"], "weights": rank.get("weights", {})}
    tv["judgeQualified"] = judge_ok and rt_ok
    variants.sort(key=lambda v: ((v.get("fidelity") or {}).get("vetoed", True), -((v.get("scores") or {}).get("rankScore") or 0)))
    ctx.save_tv(tv)
    update_state(ctx.chapter, ctx.verse, "review", "ok", eligible=len(eligible), blocked=len(variants) - len(eligible),
                 judgeQualified=judge_ok and rt_ok)
    if not eligible:
        print("  WARN  Review left no eligible variant; selection will refuse (fidelity gate).")
    return {"eligible": len(eligible), "blocked": len(variants) - len(eligible)}


# ── select (interactive unless --auto) + version JSONs ────────────────────────────────────────────────

def _parse_selection(user_input: str):
    from generate_text_variants import STRUCTURE_FLOWS
    ids, overrides = [], {}
    for entry in user_input.split(","):
        entry = entry.strip()
        if not entry:
            continue
        if ":" in entry:
            vid, ov = entry.rsplit(":", 1)
            vid, ov = vid.strip(), ov.strip()
            if ov in STRUCTURE_FLOWS:
                overrides[vid] = ov
            else:
                print(f"  WARN  Unknown structure override '{ov}' for {vid}, using default")
            ids.append(vid)
        else:
            ids.append(entry)
    return ids, overrides


@flow.node("select", deps=["review"], key=lambda c: (c.auto, c.auto_select, c.selected_ids))   # re-select: --force-node select
async def select(ctx: RunContext) -> Dict[str, Any]:
    """Which angles get produced. The Angle Fit judge (select_angles.py) scores every eligible variant for
    fit to THIS verse; code orders by (verse_fit, rankScore) and takes the top K (default 2)."""
    from fidelity import is_selectable, enforcing
    from create_version_jsons import create_version_jsons
    from creation_history import record_creations_batch
    from generate_text_variants import STRUCTURE_FLOWS
    from output_paths import normalize_angle
    import select_angles as sa

    tv = ctx.load_tv()
    base = ctx.load_base()
    vmap = {v["id"]: v for v in tv["variants"]}
    overrides: Dict[str, str] = {}

    # Angle fit: fanned out over eligible variants (one round trip); the ranking is recorded for audit.
    await asyncio.to_thread(sa.score_all, tv["variants"], base, 8)
    recommended, ranking = sa.choose(tv["variants"], base, ctx.auto_select)
    tv["selection"] = {"method": "angle_fit", "top": ctx.auto_select, "recommended": recommended, "ranking": ranking,
                       "promptHash": sa.FIT_HASH}
    ctx.save_tv(tv)
    print(f"  Angle fit (verse {base.get('_id')}):")
    for r in ranking:
        mark = "*" if r["id"] in recommended else " "
        why = "" if r["eligible"] else " (" + "; ".join(r["reasons"]) + ")"
        print(f"    {mark} {r['id']:22s} fit={r['verseFit']} rank={r['rankScore'] or 0:5.1f}{why}  {r['fitReason'][:80]}")

    if ctx.selected_ids:
        chosen = list(ctx.selected_ids)
    elif ctx.auto:
        chosen = recommended
        print(f"  [auto mode: top {ctx.auto_select} by verse fit, audience rank breaks ties]")
    else:
        await _script(ctx, "present_variants.py", "--chapter", ctx.chapter, "--verse", ctx.verse)
        print((ctx.logs_dir / "present_variants.log").read_text())
        print(f"\n  USER INTERACTION REQUIRED. Recommended: {', '.join(recommended) or '(none)'}")
        print("  Enter variant IDs (comma-separated), or press Enter to accept the recommendation.")
        print("  Add :dailyLife or :english to override the main content slide, e.g. psychology:dailyLife")
        try:
            user_input = await asyncio.to_thread(input, "  Selected variant IDs: ")
        except (EOFError, KeyboardInterrupt):
            raise RuntimeError("User canceled variant selection")
        chosen, overrides = _parse_selection(user_input) if user_input.strip() else (recommended, {})
    if not chosen:
        raise RuntimeError("No variants selected")
    blocked = [i for i in chosen if i in vmap and not is_selectable(vmap[i])]
    if blocked and enforcing():
        raise RuntimeError(f"Selected variant(s) are BLOCKED by the fidelity gate: {', '.join(blocked)}")
    if overrides:
        for v in tv["variants"]:
            if v["id"] in overrides:
                v["reelFlow"] = list(STRUCTURE_FLOWS[overrides[v["id"]]])
                v["reelStructure"] = "Relatable" if overrides[v["id"]] == "dailyLife" else "Teaching"
    tv["selection"]["chosen"] = chosen
    ctx.save_tv(tv)
    # select OWNS the angle directory set: stale angles from an earlier selection must not leak into QA/render
    import shutil
    keep = {normalize_angle(vmap[i].get("angle", i)) for i in chosen if i in vmap} | set(chosen)
    for a in ctx.angles():
        if a not in keep:
            shutil.rmtree(ctx.vdir / a, ignore_errors=True)
    if not await asyncio.to_thread(create_version_jsons, ctx.chapter, ctx.verse, chosen):
        raise RuntimeError("Failed to create version JSONs")
    record_creations_batch(ctx.chapter, ctx.verse, [{
        "angleSlug": normalize_angle(vmap[i].get("angle", i)), "strategy": vmap[i].get("hookStrategy", ""),
        "hookType": vmap[i].get("hookType", ""), "hookText": vmap[i].get("hookQuestion", "")} for i in chosen if i in vmap])
    try:
        # FIX (ARCHITECTURE audit B7): only record this as a human preference when a human actually
        # chose. In --auto mode `chosen` IS the machine's own recommendation; logging it here taught
        # the preference tracker to trust itself. --select is still a human decision (made out of band,
        # e.g. by the owner or a future reviewer UI), so it is still recorded.
        if not ctx.auto:
            await _script(ctx, "track_user_preferences.py", "--selected", ",".join(chosen))
    except RuntimeError as e:
        log.warning("track_user_preferences: %s", str(e).splitlines()[0])
    print(f"  PASS  Selected variants: {', '.join(chosen)}")
    return {"selected": ",".join(chosen), "fit": ",".join(str(r["verseFit"]) for r in ranking if r["id"] in chosen)}


# ── content QA gate (+ one repair round through the same helpers) ─────────────────────────────────────

@flow.node("qa_content", deps=["select"], key=lambda c: c.strict_qa,
           outputs=lambda c: [c.vdir / a / "qa-certificate.json" for a in c.angles()])
async def qa_content(ctx: RunContext) -> Dict[str, Any]:
    from create_version_jsons import create_version_jsons
    from fidelity import is_selectable
    import shutil
    args = ["--chapter", ctx.chapter, "--verse", ctx.verse] + (["--strict"] if ctx.strict_qa else [])
    rounds = 0
    while True:
        try:
            await _script(ctx, "qa_content.py", *args)
            break
        except RuntimeError as e:
            report = read_json(ctx.vdir / "qa-report.json", default={})
            failed = [a for a, d in report.get("angles", {}).items() if not d.get("certified")]
            if rounds >= 1 or not failed:
                raise RuntimeError(f"Content QA failed after {rounds} repair round(s). Fix the issues, re-run "
                                   f"qa_content.py, then re-run the pipeline (it resumes at qa_content). {e}") from e
            rounds += 1
            feedback = {a: [f"qa: {x}" for x in report["angles"][a].get("issues", [])][:12] for a in failed}
            print(f"  ...   QA repair: regenerating {len(failed)} failed angle(s): {', '.join(failed)}")
            ids = await _regenerate(ctx, failed, feedback, "qa-r1")
            await _rescreen(ctx, ids, label="qa-r1-screen")
            tv = ctx.load_tv()
            await _judge(ctx, [v for v in tv["variants"] if v["id"] in ids])
            ctx.save_tv(tv)
            vmap = {v["id"]: v for v in tv["variants"]}
            keep = [a for a in failed if a in vmap and is_selectable(vmap[a])]
            for a in set(failed) - set(keep):
                print(f"  WARN  QA repair: {a} still blocked after regeneration; removing it from this run")
                shutil.rmtree(ctx.vdir / a, ignore_errors=True)
            if keep:
                await asyncio.to_thread(create_version_jsons, ctx.chapter, ctx.verse, keep)
    certs = [a for a in ctx.angles() if (ctx.vdir / a / "qa-certificate.json").exists()]
    if not certs:
        raise RuntimeError("Content QA certified no angle")
    print(f"  PASS  Content QA passed, certificates written ({len(certs)} angle(s))")
    return {"certified": len(certs), "repair_rounds": rounds}


# ── visual branch ──────────────────────────────────────────────────────────────────────────────────────

@flow.node("image_prompts", deps=["qa_content"],
           outputs=lambda c: [c.vdir / f"image-prompts-{a}.json" for a in c.angles()])
async def image_prompts(ctx: RunContext) -> Dict[str, Any]:
    await _script(ctx, "generate_image_prompts.py", "--chapter", ctx.chapter, "--verse", ctx.verse)
    n = sum(len(read_json(ctx.vdir / f"image-prompts-{a}.json", default=[])) for a in ctx.angles())
    return {"angles": len(ctx.angles()), "prompts": n}


@flow.node("visual_editor", deps=["image_prompts"], policy=Policy.ADVISORY, key=lambda c: c.skip_panel)
async def visual_editor(ctx: RunContext) -> Dict[str, Any]:
    if ctx.skip_panel:
        return {"skipped": "--skip-panel"}
    from visual_editor import edit_file
    base = ctx.load_base()
    jobs = [(a, ctx.vdir / f"image-prompts-{a}.json", read_json(ctx.vdir / a / "gita_verse.json"))
            for a in ctx.angles() if (ctx.vdir / f"image-prompts-{a}.json").exists()]
    results = await asyncio.gather(*(asyncio.to_thread(edit_file, pf, base, ad, True) for _, pf, ad in jobs))
    out = [{"angle": a, **r} for (a, _, _), r in zip(jobs, results)]
    atomic_write_json(ctx.vdir / "visual-editor-review.json", {"at": datetime.now().isoformat(), "results": out})
    return {"edited_files": len(out), "rewrites": sum(r.get("rewrites", 0) for r in out),
            "violations": sum(r.get("violations", 0) for r in out)}


@flow.node("captions", deps=["image_prompts"], policy=Policy.ADVISORY)
async def captions(ctx: RunContext) -> Dict[str, Any]:
    # Needs only certified text, but is sequenced AFTER image_prompts on purpose: both write into the
    # angle's gita_verse.json (captions → `instagram` block; image_prompts → `_visualStyle`/`_krishnaTradition`
    # and arm-driven style), and two concurrent read-modify-writes of one file lose one of them — which
    # showed up as "no instagram.caption" at publish time in the loop verification. Cost: ~0.3 s.
    await _script(ctx, "generate_instagram_caption.py", "--chapter", ctx.chapter, "--verse", ctx.verse, "--json")
    return {"written": "instagram-captions.md"}


def _angles_in_rank_order(ctx: RunContext) -> List[str]:
    """Produce the best-fitting angle first, so the reel most likely to be posted is ready earliest."""
    from output_paths import normalize_angle
    present = ctx.angles()
    try:
        tv = ctx.load_tv()
        vmap = {v["id"]: v for v in tv["variants"]}
        order = [normalize_angle(vmap[i].get("angle", i)) for i in (tv.get("selection") or {}).get("chosen", []) if i in vmap]
        return [a for a in order if a in present] + [a for a in present if a not in order]
    except Exception:  # noqa: BLE001
        return present


@flow.node("assets", deps=["visual_editor", "captions"],
           key=lambda c: (c.skip_images, c.skip_render, c.full_mode, c.vision_qa), timeout=5 * 3600)
async def assets(ctx: RunContext) -> Dict[str, Any]:
    """Per angle: images (one generation at a time, by design) → image QA (vision, fanned out) → targeted
    regeneration of rejected images → render (node API, one browser) → render QA. Angle N's review/render run
    while angle N+1's images generate, so only the last angle's render is on the critical path (PERF I2, Q1, R7)."""
    import time as _t
    from .images import generate_images_for_angle
    from .render import render_angle
    order = _angles_in_rank_order(ctx)
    image_lock = asyncio.Lock()                       # exactly one image generation at a time (Gemini web)
    timings: Dict[str, Dict[str, float]] = {"images": {}, "image_qa": {}, "render": {}}
    notes: Dict[str, Any] = {}

    async def review(a: str) -> Dict[str, Any]:
        import qa_image_vision as qiv
        return await asyncio.to_thread(qiv.review_angle, ctx.chapter, ctx.verse, a, ctx.vision_qa, 8)

    async def produce(a: str) -> Dict[str, Any]:
        out: Dict[str, Any] = {"angle": a}
        if not ctx.skip_images:
            t0 = _t.perf_counter()
            rep = await review(a)
            if rep["failed"]:
                print(f"  ...   image QA {a}: regenerating {len(rep['failed'])} rejected image(s): {', '.join(rep['failed'])}")
                async with image_lock:
                    await _script(ctx, "generate_daily_images.py", "--sequential", "--chapter", ctx.chapter, "--verse", ctx.verse,
                                  "--versions", a, "--only", ",".join(rep["failed"]), timeout=3600,
                                  log_name=f"generate_daily_images-{a}-repair")
                rep = await review(a)
                if rep["failed"]:
                    print(f"  WARN  image QA {a}: still rejected after regeneration: {', '.join(rep['failed'])} (advisory)")
            timings["image_qa"][a] = round(_t.perf_counter() - t0, 1)
            out["image_qa_failed"] = len(rep["failed"])
        if not ctx.skip_render:
            t1 = _t.perf_counter()
            r = await render_angle(ctx, a)
            timings["render"][a] = round(_t.perf_counter() - t1, 1)
            out.update(r)
        else:
            out["ok"] = True
        return out

    tasks: List[asyncio.Task] = []
    for a in order:
        if not ctx.skip_images:
            t0 = _t.perf_counter()
            async with image_lock:
                notes[a] = await generate_images_for_angle(ctx, a, _script)
            timings["images"][a] = round(_t.perf_counter() - t0, 1)
        tasks.append(asyncio.create_task(produce(a)))
    results = await asyncio.gather(*tasks) if tasks else []
    failed = [r["angle"] for r in results if not r.get("ok")]
    if failed:
        raise RuntimeError(f"render failed for: {', '.join(failed)} (see {ctx.logs_dir})")
    return {"angles": len(order), "order": ",".join(order),
            "images_present": sum(n.get("images", 0) for n in notes.values()),
            "image_qa_rejected": sum(r.get("image_qa_failed", 0) for r in results),
            "rendered": sum(1 for r in results if r.get("ok") and not ctx.skip_render),
            "render_qa_pass": sum(1 for r in results if (r.get("qa") or {}).get("pass")),
            "skipped": ",".join(x for x, f in (("images", ctx.skip_images), ("render", ctx.skip_render)) if f) or "-",
            "timings": timings}


@flow.node("qa_render", deps=["assets"], policy=Policy.ADVISORY, key=lambda c: (c.skip_render, c.with_thumbnails))
async def qa_render(ctx: RunContext) -> Dict[str, Any]:
    """Per-angle render QA already ran inside render_angle; here: fill gaps, aggregate, build review.html."""
    if not ctx.skip_render:
        done = {r.get("angle") for r in read_json(ctx.vdir / "render-qa.json", default={}).get("angles", [])}
        for a in ctx.angles():
            if a not in done:
                try:
                    await _script(ctx, "qa_render.py", "--chapter", ctx.chapter, "--verse", ctx.verse, "--angle", a,
                                  *(["--thumbnails"] if ctx.with_thumbnails else []), log_name=f"qa_render-{a}")
                except RuntimeError as e:
                    log.warning("qa_render %s: %s", a, str(e).splitlines()[0])
    from build_review_page import build
    page = await asyncio.to_thread(build, ctx.chapter, ctx.verse)
    rep = read_json(ctx.vdir / "render-qa.json", default={"angles": []})
    bad = [r["angle"] for r in rep.get("angles", []) if not r.get("pass")]
    print(f"  Review page: {page}")
    if bad:
        raise RuntimeError(f"render QA issues for: {', '.join(bad)} (see review.html)")
    return {"review": str(page), "angles_checked": len(rep.get("angles", []))}


@flow.node("commit", deps=["qa_render"])   # idempotent (advance_tracker_past_unit recomputes from ch/vs); --force-node commit to redo
async def commit(ctx: RunContext) -> Dict[str, Any]:
    """Tracker commit: only now, so a failed run never skips a verse."""
    from verse_context import update_state
    hooks = []
    for a in ctx.angles():
        d = read_json(ctx.vdir / a / "gita_verse.json", default={})
        hooks.append(f"  {a}: {d.get('hookQuestion', d.get('hookShort', '(no hook)'))}")
    print("\n" + "=" * 60 + "\n  Ready to Post!\n" + "=" * 60 + "\n" + "\n".join(hooks) + "\n" + "=" * 60)
    if ctx.explicit_verse:
        print("  ...   Explicit --chapter/--verse run: tracker left untouched")
        return {"tracker": "untouched"}
    await _script(ctx, "fetch_gita_verse.py", "--commit-tracker", "--chapter", ctx.chapter, "--verse", ctx.verse,
                  log_name="commit_tracker")
    update_state(ctx.chapter, ctx.verse, "tracker_commit", "ok")
    print(f"  PASS  All assets ready. Files in: {ctx.vdir}/{{angle}}/   Caption: {ctx.vdir}/instagram-captions.md")
    return {"tracker": "advanced"}


# ── publish (HLD §4.1) ────────────────────────────────────────────────────────────────────────────────
#
# Off by default (backward compatible with every existing caller/test). With --publish: for each angle
# in selection order, build a post manifest, run guard.preflight (certificate, gate qualification,
# fidelity mode, kill switch), then either post immediately (--publish-now) or enqueue for
# scripts/ops/publish_slot_tick.py. A failed preflight HOLDS that angle's slot — it never falls back to
# posting something else, and it never fails the other angle.

@flow.node("publish", deps=["commit"], policy=Policy.GATE, key=lambda c: (c.publish, c.publish_now, tuple(c.publish_slots)))
async def publish(ctx: RunContext) -> Dict[str, Any]:
    if not ctx.publish:
        return {"skipped": "--publish not set"}
    from publish.instagram import PublishHeld, publish_angle
    from publish.manifest import ManifestError
    angles = _angles_in_rank_order(ctx)
    slots = ctx.publish_slots or ["06:00"]
    results: Dict[str, Any] = {}
    held = []
    for i, a in enumerate(angles):
        slot = slots[i % len(slots)]
        pair_id = f"{ctx.chapter}.{ctx.verse}@{date.today().isoformat()}" if len(angles) > 1 else None
        try:
            manifest = await asyncio.to_thread(
                publish_angle, ctx.chapter, ctx.verse, a, slot=slot, now=ctx.publish_now,
                pair_id=pair_id, pair_order=i + 1 if pair_id else None)
            results[a] = {"status": "posted" if manifest.get("mediaId") else "queued", "mediaId": manifest.get("mediaId"), "slot": slot}
            print(f"  {'PASS' if manifest.get('mediaId') else '...'}  publish {a}: "
                 f"{'posted ' + str(manifest.get('mediaId')) if manifest.get('mediaId') else 'queued for ' + slot}")
        except (PublishHeld, ManifestError) as e:
            # a manifest that cannot be built is a hold for THIS angle, never a crash that skips the other angle
            held.append(a)
            results[a] = {"status": "held", "reason": str(e), "slot": slot}
            print(f"  WARN  publish {a}: HELD ({e})")
    if held and len(held) == len(angles):
        raise RuntimeError(f"publish held for every angle: {', '.join(held)} (see {{angle}}/publish-hold.json)")
    return {"angles": results}


# ── entry points ───────────────────────────────────────────────────────────────────────────────────────

def make_llm(max_concurrency: int = 12) -> AsyncLLM:
    if os.environ.get("GITA_LLM_BACKEND", "cli").lower() == "anthropic":
        from .llm import AnthropicBackend
        backend = AnthropicBackend()
        judge = AnthropicBackend(model=os.environ["GITA_JUDGE_MODEL"]) if os.environ.get("GITA_JUDGE_MODEL") else None
    else:
        backend = CliBackend.from_env("CLAUDE_CMD", "claude -p")
        judge = CliBackend.from_env("JUDGE_CMD", "claude -p") if os.environ.get("JUDGE_CMD") else None
    return AsyncLLM(backend, judge_backend=judge, max_concurrency=max_concurrency,
                    max_calls=int(os.environ.get("GITA_LLM_BUDGET", "600")))


def establish_identity(chapter: Optional[int], verse: Optional[int]) -> tuple[int, int, bool]:
    """Explicit args win. Otherwise run the fetch in tracker mode (no advance) to learn today's verse."""
    if chapter and verse:
        return chapter, verse, True
    import subprocess
    from verse_context import current_verse_from_latest
    r = subprocess.run([sys.executable, str(SCRIPTS_DIR / "fetch_gita_verse.py"), "--no-advance"],
                       capture_output=True, text=True, cwd=PROJECT_ROOT)
    if r.returncode != 0:
        raise SystemExit(f"Verse fetch failed; a stale verse must never be reused.\n{r.stdout[-800:]}{r.stderr[-800:]}")
    cv = current_verse_from_latest()
    if not cv:
        raise SystemExit("Fetch succeeded but latest_gita_verse.json has no chapter/verse.")
    return cv[0], cv[1], False


def resolve_targets(stop_after: Optional[str], manual_prompt_review: bool) -> Optional[List[str]]:
    if manual_prompt_review:
        return ["visual_editor", "captions"]
    if not stop_after:
        return None
    return [STEP_ALIASES.get(stop_after, stop_after)]


async def run_pipeline(ctx: RunContext, *, targets: Optional[List[str]] = None, force: List[str] = (),
                       dry_run: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    install_sync_bridge(ctx.llm, loop)
    ctx.vdir.mkdir(parents=True, exist_ok=True)
    results = await flow.run(ctx, manifest_path=ctx.vdir / "flow-manifest.json", targets=targets,
                             force=force, dry_run=dry_run)
    return {"nodes": {k: {"status": r.status, "elapsed": round(r.elapsed, 2), "error": r.error} for k, r in results.items()},
            "llm": ctx.llm.telemetry.summary()}


def write_health(ctx: RunContext, summary: Dict[str, Any], total: float, ok: bool) -> None:
    from output_paths import OUTPUT_DIR
    health = {"date": date.today().isoformat(), "chapter": ctx.chapter, "verse": ctx.verse,
              "status": "ok" if ok else "failed", "completedAt": datetime.now().isoformat(),
              "totalElapsed": round(total, 1),
              "steps": {k: v["elapsed"] for k, v in summary["nodes"].items() if v["status"] == "ok"},
              "llm": summary["llm"]}
    try:
        atomic_write_json(OUTPUT_DIR / "pipeline-health.json", health)
    except Exception:  # noqa: BLE001
        pass
