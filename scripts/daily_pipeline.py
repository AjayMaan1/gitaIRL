#!/usr/bin/env python3
"""
Gita Daily Pipeline — CLI over the async DAG in scripts/flow/.

    python3 scripts/daily_pipeline.py                    # today's verse (tracker), interactive selection
    python3 scripts/daily_pipeline.py --auto             # auto-select top 4 eligible variants
    python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto
    python3 scripts/daily_pipeline.py --stop-after content-qa      # legacy step names still accepted
    python3 scripts/daily_pipeline.py --dry-run          # plan: which nodes would run / be skipped
    python3 scripts/daily_pipeline.py --graph            # mermaid of the DAG

Resume: just re-run. Every node is fingerprinted (version + inputs + upstream); finished nodes are skipped,
the first unfinished one runs, everything downstream follows. `--resume-from` is accepted and ignored.
`--force-node review` re-runs one node and everything downstream.

Failure policy lives on the node (GATE cancels downstream, ADVISORY continues). Fidelity gates are GATE and
are never bypassed by --force-ops.

Exit codes: 0 success · 1 a GATE node failed · 2 usage / identity error
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from flow.dag import Policy  # noqa: E402
from flow.pipeline import (  # noqa: E402
    STEP_ALIASES, RunContext, establish_identity, flow, make_llm, resolve_targets, run_pipeline, write_health,
)
from fidelity import mode as _fidelity_mode  # noqa: E402

BOLD, DIM, CYAN, GREEN, RED, YELLOW, RESET = "\033[1m", "\033[2m", "\033[96m", "\033[92m", "\033[91m", "\033[93m", "\033[0m"
LEGACY_STEPS = list(STEP_ALIASES)


class _Console(logging.Handler):
    """DAG events → stdout in the old PASS/FAIL style (tests and humans read stdout)."""
    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        tag = msg.split()[0] if msg else ""
        color = {"OK": GREEN, "SKIP": DIM, "FAIL": RED, "WARN": YELLOW, "START": CYAN, "PLAN": DIM}.get(tag, "")
        print(f"{color}{msg}{RESET}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Gita Daily pipeline orchestrator (async DAG)")
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--auto", action="store_true",
                    help="accept the Angle Fit judge's top-K recommendation without asking (zero manual steps)")
    ap.add_argument("--select", type=str, help="comma-separated variant ids to render (skips the prompt)")
    ap.add_argument("--top", type=int, default=None,
                    help="how many angles get images + render (default: reviewers.json selection.top = 2)")
    ap.add_argument("--stop-after", choices=LEGACY_STEPS + sorted(flow.nodes), metavar="STEP",
                    help="stop after this step/node (legacy step names accepted)")
    ap.add_argument("--resume-from", metavar="STEP", help="(ignored: resume is automatic by fingerprint)")
    ap.add_argument("--force-node", type=str, default="", help="comma-separated nodes to re-run even if unchanged")
    ap.add_argument("--force", "--force-ops", dest="force_ops", action="store_true",
                    help="continue past OPERATIONAL blocks (calendar). Never bypasses fidelity gates.")
    ap.add_argument("--dry-run", action="store_true", help="show the plan without executing")
    ap.add_argument("--graph", action="store_true", help="print the DAG as mermaid and exit")
    ap.add_argument("--report", nargs="?", const=10, type=int, metavar="N",
                    help="print the time breakdown of the last N runs (output/run-history.jsonl) and exit")
    ap.add_argument("--full-mode", action="store_true", help="12 variants; 4 watermark attempts per image")
    ap.add_argument("--include-created", action="store_true", help="regenerate angles already in creation history")
    ap.add_argument("--skip-panel", action="store_true", help="skip the visual editor (image prompt review)")
    ap.add_argument("--with-research", action="store_true", help="also write verse-research.md (study aid)")
    ap.add_argument("--manual-prompt-review", action="store_true", help="stop before image generation to edit prompts")
    ap.add_argument("--strict-content-qa", action="store_true", help="treat content QA warnings as errors")
    ap.add_argument("--with-thumbnails", action="store_true", help="extract thumbnails during render QA")
    ap.add_argument("--skip-final-cut", action="store_true", help="(accepted; final_cut_review is not in the chain)")
    ap.add_argument("--no-vision-qa", action="store_true", help="skip the vision LLM review of images / contact sheets")
    ap.add_argument("--skip-images", action="store_true", help="CI: skip Gemini image generation")
    ap.add_argument("--skip-render", action="store_true", help="CI: skip Remotion render + render QA")
    ap.add_argument("--concurrency", type=int, default=12, help="max in-flight LLM calls across the whole run")
    ap.add_argument("--publish", action="store_true",
                    help="enqueue certified angles for publishing (HLD publish node); off by default")
    ap.add_argument("--publish-now", action="store_true",
                    help="implies --publish; post immediately instead of enqueuing for the slot timer "
                         "(manual runs / testing only — production should let the slot timer post)")
    ap.add_argument("--publish-slots", type=str, default="06:00,19:00",
                    help="comma-separated HH:MM slots, one per angle in selection order (cycles if fewer slots than angles)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    if args.graph:
        print(flow.mermaid())
        return 0
    if args.report is not None:
        from flow.report import print_report
        print_report(args.report)
        return 0
    if bool(args.chapter) != bool(args.verse):
        print(f"{RED}--chapter and --verse must be given together{RESET}")
        return 2

    try:
        chapter, verse, explicit = establish_identity(args.chapter, args.verse)
    except SystemExit as e:
        print(f"{RED}{e}{RESET}")
        return 2

    from reviewers import registry
    top = args.top or int((registry().get("selection") or {}).get("top", 2))
    ctx = RunContext(
        chapter, verse, make_llm(args.concurrency),
        auto=args.auto or bool(args.select), auto_select=top, full_mode=args.full_mode,
        include_created=args.include_created, strict_qa=args.strict_content_qa, skip_panel=args.skip_panel,
        with_research=args.with_research, with_thumbnails=args.with_thumbnails, force_ops=args.force_ops,
        skip_images=args.skip_images, skip_render=args.skip_render, explicit_verse=explicit,
        vision_qa=not args.no_vision_qa,
        selected_ids=[s.strip() for s in args.select.split(",") if s.strip()] if args.select else None,
        publish=args.publish or args.publish_now, publish_now=args.publish_now,
        publish_slots=[s.strip() for s in args.publish_slots.split(",") if s.strip()],
    )

    ctx.vdir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if args.verbose else logging.INFO)
    fh = logging.FileHandler(ctx.vdir / "pipeline.log")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s", "%H:%M:%S"))
    root.addHandler(fh)
    root.addHandler(_Console())

    print(f"\n{BOLD}{CYAN}Gita Daily Pipeline{RESET}  {DIM}(async DAG){RESET}")
    print(f"{DIM}Verse: BG {chapter}.{verse}  |  Output: {ctx.vdir}  |  Fidelity: {_fidelity_mode()}  |  "
          f"Log: {ctx.vdir / 'pipeline.log'}{RESET}")
    if args.resume_from:
        print(f"{DIM}--resume-from is no longer needed: finished nodes are skipped automatically{RESET}")
    if args.dry_run:
        print(f"{YELLOW}DRY RUN: no scripts will be executed{RESET}")
    print()

    targets = resolve_targets(args.stop_after, args.manual_prompt_review)
    force = [f.strip() for f in args.force_node.split(",") if f.strip()]
    t0 = time.perf_counter()
    summary = asyncio.run(run_pipeline(ctx, targets=targets, force=force, dry_run=args.dry_run))
    total = time.perf_counter() - t0

    failed_gates = [n for n, r in summary["nodes"].items() if r["status"] == "failed" and flow.nodes[n].policy is Policy.GATE]
    ok = not failed_gates

    print(f"\n{BOLD}Timing{RESET}\n{'=' * 44}")
    for name, r in summary["nodes"].items():
        if r["status"] in ("ok", "failed") and r["elapsed"] > 0:
            bar = "#" * max(1, int(r["elapsed"] / 2))
            print(f"  {name:<16} {r['elapsed']:>7.1f}s  {DIM}{bar}{RESET}")
    llm = summary["llm"]
    print(f"  {'TOTAL':<16} {total:>7.1f}s   LLM calls={llm['calls']} failures={llm['failures']} "
          f"max in-flight={llm['max_in_flight']} llm-seconds={llm['wall_seconds_in_llm']}")
    if args.stop_after and ok:
        print(f"\n{DIM}Stopped after step '{args.stop_after}' (--stop-after){RESET}")
    if args.manual_prompt_review and ok:
        print(f"\n{YELLOW}MANUAL PROMPT REVIEW: edit {ctx.vdir}/image-prompts-*.json, then re-run the same command "
              f"without --manual-prompt-review (resumes at images).{RESET}")
    if not ok:
        for n in failed_gates:
            print(f"\n{RED}FAIL {n}: {summary['nodes'][n]['error']}{RESET}")
    if not args.dry_run:
        from flow.report import append_history, build_record
        append_history(build_record(ctx, summary, total, ok))
        if not args.stop_after:
            write_health(ctx, summary, total, ok)
    logging.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
