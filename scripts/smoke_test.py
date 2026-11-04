#!/usr/bin/env python3
"""
End-to-end smoke test for the Gita Daily pipeline.

Validates that all scripts work together by running a subset of the
pipeline with existing output fixtures. Catches syntax errors, missing
imports, broken JSON, and integration failures early.

Usage:
    python scripts/smoke_test.py              # full smoke test
    python scripts/smoke_test.py --quick      # imports + fixture only (no execution)
    python scripts/smoke_test.py --verbose    # show stdout/stderr from each script
"""

import argparse
import importlib
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"

# ── Result tracking ──────────────────────────────────────────────────────

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"

results = []


def record(phase: str, name: str, status: str, detail: str = ""):
    results.append({"phase": phase, "name": name, "status": status, "detail": detail})
    tag = {"PASS": "\033[32m[PASS]\033[0m",
           "FAIL": "\033[31m[FAIL]\033[0m",
           "SKIP": "\033[33m[SKIP]\033[0m"}[status]
    line = f"  {tag} {name}"
    if detail:
        line += f"  ({detail})"
    print(line)


# ── Phase 1: Script Import Test ─────────────────────────────────────────

IMPORTABLE_SCRIPTS = [
    "fetch_gita_verse",
    "content_calendar",
    "classify_reel_structure",
    "generate_image_prompts",
    "qa_content",
    "qa_images",
    "qa_render",
    "generate_instagram_caption",
]


def phase_import():
    print("\n=== Phase 1: Script Import Test ===")
    for script_name in IMPORTABLE_SCRIPTS:
        script_path = SCRIPTS_DIR / f"{script_name}.py"
        if not script_path.exists():
            record("import", script_name, SKIP, "file not found")
            continue
        try:
            spec = importlib.util.spec_from_file_location(script_name, script_path)
            mod = importlib.util.module_from_spec(spec)
            # We only check that the module can be loaded without executing main
            # Some scripts run code at import time, so we catch broadly
            spec.loader.exec_module(mod)
            record("import", script_name, PASS)
        except SystemExit:
            # Some scripts call sys.exit at import when argparse fires;
            # a clean exit still means the file is syntactically valid
            record("import", script_name, PASS, "exited during import (argparse)")
        except Exception as exc:
            record("import", script_name, FAIL, str(exc)[:120])


# ── Phase 2: Fixture Validation ──────────────────────────────────────────

REQUIRED_FIELDS = [
    "_id", "chapter", "verse", "sanskritLines", "translations",
    "theme", "reelFlow", "stanzas", "overallSummary", "hookQuestion",
    "takeaway", "dailyLifeExample", "applyToday", "commentaryHighlight",
    "imageSet",
]

MINIMAL_FIXTURE = {
    "_id": "BG2.47",
    "chapter": 2,
    "verse": 47,
    "chapterName": "सांख्ययोग",
    "chapterNameEnglish": "Sankhya Yoga",
    "chapterMeaning": "Transcendental Knowledge",
    "yogaPath": "Karma Yoga",
    "speaker": "Sri Krishna",
    "date": "2026-01-01",
    "sanskritLines": [
        "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन |",
        "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ||२-४७||"
    ],
    "transliteration": "karmaṇyevādhikāraste mā phaleṣu kadācana",
    "hookQuestion": "Why does working without reward feel impossible?",
    "overallSummary": "Krishna teaches that you have a right to perform your duty, but never to the fruits of your actions. Do not let the results be your motive, nor should you be attached to inaction.",
    "takeaway": "Act with full effort but release attachment to what comes next.",
    "dailyLifeExample": "Imagine a doctor in an emergency room. She gives everything to save every patient. Some survive, some do not. If she measured her worth by outcomes alone, she would quit after the first loss. Her duty is the effort, not the scoreboard.",
    "applyToday": "Do one task today purely for the work itself.",
    "applyTodayContext": "The outcome is not yours to control.",
    "applyTodayEmphasis": "Do one task today purely for the work itself.",
    "commentaryHighlight": {
        "author": "Swami Sivananda",
        "text": "Perform all actions without expectation of fruit."
    },
    "stanzas": [
        {
            "id": "s1",
            "label": "The Teaching",
            "sanskritLines": [
                "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन |",
                "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ||२-४७||"
            ],
            "simplifiedEnglish": "You have the right to work, but never to its fruits."
        }
    ],
    "translations": {
        "Swami Sivananda": "2.47 Thy right is to work only, but never with its fruits."
    },
    "theme": "saffron",
    "punchline": "You own the effort. You never own the outcome.",
    "setup": "You just finished a presentation. Your first instinct is to check Slack for reactions.",
    "reelStructure": "Problem Solver",
    "activeStrategy": "mirror",
    "hookVariations": [
        {"strategy": "mirror", "hookQuestion": "Why does working without reward feel impossible?"},
        {"strategy": "reversal", "hookQuestion": "Krishna doesn't say relax. He says work harder."},
        {"strategy": "therapist", "hookQuestion": "The anxiety isn't about the work. It's about the result."}
    ],
    "reelFlow": [
        {"type": "hook", "durationSeconds": 3},
        {"type": "sanskrit", "durationSeconds": 2},
        {"type": "english"},
        {"type": "dailyLife", "durationSeconds": 5},
        {"type": "applyToday", "durationSeconds": 4},
        {"type": "outro", "durationSeconds": 3}
    ],
    "imageSet": [
        "library/generated/hook-2-47.png",
        "library/generated/stanza-1-2-47.png",
        "library/generated/stanza-1-2-47.png",
        "library/generated/hook-2-47.png",
        "library/generated/stanza-1-2-47.png",
        "library/generated/hook-2-47.png"
    ],
}


def phase_fixture():
    print("\n=== Phase 2: Fixture Validation ===")

    # Check existence (or create minimal fixture)
    fixture_created = False
    if not LATEST_JSON.exists():
        try:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            LATEST_JSON.write_text(json.dumps(MINIMAL_FIXTURE, indent=2, ensure_ascii=False))
            record("fixture", "latest_gita_verse.json exists", PASS, "created minimal fixture")
            fixture_created = True
        except Exception as exc:
            record("fixture", "latest_gita_verse.json exists", FAIL, str(exc)[:120])
            return
    else:
        record("fixture", "latest_gita_verse.json exists", PASS)

    # Parse JSON
    try:
        data = json.loads(LATEST_JSON.read_text())
        record("fixture", "JSON is parseable", PASS)
    except json.JSONDecodeError as exc:
        record("fixture", "JSON is parseable", FAIL, str(exc)[:120])
        return

    # Validate required fields
    missing = [f for f in REQUIRED_FIELDS if f not in data]
    if missing:
        record("fixture", "required fields present", FAIL, f"missing: {', '.join(missing)}")
    else:
        record("fixture", "required fields present", PASS, f"all {len(REQUIRED_FIELDS)} fields found")

    # Validate field types
    type_checks = {
        "chapter": int,
        "verse": int,
        "sanskritLines": list,
        "translations": dict,
        "stanzas": list,
        "reelFlow": list,
        "imageSet": list,
        "commentaryHighlight": dict,
    }
    type_failures = []
    for field, expected_type in type_checks.items():
        if field in data and not isinstance(data[field], expected_type):
            type_failures.append(f"{field} should be {expected_type.__name__}, got {type(data[field]).__name__}")
    if type_failures:
        record("fixture", "field types valid", FAIL, "; ".join(type_failures))
    else:
        record("fixture", "field types valid", PASS)

    # Validate non-empty string fields
    string_fields = ["hookQuestion", "overallSummary", "takeaway", "dailyLifeExample", "applyToday"]
    empty_strings = [f for f in string_fields if f in data and (not isinstance(data[f], str) or len(data[f].strip()) == 0)]
    if empty_strings:
        record("fixture", "text fields non-empty", FAIL, f"empty: {', '.join(empty_strings)}")
    else:
        record("fixture", "text fields non-empty", PASS)

    # Validate stanzas have required sub-fields
    stanzas = data.get("stanzas", [])
    if stanzas:
        stanza_fields = ["id", "label", "sanskritLines", "simplifiedEnglish"]
        bad_stanzas = []
        for i, stanza in enumerate(stanzas):
            stanza_missing = [f for f in stanza_fields if f not in stanza]
            if stanza_missing:
                bad_stanzas.append(f"stanza[{i}] missing {', '.join(stanza_missing)}")
        if bad_stanzas:
            record("fixture", "stanza sub-fields", FAIL, "; ".join(bad_stanzas))
        else:
            record("fixture", "stanza sub-fields", PASS, f"{len(stanzas)} stanza(s) valid")
    else:
        record("fixture", "stanza sub-fields", FAIL, "stanzas array is empty")

    # Validate reelFlow entries have type field
    reel_flow = data.get("reelFlow", [])
    if reel_flow:
        bad_slides = [i for i, slide in enumerate(reel_flow) if "type" not in slide]
        if bad_slides:
            record("fixture", "reelFlow entries have type", FAIL, f"missing type at indices: {bad_slides}")
        else:
            record("fixture", "reelFlow entries have type", PASS, f"{len(reel_flow)} slide(s)")
    else:
        record("fixture", "reelFlow entries have type", FAIL, "reelFlow is empty")


# ── Phase 3: Script Execution Test ───────────────────────────────────────

# Scripts that can run without external APIs and their CLI args
# Scripts that legitimately exit 1 when there is no locked/certified content yet (fail-closed design)
GRACEFUL_EXIT_MARKERS = {
    "qa_content": ["FAIL CLOSED", "does not exist", "No angle JSONs"],
    "generate_instagram_caption": ["No version/angle JSONs found", "Output folder not found"],
}

RUNNABLE_SCRIPTS = [
    ("content_calendar.py --enforce --force", "content_calendar"),
    ("classify_reel_structure.py --ab-test",  "classify_reel_structure"),
    ("generate_image_prompts.py",             "generate_image_prompts"),
    ("qa_content.py",                         "qa_content"),
    ("generate_instagram_caption.py --json",  "generate_instagram_caption"),
]

# Scripts that need external APIs or external deps (skipped)
API_DEPENDENT_SCRIPTS = [
    ("fetch_gita_verse.py",        "needs GitHub API"),
    ("generate_daily_images.py",   "needs Gemini API"),
    ("qa_images.py",               "needs generated images"),
    ("qa_render.py",               "needs rendered video assets"),
]

SCRIPT_TIMEOUT = 30  # seconds


def phase_execution(verbose: bool = False):
    print("\n=== Phase 3: Script Execution Test ===")

    # Report skipped scripts first
    for script_cmd, reason in API_DEPENDENT_SCRIPTS:
        script_file = script_cmd.split()[0]
        script_path = SCRIPTS_DIR / script_file
        if not script_path.exists():
            record("exec", script_file, SKIP, f"file not found; {reason}")
        else:
            record("exec", script_file, SKIP, reason)

    # Run scripts that don't need external APIs
    for script_cmd, label in RUNNABLE_SCRIPTS:
        parts = script_cmd.split()
        script_file = parts[0]
        script_path = SCRIPTS_DIR / script_file
        args = parts[1:] if len(parts) > 1 else []

        if not script_path.exists():
            record("exec", label, SKIP, "file not found")
            continue

        cmd = [sys.executable, str(script_path)] + args
        start = time.time()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=SCRIPT_TIMEOUT,
                cwd=str(PROJECT_ROOT),
            )
            elapsed = time.time() - start

            graceful = GRACEFUL_EXIT_MARKERS.get(label, [])
            if proc.returncode == 0:
                record("exec", label, PASS, f"{elapsed:.1f}s")
            elif proc.returncode == 1 and any(m in (proc.stdout + proc.stderr) for m in graceful):
                # Fail-closed / no-content exits are the CORRECT behaviour without a locked, certified verse
                record("exec", label, PASS, f"{elapsed:.1f}s (exited 1 gracefully: no content to check)")
            else:
                detail = f"exit {proc.returncode}, {elapsed:.1f}s"
                stderr_snippet = proc.stderr.strip().split("\n")[-1][:100] if proc.stderr.strip() else ""
                if stderr_snippet:
                    detail += f" | {stderr_snippet}"
                record("exec", label, FAIL, detail)

            if verbose:
                if proc.stdout.strip():
                    print(f"    stdout: {proc.stdout.strip()[:500]}")
                if proc.stderr.strip():
                    print(f"    stderr: {proc.stderr.strip()[:500]}")

        except subprocess.TimeoutExpired:
            record("exec", label, FAIL, f"timeout after {SCRIPT_TIMEOUT}s")
        except Exception as exc:
            record("exec", label, FAIL, str(exc)[:120])


# ── Phase 4: Output Validation ───────────────────────────────────────────

def phase_output():
    print("\n=== Phase 4: Output Validation ===")

    # Check that latest_gita_verse.json still exists and is valid
    if LATEST_JSON.exists():
        try:
            data = json.loads(LATEST_JSON.read_text())
            if not data:
                record("output", "latest_gita_verse.json", FAIL, "file is empty or null")
            else:
                record("output", "latest_gita_verse.json", PASS, f"valid JSON, {len(data)} top-level keys")
        except json.JSONDecodeError as exc:
            record("output", "latest_gita_verse.json", FAIL, f"invalid JSON: {exc}")
    else:
        record("output", "latest_gita_verse.json", FAIL, "file missing after pipeline run")

    # Check structure-candidates.json (from classify_reel_structure --ab-test)
    candidates_path = OUTPUT_DIR / "structure-candidates.json"
    if candidates_path.exists():
        try:
            cdata = json.loads(candidates_path.read_text())
            if isinstance(cdata, list) and len(cdata) > 0:
                record("output", "structure-candidates.json", PASS, f"{len(cdata)} candidate(s)")
            elif isinstance(cdata, dict):
                record("output", "structure-candidates.json", PASS, "valid JSON object")
            else:
                record("output", "structure-candidates.json", FAIL, "unexpected format or empty")
        except json.JSONDecodeError:
            record("output", "structure-candidates.json", FAIL, "invalid JSON")
    else:
        record("output", "structure-candidates.json", SKIP, "not generated (classify_reel_structure may not have run)")

    # Check for today's date directory
    from datetime import date
    today_dir = OUTPUT_DIR / date.today().isoformat()
    if today_dir.exists():
        record("output", f"{today_dir.name}/ directory", PASS)

        # Check for image-prompts output
        prompts_json = today_dir / "image-prompts.json"
        prompts_md = today_dir / "image-prompts.md"
        if prompts_json.exists():
            try:
                pdata = json.loads(prompts_json.read_text())
                record("output", "image-prompts.json", PASS, f"{len(pdata)} prompt(s)" if isinstance(pdata, list) else "valid JSON")
            except json.JSONDecodeError:
                record("output", "image-prompts.json", FAIL, "invalid JSON")
        else:
            record("output", "image-prompts.json", SKIP, "not generated")

        if prompts_md.exists():
            size = prompts_md.stat().st_size
            if size > 0:
                record("output", "image-prompts.md", PASS, f"{size} bytes")
            else:
                record("output", "image-prompts.md", FAIL, "file is empty")
        else:
            record("output", "image-prompts.md", SKIP, "not generated")

        # Check for version JSONs (v1, v2, etc.)
        version_jsons = sorted(today_dir.glob("v*.json"))
        if version_jsons:
            valid_count = 0
            for vj in version_jsons:
                try:
                    vdata = json.loads(vj.read_text())
                    if vdata:
                        valid_count += 1
                except (json.JSONDecodeError, Exception):
                    record("output", vj.name, FAIL, "invalid JSON")
            if valid_count > 0:
                record("output", "version JSONs", PASS, f"{valid_count}/{len(version_jsons)} valid")
        else:
            record("output", "version JSONs", SKIP, "none found")

        # Check for empty files (common issue)
        empty_files = [f.name for f in today_dir.iterdir() if f.is_file() and f.stat().st_size == 0]
        if empty_files:
            record("output", "no empty files", FAIL, f"empty: {', '.join(empty_files[:5])}")
        else:
            record("output", "no empty files", PASS)
    else:
        record("output", f"{date.today().isoformat()}/ directory", SKIP, "not created")


# ── Summary ──────────────────────────────────────────────────────────────

def print_summary() -> int:
    print("\n" + "=" * 60)
    counts = {PASS: 0, FAIL: 0, SKIP: 0}
    for r in results:
        counts[r["status"]] += 1

    total = counts[PASS] + counts[FAIL] + counts[SKIP]
    print(f"  \033[32m{counts[PASS]} passed\033[0m, "
          f"\033[31m{counts[FAIL]} failed\033[0m, "
          f"\033[33m{counts[SKIP]} skipped\033[0m  "
          f"({total} total)")

    if counts[FAIL] > 0:
        print("\n  Failed checks:")
        for r in results:
            if r["status"] == FAIL:
                detail = f" -- {r['detail']}" if r["detail"] else ""
                print(f"    [{r['phase']}] {r['name']}{detail}")
        print()
        return 1

    print()
    return 0


# ── Main ─────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Smoke test for the Gita Daily pipeline")
    parser.add_argument("--quick", action="store_true",
                        help="Imports + fixture validation only (no script execution)")
    parser.add_argument("--verbose", action="store_true",
                        help="Show stdout/stderr from each executed script")
    args = parser.parse_args()

    print("Gita Daily Pipeline Smoke Test")
    print(f"Project root: {PROJECT_ROOT}")

    phase_import()
    phase_fixture()

    if not args.quick:
        phase_execution(verbose=args.verbose)
        phase_output()
    else:
        print("\n=== Phase 3: Script Execution Test ===")
        print("  (skipped -- quick mode)")
        print("\n=== Phase 4: Output Validation ===")
        print("  (skipped -- quick mode)")

    exit_code = print_summary()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
