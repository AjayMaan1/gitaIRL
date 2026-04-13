#!/usr/bin/env python3
"""
Batch-generate library images from prompt files using Gemini Imagen API.

Usage:
    python scripts/generate_images_batch.py                     # generate all pending
    python scripts/generate_images_batch.py --batch 01          # generate only batch-01
    python scripts/generate_images_batch.py --start 15          # resume from prompt #15
    python scripts/generate_images_batch.py --dry-run           # show what would be generated
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

# --- Config ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = PROJECT_ROOT / "output" / "image-prompts"
LIBRARY_DIR = PROJECT_ROOT / "library"
PROGRESS_FILE = PROJECT_ROOT / "output" / "image-prompts" / ".progress.json"
DELAY_BETWEEN_IMAGES = 5  # seconds between API calls (rate limit safety)


def load_api_key() -> str:
    """Load API key from .env file."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        print("[ERROR] .env file not found. Add GEMINI_API_KEY=... to .env", file=sys.stderr)
        sys.exit(1)
    for line in env_path.read_text().splitlines():
        if line.startswith("GEMINI_API_KEY="):
            return line.split("=", 1)[1].strip().strip("'\"")
    print("[ERROR] GEMINI_API_KEY not found in .env", file=sys.stderr)
    sys.exit(1)


def parse_batch_file(filepath: Path) -> list[dict]:
    """Parse a batch .md file into a list of prompt dicts."""
    content = filepath.read_text()
    prompts = []

    # Split on --- separators
    blocks = re.split(r"\n---\n", content)

    for block in blocks:
        # Extract prompt number and filename
        match = re.search(
            r"\*\*(\d+)\s*·\s*(.+?)\*\*\s*→\s*`(library/.+?)/`",
            block,
        )
        if not match:
            continue

        num = int(match.group(1))
        filename = match.group(2).strip()
        folder = match.group(3).strip()

        # Extract the prompt text (everything after the metadata line, before style block)
        # The actual prompt is the text content between the metadata and the end
        lines = block.split("\n")
        prompt_lines = []
        started = False
        for line in lines:
            # Skip header lines
            if line.startswith("**") or line.startswith("===") or not line.strip():
                if started:
                    prompt_lines.append(line)
                continue
            if line.startswith("Ch ") or line.startswith("Hook ") or line.startswith("General ") or line.startswith("For Stories"):
                # This is the verse reference line — skip it, start collecting after
                started = True
                continue
            if started or (not line.startswith("**") and not line.startswith("===")):
                started = True
                prompt_lines.append(line)

        prompt_text = "\n".join(prompt_lines).strip()
        if not prompt_text:
            # Fallback: grab everything after the filename line
            after_meta = block.split("→")[1] if "→" in block else block
            prompt_text = re.sub(r"^.*?`\n", "", after_meta, count=1).strip()

        prompts.append({
            "num": num,
            "filename": filename,
            "folder": folder,
            "prompt": prompt_text,
            "source": filepath.name,
        })

    return prompts


def load_all_prompts(batch_filter: str = None) -> list[dict]:
    """Load all prompts from batch files, optionally filtering to one batch."""
    all_prompts = []
    batch_files = sorted(PROMPTS_DIR.glob("batch-*.md"))

    for bf in batch_files:
        if batch_filter and batch_filter not in bf.name:
            continue
        prompts = parse_batch_file(bf)
        all_prompts.extend(prompts)

    all_prompts.sort(key=lambda p: p["num"])
    return all_prompts


def load_progress() -> set:
    """Load set of already-generated prompt numbers."""
    if PROGRESS_FILE.exists():
        data = json.loads(PROGRESS_FILE.read_text())
        return set(data.get("completed", []))
    return set()


def save_progress(completed: set):
    """Save progress to disk."""
    PROGRESS_FILE.write_text(json.dumps({"completed": sorted(completed)}, indent=2) + "\n")


def generate_image(client, prompt_text: str, output_path: Path) -> bool:
    """Generate a single image using Gemini Imagen API."""
    from google.genai import types

    print(f"    [LOG] Model: imagen-4.0-generate-001 | Prompt length: {len(prompt_text)} chars")
    print(f"    [LOG] Prompt preview: {prompt_text[:120]}...")

    try:
        response = client.models.generate_images(
            model="imagen-4.0-generate-001",
            prompt=prompt_text,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio="9:16",
                safety_filter_level="BLOCK_LOW_AND_ABOVE",
            ),
        )

        num_images = len(response.generated_images) if response.generated_images else 0
        print(f"    [LOG] Response: {num_images} image(s) returned")
        if hasattr(response, 'prompt_feedback'):
            print(f"    [LOG] Prompt feedback: {response.prompt_feedback}")

        if response.generated_images:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            response.generated_images[0].image.save(str(output_path))
            size_bytes = output_path.stat().st_size
            print(f"    [LOG] Saved to {output_path.name} ({size_bytes:,} bytes)")
            return True
        else:
            print(f"    [LOG] No image returned. Possible safety filter block.")
            if hasattr(response, 'prompt_feedback'):
                print(f"    [LOG] Feedback detail: {response.prompt_feedback}")
            attrs = [a for a in dir(response) if not a.startswith('_')]
            print(f"    [LOG] Response attributes: {attrs}")
            return False

    except Exception as e:
        print(f"    [LOG] Exception type: {type(e).__name__}")
        print(f"    [LOG] Exception detail: {e}")
        if hasattr(e, 'status_code'):
            print(f"    [LOG] HTTP status: {e.status_code}")
        if hasattr(e, 'response') and e.response:
            try:
                print(f"    [LOG] Response body: {e.response.text[:500]}")
            except Exception:
                pass
        return False


def main():
    parser = argparse.ArgumentParser(description="Batch generate images from prompt files")
    parser.add_argument("--batch", type=str, help="Only process specific batch (e.g., '01')")
    parser.add_argument("--start", type=int, default=1, help="Start from prompt number N")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be generated")
    parser.add_argument("--force", action="store_true", help="Regenerate even if file exists")
    parser.add_argument("--reverse", action="store_true", help="Generate in reverse order (120→1)")
    args = parser.parse_args()

    # Load prompts
    all_prompts = load_all_prompts(args.batch)
    if not all_prompts:
        print("[ERROR] No prompts found. Check output/image-prompts/batch-*.md files.")
        sys.exit(1)

    # Load progress
    completed = load_progress()

    # Filter
    pending = [
        p for p in all_prompts
        if p["num"] >= args.start
        and (args.force or p["num"] not in completed)
    ]

    # Also skip if file already exists on disk
    if not args.force:
        truly_pending = []
        for p in pending:
            output_path = LIBRARY_DIR / p["folder"].replace("library/", "") / p["filename"]
            if output_path.exists():
                print(f"  [SKIP] #{p['num']:03d} {p['filename']} — already exists")
                completed.add(p["num"])
            else:
                truly_pending.append(p)
        pending = truly_pending

    print(f"\n{'='*60}")
    print(f"  Total prompts: {len(all_prompts)}")
    print(f"  Already done:  {len(completed)}")
    print(f"  Pending:       {len(pending)}")
    print(f"{'='*60}\n")

    if args.reverse:
        pending = list(reversed(pending))

    if not pending:
        print("Nothing to generate. All images exist!")
        return

    if args.dry_run:
        for p in pending:
            output_path = LIBRARY_DIR / p["folder"].replace("library/", "") / p["filename"]
            print(f"  #{p['num']:03d} → {output_path}")
        print(f"\n  Would generate {len(pending)} images.")
        return

    # Init API client
    api_key = load_api_key()
    from google import genai
    client = genai.Client(api_key=api_key)

    print(f"Starting generation of {len(pending)} images...\n")

    success = 0
    failed = 0

    for i, p in enumerate(pending):
        output_path = LIBRARY_DIR / p["folder"].replace("library/", "") / p["filename"]
        print(f"[{i+1}/{len(pending)}] #{p['num']:03d} · {p['filename']}")
        print(f"    → {output_path}")

        ok = generate_image(client, p["prompt"], output_path)

        if ok:
            success += 1
            completed.add(p["num"])
            save_progress(completed)
            print(f"    [OK] Saved ({success} done, {len(pending)-i-1} remaining)")
        else:
            failed += 1
            print(f"    [FAIL] ({failed} failures so far)")

        # Rate limit delay (skip on last image)
        if i < len(pending) - 1:
            time.sleep(DELAY_BETWEEN_IMAGES)

    print(f"\n{'='*60}")
    print(f"  Generated: {success}")
    print(f"  Failed:    {failed}")
    print(f"  Total:     {len(completed)}/{len(all_prompts)} complete")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
