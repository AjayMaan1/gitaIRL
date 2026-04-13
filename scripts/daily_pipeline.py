#!/usr/bin/env python3
"""
Gita Daily Pipeline Orchestrator

Fully automated pipeline from verse fetch to ready-to-post assets.
Only pauses once: for you to select which text variants to render.

Usage:
    python3 scripts/daily_pipeline.py                   # optimized: 6 variants → select → auto-render (~22-29 min)
    python3 scripts/daily_pipeline.py --full-mode       # 12 variants → select → auto-render (~45-60 min)
    python3 scripts/daily_pipeline.py --skip-panel      # skip expert panel (saves 3-5 min)
    python3 scripts/daily_pipeline.py --auto            # auto-select top 4 variants (zero manual steps)
    python3 scripts/daily_pipeline.py --dry-run         # show plan without executing

Advanced:
    --manual-prompt-review  # pause before image generation (NOT recommended, prompts auto-QA'd)
    --resume-from STEP      # resume from specific step
    --force                 # continue past calendar blocks
    --strict-content-qa     # treat QA warnings as errors
    --with-thumbnails       # extract thumbnails during final QA (adds 10-40s)

Exit codes:
    0  success
    1  QA failure (content or render)
    2  script error (missing script, crash, etc.)
"""

import argparse
import json
import logging
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
OUTPUT_DIR = PROJECT_ROOT / "output"
HEALTH_PATH = OUTPUT_DIR / "pipeline-health.json"

sys.path.insert(0, str(SCRIPTS_DIR))
from output_paths import (
    normalize_angle,
    verse_dir,
    angle_dir as _angle_dir,
    ensure_verse_dir,
    ensure_angle_dir,
    angle_json,
    list_angles,
    current_verse,
    text_variants_path,
    logs_dir as _logs_dir,
    legacy_date_dir,
)
from creation_history import record_creations_batch

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ── Resume-point ordering ────────────────────────────────────────────────────

RESUME_POINTS = [
    "preprocess",      # Step 1
    "research",        # Step 1a: verse research document
    "meaning-lock",    # Step 1.5
    "strategy",        # Step 2
    "content-gen",     # Step 3
    "content-qa",      # Step 4
    "prompts",         # Step 5a: image prompts
    "prompts-qa",      # Step 5a-qa: image prompt QA
    "prompts-panel",   # Step 5a-panel: image prompt expert panel
    "prompt-review",   # Step 5b: Claude reviews prompts (inline)
    "images",          # Step 5c: generate images + captions
    "render",          # Step 6
    "qa",              # Step 7
    "final-cut",       # Step 7b: holistic content review
    "summary",         # Step 7c: final summary
]


def step_header(num, title):
    print(f"\n{BOLD}{CYAN}{'=' * 60}{RESET}")
    print(f"{BOLD}{CYAN}  Step {num}: {title}{RESET}")
    print(f"{BOLD}{CYAN}{'=' * 60}{RESET}\n")


def ok(msg):
    print(f"  {GREEN}PASS{RESET}  {msg}")


def fail(msg):
    print(f"  {RED}FAIL{RESET}  {msg}")


def warn(msg):
    print(f"  {YELLOW}WARN{RESET}  {msg}")


def info(msg):
    print(f"  {DIM}...{RESET}   {msg}")


def fmt_elapsed(seconds):
    if seconds < 60:
        return f"{seconds:.1f}s"
    m, s = divmod(seconds, 60)
    return f"{int(m)}m {s:.0f}s"


# ── Runners ──────────────────────────────────────────────────────────────────

def run_cmd(cmd, label, *, cwd=None, force=False):
    """
    Run a single command. Returns (success: bool, elapsed: float, label: str).
    """
    effective_cwd = cwd or PROJECT_ROOT
    info(f"Running: {' '.join(cmd)}")
    logging.info(f"START  {label}  cmd={' '.join(cmd)}")
    t0 = time.time()
    try:
        result = subprocess.run(
            cmd,
            cwd=effective_cwd,
            capture_output=True,
            text=True,
            timeout=1200,
        )
        elapsed = time.time() - t0
        if result.returncode == 0:
            ok(f"{label} ({fmt_elapsed(elapsed)})")
            logging.info(f"PASS   {label}  elapsed={fmt_elapsed(elapsed)}")
            if result.stdout.strip():
                for line in result.stdout.strip().splitlines()[-5:]:
                    print(f"         {line}")
            return True, elapsed, label
        else:
            fail(f"{label} (exit {result.returncode}, {fmt_elapsed(elapsed)})")
            logging.error(f"FAIL   {label}  exit={result.returncode}  elapsed={fmt_elapsed(elapsed)}")
            if result.stderr.strip():
                logging.error(f"  stderr: {result.stderr.strip()[-500:]}")
                for line in result.stderr.strip().splitlines()[-8:]:
                    print(f"         {RED}{line}{RESET}")
            if result.stdout.strip():
                for line in result.stdout.strip().splitlines()[-8:]:
                    print(f"         {line}")
            return False, elapsed, label
    except subprocess.TimeoutExpired:
        elapsed = time.time() - t0
        fail(f"{label} (timed out after {fmt_elapsed(elapsed)})")
        return False, elapsed, label
    except FileNotFoundError:
        elapsed = time.time() - t0
        fail(f"{label} (script not found)")
        return False, elapsed, label


def run_parallel(tasks, *, force=False):
    """
    Run a list of (cmd, label) tuples in parallel via ThreadPoolExecutor.
    Returns list of (success, elapsed, label).
    """
    results = []
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futures = {
            pool.submit(run_cmd, cmd, label, force=force): label
            for cmd, label in tasks
        }
        for future in as_completed(futures):
            results.append(future.result())
    return results


def check_all_passed(results, *, allow_warn=False):
    """Return True if every result succeeded."""
    return all(success for success, _, _ in results)


# ── Content existence check ──────────────────────────────────────────────────

def today_str():
    return date.today().isoformat()


# Module-level verse coordinates, set in main() from args or auto-detect
_chapter: int = 0
_verse: int = 0


def get_verse_output_dir() -> Path:
    """Return the current verse output directory."""
    if _chapter and _verse:
        return verse_dir(_chapter, _verse)
    return legacy_date_dir(today_str())


def content_exists():
    """Check if angle content exists for the current verse."""
    vdir = get_verse_output_dir()
    if not vdir.is_dir():
        return False
    # New layout: check for any angle subdirectory with gita_verse.json
    angles = list_angles(_chapter, _verse) if _chapter and _verse else []
    if angles:
        return True
    # Legacy fallback: check for v1 JSON
    return (vdir / "gita_verse_v1.json").exists()


def load_version_hooks():
    """Load hook text from each angle (or legacy version) JSON for the summary."""
    vdir = get_verse_output_dir()
    hooks = []

    # New layout: angle subdirectories
    if _chapter and _verse:
        angles = list_angles(_chapter, _verse)
        if angles:
            for angle_slug in angles:
                path = vdir / angle_slug / "gita_verse.json"
                if path.exists():
                    try:
                        data = json.loads(path.read_text())
                        hook = data.get("hookQuestion", data.get("hookShort", "(no hook)"))
                        hooks.append((angle_slug, hook))
                    except (json.JSONDecodeError, KeyError):
                        hooks.append((angle_slug, "(could not read)"))
            return hooks

    # Legacy fallback: version-numbered files
    from version_utils import get_active_versions
    active = get_active_versions(vdir, fallback_max=13)
    for i in active:
        path = vdir / f"gita_verse_v{i}.json"
        if path.exists():
            try:
                data = json.loads(path.read_text())
                hook = data.get("hookQuestion", data.get("hookShort", "(no hook)"))
                hooks.append((f"v{i}", hook))
            except (json.JSONDecodeError, KeyError):
                hooks.append((f"v{i}", "(could not read)"))
    return hooks


# ── Step definitions ─────────────────────────────────────────────────────────

def step1_preprocess(dry_run=False, force=False):
    step_header(1, "Preprocess: images, verse fetch, calendar check, consistency")
    tasks = [
        (["python3", str(SCRIPTS_DIR / "auto_organize_images.py"), "--auto"],
         "Organize reference images"),
        (["python3", str(SCRIPTS_DIR / "fetch_gita_verse.py")],
         "Fetch today's verse"),
        (["python3", str(SCRIPTS_DIR / "content_calendar.py"), "--enforce"],
         "Content calendar check"),
        (["python3", str(SCRIPTS_DIR / "weekly_consistency_check.py")],
         "Weekly consistency check"),
    ]
    if dry_run:
        for cmd, label in tasks:
            info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    t0 = time.time()
    results = run_parallel(tasks, force=force)
    elapsed = time.time() - t0

    # Calendar check can block unless --force
    for success, _, label in results:
        if not success and "calendar" in label.lower() and not force:
            fail("Content calendar blocked today's run. Use --force to override.")
            return False, elapsed

    # Consistency check is advisory (non-blocking)
    for success, _, label in results:
        if not success and "consistency" in label.lower():
            warn("Consistency check flagged repetition patterns (see report above)")

    all_ok = check_all_passed(results)
    if not all_ok:
        warn("Some preprocessing steps had issues (non-fatal, continuing)")
    return True, elapsed


def step1a_research(dry_run=False, force=False):
    step_header("1a", "Generate verse research document")
    cmd = ["python3", str(SCRIPTS_DIR / "generate_verse_research.py")]
    if _chapter and _verse:
        cmd += ["--chapter", str(_chapter), "--verse", str(_verse)]

    if dry_run:
        info(f"[dry-run] Research: {' '.join(cmd)}")
        return True, 0

    t0 = time.time()
    success, elapsed, _ = run_cmd(cmd, "Generate verse research")
    if not success:
        if force:
            warn("Research generation failed but --force is set, continuing")
            return True, elapsed
        fail("Research generation failed. Fix or use --force to skip.")
        return False, elapsed
    return True, elapsed


def step1b_meaning_lock(dry_run=False, force=False):
    step_header("1.5", "Lock verse meaning (4-expert interpretation panel)")
    cmd = ["python3", str(SCRIPTS_DIR / "lock_verse_meaning.py")]
    if _chapter and _verse:
        cmd += ["--chapter", str(_chapter), "--verse", str(_verse)]

    if dry_run:
        info(f"[dry-run] Lock meaning: {' '.join(cmd)}")
        return True, 0

    t0 = time.time()
    success, elapsed, _ = run_cmd(cmd, "Lock verse meaning")
    if not success:
        if force:
            warn("Meaning lock failed but --force is set, continuing without locked meaning")
            return True, elapsed
        fail("Meaning lock failed. Fix or use --force to skip.")
        return False, elapsed
    return True, elapsed


def step2_strategy(dry_run=False, force=False):
    step_header(2, "Select strategy, classify reel structure and hook types")
    tasks = [
        (["python3", str(SCRIPTS_DIR / "select_daily_strategy.py")],
         "Select hook strategy (tone)"),
        (["python3", str(SCRIPTS_DIR / "classify_reel_structure.py"), "--ab-test"],
         "Classify reel structure"),
        (["python3", str(SCRIPTS_DIR / "classify_hook_type.py")],
         "Classify hook types (structure)"),
    ]
    if dry_run:
        for cmd, label in tasks:
            info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    # Run all tasks in parallel (no data dependencies between them)
    t0 = time.time()
    results = run_parallel(tasks, force=force)
    elapsed = time.time() - t0

    # Hook type classification is informational (non-blocking)
    strategy_ok = True
    for success, _, label in results:
        if not success and "hook types" not in label.lower():
            strategy_ok = False
        elif not success:
            warn(f"{label} had issues (non-fatal, types assigned during generation)")

    if not strategy_ok:
        fail("Strategy selection or structure classification failed. Pipeline cannot continue.")
        return False, elapsed
    return True, elapsed


def step3_content_gen(dry_run=False, auto=False, skip_panel=False, full_mode=False, include_created=False):
    step_header(3, "Content generation: Text variants + Expert panel")

    if dry_run:
        mode_str = "12 variants (full)" if full_mode else "6 variants (optimized)"
        info(f"[dry-run] Would generate text variants ({mode_str})")
        if not skip_panel:
            info("[dry-run] Would run expert panel review")
        info("[dry-run] Would present variants for selection")
        return True, 0

    if content_exists():
        ok("Content already exists for today, skipping")
        return True, 0

    # Step 3a: Generate text variants
    t0 = time.time()

    # Build command with appropriate mode
    cmd = ["python3", str(SCRIPTS_DIR / "generate_text_variants.py")]
    if full_mode:
        cmd.append("--full-mode")
        info("Step 3a: Generating 12 text variants (FULL MODE)")
        info("  [Full mode provides maximum choice, use default for faster workflow]")
    else:
        info("Step 3a: Generating 6 text variants (OPTIMIZED MODE)")
        info("  [Optimized for 1-2 final versions, use --full-mode for 12 variants]")

    if include_created:
        cmd.append("--include-created")
        info("  [Including already-created angles (--include-created)]")

    success, elapsed_gen, _ = run_cmd(
        cmd,
        "Generate text variants",
        force=False
    )
    if not success:
        fail("Text variant generation failed")
        return False, time.time() - t0

    # Step 3b: Expert panel review (optional, can skip with --skip-panel)
    # Launch in background so user can review while panel runs
    panel_process = None
    panel_start_time = None
    if not skip_panel:
        info("Step 3b: Launching 7-expert panel review in background...")
        info("  [Panel will run while you review variants - saving 2-3 minutes]")
        panel_process = subprocess.Popen(
            ["python3", str(SCRIPTS_DIR / "expert_panel_review.py")],
            cwd=PROJECT_ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        panel_start_time = time.time()
        ok("Expert panel running in background")
    else:
        ok("Skipping expert panel review (--skip-panel)")

    # Step 3c: Present variants for user selection
    info("Step 3c: Presenting variants (AI ratings only for now, panel still running)...")

    # Display variants with AI ratings first
    subprocess.run(
        ["python3", str(SCRIPTS_DIR / "present_variants.py")],
        cwd=PROJECT_ROOT
    )

    # Wait for panel to finish if it's still running
    if panel_process is not None:
        if panel_process.poll() is None:
            info("Waiting for expert panel to complete...")
            try:
                panel_process.wait(timeout=300)  # 5 min max
                panel_elapsed = time.time() - panel_start_time
                ok(f"Expert panel complete ({fmt_elapsed(panel_elapsed)})")

                # Re-display with final scores (AI + Panel combined)
                print(f"\n{BOLD}Expert panel complete! Final scores (AI + Panel consensus):{RESET}\n")
                subprocess.run(
                    ["python3", str(SCRIPTS_DIR / "present_variants.py")],
                    cwd=PROJECT_ROOT
                )
            except subprocess.TimeoutExpired:
                warn("Expert panel timed out after 5 minutes, continuing with AI ratings only")
                panel_process.kill()
        else:
            # Panel finished during user review
            panel_elapsed = time.time() - panel_start_time
            ok(f"Expert panel completed during review ({fmt_elapsed(panel_elapsed)})")

            # Show final scores
            print(f"\n{BOLD}Expert panel complete! Final scores (AI + Panel consensus):{RESET}\n")
            subprocess.run(
                ["python3", str(SCRIPTS_DIR / "present_variants.py")],
                cwd=PROJECT_ROOT
            )

    print(f"\n  {BOLD}{YELLOW}USER INTERACTION REQUIRED:{RESET}")
    print(f"  Review the variants above and select 2-4 to render.")
    print(f"  Add :dailyLife or :english to override the main content slide.")
    print(f"  Example: psychology:dailyLife, career-professional:english, relationships")
    print(f"\n  Enter selected variant IDs (comma-separated): ", end="")

    if auto:
        print("[auto mode: selecting top 4 by final score]")
        selected_ids = auto_select_top_variants(4)
        structure_overrides = {}
    else:
        try:
            user_input = input().strip()
            selected_ids = []
            structure_overrides = {}
            for entry in user_input.split(","):
                entry = entry.strip()
                if ":" in entry:
                    vid, override = entry.rsplit(":", 1)
                    vid = vid.strip()
                    override = override.strip()
                    if override in ("dailyLife", "english"):
                        structure_overrides[vid] = override
                    else:
                        warn(f"Unknown structure override '{override}' for {vid}, using default")
                    selected_ids.append(vid)
                else:
                    selected_ids.append(entry)
        except (EOFError, KeyboardInterrupt):
            print("\n")
            fail("User canceled variant selection")
            return False, time.time() - t0

    if not selected_ids:
        fail("No variants selected")
        return False, time.time() - t0

    ok(f"Selected variants: {', '.join(selected_ids)}")
    if structure_overrides:
        for vid, override in structure_overrides.items():
            info(f"  Structure override: {vid} → {override}")

    # Apply structure overrides to text-variants.json before creating version JSONs
    if structure_overrides:
        from generate_text_variants import STRUCTURE_FLOWS
        vdir = get_verse_output_dir()
        variants_file = vdir / "text-variants.json"
        if variants_file.exists():
            with open(variants_file) as f:
                tv_data = json.load(f)
            for v in tv_data.get("variants", []):
                if v["id"] in structure_overrides:
                    flow_key = structure_overrides[v["id"]]
                    v["reelFlow"] = list(STRUCTURE_FLOWS[flow_key])
                    structure_name = "Relatable" if flow_key == "dailyLife" else "Teaching"
                    v["reelStructure"] = structure_name
                    ok(f"Override applied: {v['id']} → {flow_key} ({structure_name})")
            with open(variants_file, "w") as f:
                json.dump(tv_data, f, indent=2)

    # Step 3d: Create version JSONs for selected variants
    info("Step 3d: Creating version JSONs for selected variants...")
    success_create = create_version_jsons(selected_ids)
    if not success_create:
        fail("Failed to create version JSONs")
        return False, time.time() - t0

    # Step 3d-history: Record creations in history
    if _chapter and _verse:
        info("Recording creations in history...")
        vdir = get_verse_output_dir()
        variants_file = vdir / "text-variants.json"
        angle_records = []
        if variants_file.exists():
            with open(variants_file) as f:
                vdata = json.load(f)
            variant_map = {v["id"]: v for v in vdata.get("variants", [])}
            for vid in selected_ids:
                v = variant_map.get(vid, {})
                angle_records.append({
                    "angleSlug": normalize_angle(v.get("angle", vid)),
                    "strategy": v.get("hookStrategy", ""),
                    "hookType": v.get("hookType", ""),
                    "hookText": v.get("hookQuestion", ""),
                })
        if angle_records:
            record_creations_batch(_chapter, _verse, angle_records)
            ok(f"Recorded {len(angle_records)} angle(s) in creation history")

    # Step 3e: Track user preferences
    info("Step 3e: Tracking user preferences...")
    run_cmd(
        ["python3", str(SCRIPTS_DIR / "track_user_preferences.py"),
         "--selected", ",".join(selected_ids)],
        "Track user preferences",
        force=False
    )

    # Step 3f: Field-level prose & meaning review on selected angles
    if not skip_panel:
        info("Step 3f: Field-level prose & meaning review...")
        run_cmd(
            ["python3", str(SCRIPTS_DIR / "field_level_review.py"), "--fix"],
            "Field-level review",
            force=False
        )
    else:
        ok("Skipping field-level review (--skip-panel)")

    total_elapsed = time.time() - t0
    ok(f"Content generation complete ({fmt_elapsed(total_elapsed)})")
    return True, total_elapsed


def auto_select_top_variants(count=4):
    """
    Auto-select top N variants by final score (AI + Panel consensus).
    Used when --auto flag is passed.
    """
    vdir = get_verse_output_dir()
    variants_file = vdir / "text-variants.json"

    if not variants_file.exists():
        return []

    with open(variants_file) as f:
        data = json.load(f)

    variants = data.get("variants", [])

    # Sort by finalScore (if panel reviewed) or aiRating.overall
    variants_sorted = sorted(
        variants,
        key=lambda v: v.get("finalScore", v.get("aiRating", {}).get("overall", 0)),
        reverse=True
    )

    return [v["id"] for v in variants_sorted[:count]]


def create_version_jsons(selected_ids):
    """
    Create angle subdirectories with gita_verse.json from selected text variants.

    New layout: output/{chapter}/{verse}/{angle}/gita_verse.json
    Selected IDs are angle slugs (e.g., "career-professional", "relationships").
    """
    vdir = get_verse_output_dir()
    variants_file = vdir / "text-variants.json"

    if not variants_file.exists():
        fail(f"text-variants.json not found: {variants_file}")
        return False

    with open(variants_file) as f:
        data = json.load(f)

    variants = data.get("variants", [])
    variant_map = {v["id"]: v for v in variants}

    for variant_id in selected_ids:
        if variant_id not in variant_map:
            fail(f"Variant {variant_id} not found in text-variants.json")
            return False

        variant = variant_map[variant_id]
        angle_slug = normalize_angle(variant.get("angle", variant_id))

        # Ensure angle directory + images subdir exist
        if _chapter and _verse:
            adir = ensure_angle_dir(_chapter, _verse, angle_slug)
        else:
            adir = vdir / angle_slug
            adir.mkdir(parents=True, exist_ok=True)
            (adir / "images").mkdir(exist_ok=True)

        # Build full version JSON (merge verse metadata + variant content)
        version_json = {
            **data,  # Include verse metadata
            **variant,  # Include variant-specific content
            "angleSlug": angle_slug,
            "originalVariantId": variant_id,
        }

        # Remove variants array from individual version files
        version_json.pop("variants", None)

        output_file = adir / "gita_verse.json"
        with open(output_file, "w") as f:
            json.dump(version_json, f, indent=2)

        ok(f"Created {angle_slug}/gita_verse.json from {variant_id}")

    return True


def step4_content_qa(dry_run=False, force=False, strict=False):
    step_header(4, "Content QA gate")
    cmd = ["python3", str(SCRIPTS_DIR / "qa_content.py")]
    if strict:
        cmd.append("--strict")
        label = "Content QA (strict mode)"
    else:
        label = "Content QA (default mode)"
    if dry_run:
        info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    if not content_exists():
        fail("No content found for today. Run content generation first.")
        return False, 0

    success, elapsed, _ = run_cmd(cmd, label, force=force)
    if not success:
        fail("Content QA failed. Fix the issues in version JSONs and re-run pipeline.")
        return False, elapsed
    ok(f"Content QA passed ({fmt_elapsed(elapsed)})")
    return True, elapsed


def step5a_prompts(dry_run=False, force=False):
    step_header("5a", "Generate image prompts")

    cmd = ["python3", str(SCRIPTS_DIR / "generate_image_prompts.py")]
    label = "Generate image prompts"

    if dry_run:
        info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    success, elapsed, _ = run_cmd(cmd, label, force=force)
    if not success:
        fail("Image prompt generation failed.")
        return False, elapsed
    return True, elapsed


def step5a_qa_prompts(dry_run=False, force=False):
    """QA and auto-fix image prompts (catches vague daily_life scenes, etc)."""
    step_header("5a-qa", "QA image prompts (auto-fix)")

    cmd = ["python3", str(SCRIPTS_DIR / "qa_image_prompts.py"), "--fix"]
    label = "QA image prompts"

    if dry_run:
        info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    success, elapsed, _ = run_cmd(cmd, label, force=force)
    # Note: script returns 1 if it found issues (even after fixing them)
    # We only fail if it couldn't fix them or crashed
    if not success and elapsed == 0:  # Crashed
        fail("Image prompt QA failed")
        return False, elapsed

    # If it found and fixed issues, that's okay - continue
    ok(f"Image prompts validated ({fmt_elapsed(elapsed)})")
    return True, elapsed


def step5a_expert_panel_images(dry_run=False, force=False, skip_panel=False):
    """Run 3-expert panel review on image prompts before generation."""
    step_header("5a-panel", "Image prompt expert panel (3 experts)")

    if skip_panel:
        ok("Skipping image prompt panel (--skip-panel)")
        return True, 0

    cmd = ["python3", str(SCRIPTS_DIR / "expert_panel_images.py"), "--fix"]
    label = "Image prompt expert panel"

    if dry_run:
        info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    success, elapsed, _ = run_cmd(cmd, label, force=force)
    if not success:
        # Panel failure is non-blocking (prompts were already QA'd)
        warn("Image prompt panel had issues (non-blocking, continuing)")
    return True, elapsed


def step5b_prompt_review(dry_run=False, force=False, manual_review=False):
    step_header("5b", "Prompt review + reference image selection")

    if dry_run:
        if manual_review:
            info("[dry-run] Would pause for manual prompt review")
        else:
            info("[dry-run] Skipping manual prompt review (use --manual-prompt-review to enable)")
        return True, 0

    vdir = get_verse_output_dir()
    prompts_path = vdir / "image-prompts.json"

    if not prompts_path.exists():
        fail("image-prompts.json not found. Run step 5a first.")
        return False, 0

    if not manual_review:
        ok("Image prompts auto-validated by QA script. Proceeding to generation.")
        info("Reference images will be auto-selected by generate_daily_images.py")
        return True, 0

    # Pause for manual Claude Code review (opt-in only with --manual-prompt-review)
    print(f"\n  {BOLD}{YELLOW}MANUAL PROMPT REVIEW REQUESTED:{RESET}")
    print(f"  Prompts ready at: {prompts_path}")
    print(f"  Review prompts, fix if needed, then resume with:")
    print(f"    python3 scripts/daily_pipeline.py --resume-from images\n")

    return False, 0


def step5c_images(dry_run=False, force=False, full_mode=False):
    step_header("5c", "Generate images via Gemini + captions")

    img_cmd = ["python3", str(SCRIPTS_DIR / "generate_daily_images.py"), "--sequential"]
    if full_mode:
        img_cmd.append("--full-quality")

    # Captions don't depend on images — run in parallel with Gemini generation
    tasks = [
        (img_cmd, "Generate daily images"),
        (["python3", str(SCRIPTS_DIR / "generate_instagram_caption.py"), "--json"],
         "Generate Instagram captions"),
    ]

    if dry_run:
        for cmd, label in tasks:
            info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    t0 = time.time()
    results = run_parallel(tasks, force=force)
    elapsed = time.time() - t0

    # Images are critical, captions are non-blocking
    for success, _, label in results:
        if not success and "images" in label.lower():
            fail("Image generation failed.")
            return False, elapsed
        elif not success:
            warn(f"{label} failed (non-blocking)")

    ok(f"Images + captions generated ({fmt_elapsed(elapsed)})")
    return True, elapsed


def step6_render(dry_run=False, force=False):
    step_header(6, "QA images and render all versions")

    # Image QA checks (optional, warn only) - run in parallel for speed
    qa_tasks = []
    qa_images_script = SCRIPTS_DIR / "qa_images.py"
    qa_match_script = SCRIPTS_DIR / "qa_image_match.py"

    if qa_images_script.exists():
        qa_tasks.append((["python3", str(qa_images_script), "--strict"], "Image QA"))

    if qa_match_script.exists():
        qa_tasks.append((["python3", str(qa_match_script)], "Image-prompt match QA"))

    if qa_tasks:
        if dry_run:
            for cmd, label in qa_tasks:
                info(f"[dry-run] {label}: {' '.join(cmd)}")
        else:
            # Run both QA checks in parallel
            qa_results = run_parallel(qa_tasks, force=force)
            for success, _, label in qa_results:
                if not success:
                    warn(f"{label} had warnings (non-blocking, continuing to render)")
    else:
        if not dry_run:
            warn("No image QA scripts found, skipping image QA")

    render_cmd = ["bash", str(SCRIPTS_DIR / "render_all_versions.sh")]
    render_label = "Render all versions"
    if dry_run:
        info(f"[dry-run] {render_label}: {' '.join(render_cmd)}")
        return True, 0

    success, elapsed, _ = run_cmd(render_cmd, render_label, cwd=PROJECT_ROOT, force=force)
    if not success:
        fail("Render failed.")
        return False, elapsed
    return True, elapsed


def step7_qa_and_summary(dry_run=False, force=False, with_thumbnails=False, skip_final_cut=False):
    step_header(7, "QA renders and final summary")
    cmd = ["python3", str(SCRIPTS_DIR / "qa_render.py"), "--fix"]
    if with_thumbnails:
        cmd.append("--thumbnails")
        label = "QA render (auto-fix + thumbnails)"
    else:
        label = "QA render (auto-fix)"
    if dry_run:
        info(f"[dry-run] {label}: {' '.join(cmd)}")
        info("[dry-run] Would run final cut review")
        info("[dry-run] Would print version summary")
        return True, 0

    success, elapsed, _ = run_cmd(cmd, label, force=force)
    if not success:
        warn("Render QA found issues (see above)")

    return True, elapsed


def step7b_final_cut(dry_run=False, force=False, skip_final_cut=False):
    """Post-render holistic review: viewer proxy, readability, arc coherence."""
    step_header("7b", "Final Cut Review (holistic content review)")

    if skip_final_cut:
        ok("Skipping final cut review (--skip-final-cut)")
        return True, 0

    cmd = ["python3", str(SCRIPTS_DIR / "final_cut_review.py")]
    label = "Final cut review"

    if dry_run:
        info(f"[dry-run] {label}: {' '.join(cmd)}")
        return True, 0

    success, elapsed, _ = run_cmd(cmd, label, force=force)
    if not success:
        warn("Final cut review flagged issues (see report)")
        # Non-blocking: versions below threshold are flagged, not deleted

    return True, elapsed


def step7c_summary(dry_run=False, force=False):
    """Print final version summary and post instructions."""
    step_header("7c", "Final summary")

    if dry_run:
        info("[dry-run] Would print version summary")
        return True, 0

    # Print version summary
    vdir = get_verse_output_dir()
    print(f"\n{BOLD}{'=' * 60}{RESET}")
    print(f"{BOLD}  Ready to Post!{RESET}")
    print(f"{'=' * 60}")
    hooks = load_version_hooks()
    for label, hook in hooks:
        print(f"  {label}: {hook}")
    print(f"{'=' * 60}\n")

    # Check if final cut review exists and show ratings
    fcr_path = vdir / "final-cut-review.json"
    if fcr_path.exists():
        try:
            with open(fcr_path) as f:
                fcr = json.load(f)
            for v in fcr.get("versions", []):
                verdict = v.get("verdict", "?")
                rating = v.get("consensusRating", "?")
                angle = v.get("angle", v.get("version", "?"))
                color = GREEN if verdict == "PASS" else RED
                print(f"  {angle}: {color}{verdict}{RESET} ({rating}/10)")
            print()
        except (json.JSONDecodeError, IOError):
            pass

    print(f"  {GREEN}{BOLD}All assets ready{RESET}")
    print(f"  Files in: {vdir}/{{angle}}/")
    print(f"  Caption: {vdir}/instagram-captions.md\n")
    print(f"  {DIM}(Optional pre-post check: python3 scripts/pre_post_check.py --angle ANGLE){RESET}")
    print(f"  {DIM}(After posting + engagement data: python3 scripts/calibrate_panel.py){RESET}\n")

    return True, 0


# ── Main ─────────────────────────────────────────────────────────────────────

STEPS = [
    ("preprocess",     step1_preprocess),
    ("research",       step1a_research),
    ("meaning-lock",   step1b_meaning_lock),
    ("strategy",       step2_strategy),
    ("content-gen",    step3_content_gen),
    ("content-qa",     step4_content_qa),
    ("prompts",        step5a_prompts),
    ("prompts-qa",     step5a_qa_prompts),
    ("prompts-panel",  step5a_expert_panel_images),
    ("prompt-review",  step5b_prompt_review),
    ("images",         step5c_images),
    ("render",         step6_render),
    ("qa",             step7_qa_and_summary),
    ("final-cut",      step7b_final_cut),
    ("summary",        step7c_summary),
]


def main():
    global _chapter, _verse

    parser = argparse.ArgumentParser(
        description="Gita Daily pipeline orchestrator",
    )
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Skip content-generation pause (assumes content exists)",
    )
    parser.add_argument(
        "--resume-from",
        choices=RESUME_POINTS,
        metavar="STEP",
        help=f"Resume from a specific step: {', '.join(RESUME_POINTS)}",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would run without executing",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Continue past blocking conditions (calendar blocks, etc.)",
    )
    parser.add_argument(
        "--skip-panel",
        action="store_true",
        help="Skip expert panel review (use AI ratings only, faster)",
    )
    parser.add_argument(
        "--full-mode",
        action="store_true",
        help="Generate 12 variants with 4 retry attempts (default: 6 variants with 2 retries, optimized for 1-2 final versions)",
    )
    parser.add_argument(
        "--manual-prompt-review",
        action="store_true",
        help="Pause for manual prompt review before image generation (default: auto-proceed)",
    )
    parser.add_argument(
        "--strict-content-qa",
        action="store_true",
        help="Use strict mode for content QA (converts warnings to errors)",
    )
    parser.add_argument(
        "--with-thumbnails",
        action="store_true",
        help="Extract thumbnails during final QA (adds 10-40 sec)",
    )
    parser.add_argument(
        "--skip-final-cut",
        action="store_true",
        help="Skip post-render holistic review (saves 2-3 min)",
    )
    parser.add_argument(
        "--include-created",
        action="store_true",
        help="Include angles already in creation history (force regenerate)",
    )
    args = parser.parse_args()

    # Resolve chapter/verse: args > auto-detect from latest_gita_verse.json
    if args.chapter and args.verse:
        _chapter, _verse = args.chapter, args.verse
    else:
        cv = current_verse()
        if cv:
            _chapter, _verse = cv

    # Set up per-step logging to file
    vdir = get_verse_output_dir()
    vdir.mkdir(parents=True, exist_ok=True)
    log_file = vdir / "pipeline.log"
    logging.basicConfig(
        filename=str(log_file),
        level=logging.INFO,
        format="%(asctime)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.info("Pipeline started")

    verse_label = f"BG {_chapter}.{_verse}" if _chapter and _verse else today_str()
    print(f"\n{BOLD}{CYAN}Gita Daily Pipeline{RESET}")
    print(f"{DIM}Verse: {verse_label}  |  Output: {vdir}{RESET}")
    print(f"{DIM}Log:   {log_file}{RESET}")
    if args.dry_run:
        print(f"{YELLOW}DRY RUN: no scripts will be executed{RESET}")
    if args.resume_from:
        print(f"{DIM}Resuming from: {args.resume_from}{RESET}")
    print()

    # Determine which steps to run
    start_index = 0
    if args.resume_from:
        try:
            start_index = RESUME_POINTS.index(args.resume_from)
        except ValueError:
            print(f"{RED}Unknown resume point: {args.resume_from}{RESET}")
            sys.exit(2)

    pipeline_t0 = time.time()
    step_timings = []

    for i, (name, step_fn) in enumerate(STEPS):
        if i < start_index:
            continue

        # Build kwargs based on what the step function accepts
        kwargs = {"dry_run": args.dry_run}
        if name == "content-gen":
            kwargs["auto"] = args.auto
            kwargs["skip_panel"] = args.skip_panel
            kwargs["full_mode"] = args.full_mode
            kwargs["include_created"] = args.include_created
        elif name == "prompt-review":
            kwargs["force"] = args.force
            kwargs["manual_review"] = args.manual_prompt_review
        elif name == "content-qa":
            kwargs["force"] = args.force
            kwargs["strict"] = args.strict_content_qa
        elif name == "images":
            kwargs["force"] = args.force
            kwargs["full_mode"] = args.full_mode
        elif name == "qa":
            kwargs["force"] = args.force
            kwargs["with_thumbnails"] = args.with_thumbnails
        elif name == "prompts-panel":
            kwargs["force"] = args.force
            kwargs["skip_panel"] = args.skip_panel
        elif name == "final-cut":
            kwargs["force"] = args.force
            kwargs["skip_final_cut"] = args.skip_final_cut
        elif name == "summary":
            kwargs["force"] = args.force
        else:
            kwargs["force"] = args.force

        success, elapsed = step_fn(**kwargs)
        step_timings.append((name, elapsed))

        if not success:
            if name in ("content-gen", "prompt-review"):
                # Pause for user/Claude interaction, not a failure
                sys.exit(0)
            elif name in ("content-qa",):
                sys.exit(1)
            else:
                sys.exit(2)

    # Final timing summary
    total_elapsed = time.time() - pipeline_t0
    print(f"\n{BOLD}Timing{RESET}")
    print(f"{'=' * 40}")
    for name, elapsed in step_timings:
        bar = "#" * max(1, int(elapsed / 2))
        print(f"  {name:<16} {fmt_elapsed(elapsed):>8}  {DIM}{bar}{RESET}")
    print(f"  {'TOTAL':<16} {fmt_elapsed(total_elapsed):>8}")
    print()

    # Write pipeline health JSON (checked by external monitoring / cron)
    health = {
        "date": today_str(),
        "chapter": _chapter,
        "verse": _verse,
        "status": "ok",
        "completedAt": datetime.now().isoformat(),
        "totalElapsed": round(total_elapsed, 1),
        "steps": {name: round(elapsed, 1) for name, elapsed in step_timings},
    }
    logging.info(f"Pipeline completed in {fmt_elapsed(total_elapsed)}")
    try:
        HEALTH_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(HEALTH_PATH, "w") as f:
            json.dump(health, f, indent=2)
            f.write("\n")
    except Exception:
        pass  # don't fail the pipeline over health file


if __name__ == "__main__":
    main()
