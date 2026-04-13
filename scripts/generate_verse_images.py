#!/usr/bin/env python3
"""
Generate images for today's Gita verse.

Reads the enriched verse JSON, generates image prompts, then for each slide:
  1. Try Gemini web (browser automation) if --gemini flag is passed
  2. Fall back to the best-matching library image

Updates imageSet in the verse JSON when done.

Usage:
    python scripts/generate_verse_images.py                    # library-only (default)
    python scripts/generate_verse_images.py --gemini           # try Gemini first, library fallback
    python scripts/generate_verse_images.py --props path.json  # custom verse file
    python scripts/generate_verse_images.py --dry-run          # show plan without generating
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LIBRARY_DIR = PROJECT_ROOT / "library"
GENERATED_DIR = LIBRARY_DIR / "generated"
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"
REF_MAP_PATH = PROJECT_ROOT / "scripts" / "reference_image_map.json"

sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None

# Import prompt generation from existing module
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
from generate_image_prompts import (
    generate_prompts,
    _infer_emotion,
    _get_verse_meaning,
)


# ---------------------------------------------------------------------------
# Library image index — build once at startup
# ---------------------------------------------------------------------------

def _build_library_index():
    """
    Scan library/ for usable images and build a searchable index.
    Each entry: { path, keywords, category, filename_stem }
    """
    index = []
    for dirpath, _, filenames in os.walk(LIBRARY_DIR):
        # Skip quarantine
        if "_quarantine" in dirpath:
            continue
        for fname in filenames:
            # Skip originals and non-images
            if ".original." in fname:
                continue
            ext = fname.rsplit(".", 1)[-1].lower()
            if ext not in ("png", "jpg", "jpeg"):
                continue

            fpath = Path(dirpath) / fname
            rel = fpath.relative_to(PROJECT_ROOT)
            stem = fpath.stem.lower()
            category = Path(dirpath).name  # scenes, modern, krishna, arjuna, etc.

            # Extract keywords from filename: split on hyphens and underscores
            keywords = set(re.split(r"[-_]", stem))
            # Remove pure numbers
            keywords = {k for k in keywords if not k.isdigit()}
            # Add the category itself
            keywords.add(category)

            index.append({
                "path": str(rel),
                "abs_path": str(fpath),
                "keywords": keywords,
                "category": category,
                "stem": stem,
            })
    return index


def _load_reference_map():
    """Load reference_image_map.json for character/emotion matching."""
    if REF_MAP_PATH.exists():
        with open(REF_MAP_PATH) as f:
            return json.load(f)
    return {}


# ---------------------------------------------------------------------------
# Library matching
# ---------------------------------------------------------------------------

def _score_image(entry, slide_type, prompt_text, props):
    """
    Score a library image against a slide's requirements.
    Higher score = better match. Returns 0 for no match.
    """
    score = 0
    prompt_lower = prompt_text.lower()
    speaker = props.get("speaker", "Sri Krishna").lower()
    chapter = props.get("chapter", 1)
    entry_kws = entry["keywords"]
    cat = entry["category"]

    # --- Category bonus based on slide type ---
    if slide_type == "daily_life":
        if cat == "modern":
            score += 50
        elif cat in ("scenes", "generated"):
            score += 5
        else:
            return 0  # character images don't fit daily_life
    elif slide_type == "speaker":
        # Speaker slides need the right character
        if "krishna" in speaker and cat == "krishna":
            score += 40
        elif "arjuna" in speaker and cat == "arjuna":
            score += 40
        elif "sanjaya" in speaker and cat in ("scenes",):
            score += 10
        elif "dhritarashtra" in speaker and cat in ("scenes",):
            score += 10
        elif cat in ("scenes", "modern"):
            score += 2
        else:
            # Wrong character
            if cat in ("krishna", "arjuna", "bhishma", "drona", "duryodhana", "karna", "abhimanyu", "pandavas"):
                return 0
    elif slide_type == "context":
        if cat == "scenes":
            score += 30
        elif cat in ("krishna", "arjuna"):
            score += 5
        else:
            score += 2
    elif slide_type == "hook":
        if cat == "scenes":
            score += 20
        elif cat in ("krishna", "arjuna") and cat.split()[0] in speaker:
            score += 15
        else:
            score += 5
    elif slide_type.startswith("stanza"):
        if cat == "scenes":
            score += 20
        elif cat in ("krishna", "arjuna"):
            score += 10
        else:
            score += 5
    elif slide_type == "arc":
        if cat == "scenes":
            score += 25
        else:
            score += 5

    # --- Keyword overlap between prompt text and image filename ---
    prompt_words = set(re.findall(r"[a-z]{3,}", prompt_lower))
    overlap = entry_kws & prompt_words
    score += len(overlap) * 8

    # --- Theme-specific keyword boosts ---
    theme_keywords = {
        "saffron": {"fire", "flame", "golden", "warm", "offering", "sacrifice"},
        "gold": {"divine", "light", "temple", "sacred", "blessing"},
        "blue": {"ocean", "sky", "cosmic", "krishna", "night", "monsoon"},
        "teal": {"river", "meditation", "peace", "forest", "sage"},
        "purple": {"twilight", "cosmic", "soul", "eternal", "transformation"},
        "crimson": {"war", "battle", "warrior", "fire", "intensity"},
    }
    theme = props.get("theme", "saffron")
    theme_kws = theme_keywords.get(theme, set())
    theme_overlap = entry_kws & theme_kws
    score += len(theme_overlap) * 5

    # --- Specific concept matching from prompt ---
    concept_pairs = [
        (["cosmic", "vishwarupa", "universe", "infinite"], {"vishwarupa", "cosmic", "universe"}),
        (["devotion", "bhakti", "surrender", "worship"], {"devotion", "bhakti", "offering", "prayer"}),
        (["karma", "action", "duty", "work"], {"karma", "action", "ripple", "ego"}),
        (["meditation", "still", "calm", "peace"], {"meditation", "dhyana", "cave", "mountain"}),
        (["battle", "war", "fight", "warrior"], {"battlefield", "warrior", "battle", "storm", "lightning"}),
        (["knowledge", "wisdom", "jnana", "discriminat"], {"knowledge", "jnana", "light", "mirror"}),
        (["tree", "banyan", "root"], {"banyan", "inverted", "purushottama"}),
        (["gunas", "sattva", "rajas", "tamas"], {"gunas", "sattva", "rajas", "tamas", "ropes", "binding"}),
        (["death", "soul", "eternal", "indestructible"], {"soul", "departing", "light", "eternal"}),
        (["anger", "lust", "greed", "desire"], {"demonic", "chains", "desire", "gates", "hell"}),
        (["liberation", "moksha", "free"], {"moksha", "surrender", "grace", "refuge"}),
        (["chariot", "horse", "rein"], {"chariot", "storm", "sunset"}),
        (["food", "sattvic", "rajasic", "tamasic"], {"food", "faith", "sacrifices"}),
    ]
    for prompt_triggers, image_kws in concept_pairs:
        if any(t in prompt_lower for t in prompt_triggers):
            matches = entry_kws & image_kws
            score += len(matches) * 12

    # --- Chapter-specific boosts ---
    if chapter == 11 and any(k in entry_kws for k in ("vishwarupa", "cosmic", "thousand")):
        score += 25
    if chapter == 1 and any(k in entry_kws for k in ("battlefield", "despair", "grief", "kurukshetra")):
        score += 20
    if chapter == 18 and any(k in entry_kws for k in ("moksha", "surrender", "clarity", "resolved")):
        score += 20

    # --- Penalty for generated/ images (prefer hand-curated) ---
    if cat == "generated":
        score -= 5

    # --- Penalty for "unknown" or "default" images ---
    if "unknown" in entry_kws or "default" in entry_kws:
        score -= 10

    return max(score, 0)


def _match_from_reference_map(ref_map, slide_type, prompt_text, props):
    """
    Check reference_image_map.json for an exact character+emotion match.
    Returns a file path (relative to project root) or None.
    """
    speaker = props.get("speaker", "Sri Krishna")
    chapter = props.get("chapter", 1)
    prompt_lower = prompt_text.lower()

    # Determine which characters to check
    characters_to_check = []
    if slide_type == "speaker":
        if "krishna" in speaker.lower():
            characters_to_check = ["krishna"]
        elif "arjuna" in speaker.lower():
            characters_to_check = ["arjuna"]
        elif "sanjaya" in speaker.lower():
            characters_to_check = ["krishna", "arjuna"]
        else:
            characters_to_check = ["krishna"]
    else:
        characters_to_check = ["krishna", "arjuna", "scenes"]

    for char_key in characters_to_check:
        char_data = ref_map.get(char_key, {})
        if not isinstance(char_data, dict):
            continue
        for emotion_key, emotion_data in char_data.items():
            if not isinstance(emotion_data, dict):
                continue
            triggers = emotion_data.get("triggers", [])
            files = emotion_data.get("files", [])
            if not files:
                continue
            # Check triggers against prompt and chapter
            match_count = 0
            for trigger in triggers:
                if trigger.startswith("chapter:"):
                    try:
                        ch = int(trigger.split(":")[1])
                        if ch == chapter:
                            match_count += 3
                    except ValueError:
                        pass
                elif trigger.startswith("verse:"):
                    verse_id = trigger.split(":")[1]
                    verse_num = props.get("verse", 0)
                    if f"{chapter}.{verse_num}" in verse_id:
                        match_count += 5
                elif trigger.lower() in prompt_lower:
                    match_count += 2

            if match_count >= 4:
                # Pick the first available file
                for fpath in files:
                    abs_path = PROJECT_ROOT / fpath
                    if abs_path.exists():
                        return fpath
    return None


def find_best_library_image(slide_type, prompt_text, props, lib_index, ref_map, used_paths):
    """
    Find the best matching library image for a slide.
    Returns (relative_path, abs_path) or (None, None).
    """
    # 1. Try reference_image_map first (high-quality curated matches)
    ref_match = _match_from_reference_map(ref_map, slide_type, prompt_text, props)
    if ref_match and ref_match not in used_paths:
        abs_path = str(PROJECT_ROOT / ref_match)
        return ref_match, abs_path

    # 2. Score all library images and pick the best unused one
    scored = []
    for entry in lib_index:
        if entry["path"] in used_paths:
            continue
        s = _score_image(entry, slide_type, prompt_text, props)
        if s > 0:
            scored.append((s, entry))

    scored.sort(key=lambda x: -x[0])

    if scored:
        best = scored[0][1]
        return best["path"], best["abs_path"]

    return None, None


# ---------------------------------------------------------------------------
# Gemini web generation (optional)
# ---------------------------------------------------------------------------

def try_gemini_generation(prompt_text, output_path, page):
    """
    Use an existing Gemini browser page to generate an image.
    Returns True on success, False on failure.
    Imports helpers from generate_images_gemini_web.
    """
    from generate_images_gemini_web import (
        wait_for_chat_input,
        inject_prompt,
        click_send,
        is_response_streaming,
        response_was_stopped,
        find_generated_image,
        download_generated_image,
        upscale_to_instagram,
        GEMINI_URL,
        IMAGE_WAIT_TIMEOUT,
    )

    try:
        # Navigate to a fresh chat
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
        time.sleep(3)

        input_el = wait_for_chat_input(page, timeout_s=30)
        if not input_el:
            print("    [GEMINI] Chat input not found")
            return False

        # Build the Gemini prompt with portrait instruction
        gemini_prompt = (
            f"Generate a high-resolution portrait 9:16 image (1080x1920), "
            f"ultra detailed, best quality: {prompt_text[:2000]}"
        )

        if not inject_prompt(page, input_el, gemini_prompt):
            print("    [GEMINI] Failed to inject prompt")
            return False

        time.sleep(0.5)
        click_send(page)
        print("    [GEMINI] Prompt sent, waiting for image...")

        # Wait for generation
        time.sleep(10)
        deadline = time.time() + IMAGE_WAIT_TIMEOUT
        while time.time() < deadline:
            if response_was_stopped(page):
                print("    [GEMINI] Response was stopped")
                return False
            if not is_response_streaming(page):
                break
            time.sleep(3)

        time.sleep(3)
        img_el, src = find_generated_image(page)
        if not img_el or not src:
            print("    [GEMINI] No generated image found")
            return False

        if download_generated_image(page, img_el, src, output_path):
            upscale_to_instagram(output_path)
            return True

        return False
    except Exception as e:
        print(f"    [GEMINI] Error: {e}")
        return False


def launch_gemini_browser():
    """Launch a Playwright browser for Gemini. Returns (playwright, browser, page) or raises."""
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    user_data = Path.home() / ".gemini-chrome-profile"
    browser = pw.chromium.launch_persistent_context(
        str(user_data),
        headless=False,
        viewport={"width": 1920, "height": 1080},
        args=["--disable-blink-features=AutomationControlled"],
    )
    page = browser.pages[0] if browser.pages else browser.new_page()

    from generate_images_gemini_web import GEMINI_URL, wait_for_chat_input

    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)
    print("[GEMINI] Waiting for chat to load...")
    input_el = wait_for_chat_input(page, timeout_s=60)
    if not input_el:
        raise RuntimeError("Could not connect to Gemini chat. Log in manually if needed.")
    print("[GEMINI] Connected!")
    return pw, browser, page


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run(props_path, use_gemini=False, dry_run=False):
    with open(props_path) as f:
        props = json.load(f)

    chapter = props.get("chapter", "?")
    verse = props.get("verse", "?")
    speaker = props.get("speaker", "Sri Krishna")

    print(f"\n{'=' * 60}")
    print(f"  BG {chapter}.{verse} — {props.get('chapterNameEnglish', '')}")
    print(f"  Speaker: {speaker}  |  Theme: {props.get('theme', 'saffron')}")
    print(f"  Mode: {'Gemini + Library fallback' if use_gemini else 'Library only'}")
    print(f"{'=' * 60}\n")

    # Generate prompts
    prompts = generate_prompts(props)
    print(f"Slides to generate: {len(prompts)}")
    for p in prompts:
        print(f"  {p['position']}. {p['role']:40s} → {p['filename']}")
    print()

    if dry_run:
        print("[DRY RUN] Would generate the above slides. Exiting.")
        return

    # Build library index
    lib_index = _build_library_index()
    ref_map = _load_reference_map()
    print(f"Library index: {len(lib_index)} images available\n")

    # Optionally launch Gemini browser
    pw, browser, page = None, None, None
    gemini_available = False
    if use_gemini:
        try:
            pw, browser, page = launch_gemini_browser()
            gemini_available = True
        except Exception as e:
            print(f"[WARN] Gemini unavailable: {e}")
            print("       Falling back to library images only.\n")

    # Process each slide
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    image_set = []
    used_paths = set()
    results = {"gemini": 0, "library": 0, "failed": 0}

    for p in prompts:
        slide_type = p["slide"]
        filename = p["filename"]
        prompt_text = p["prompt"]
        output_path = GENERATED_DIR / filename
        rel_output = f"library/generated/{filename}"

        print(f"[{p['position']}/{len(prompts)}] {p['role']}")

        success = False

        # Step 1: Try Gemini if available
        if gemini_available:
            print(f"  Trying Gemini...")
            success = try_gemini_generation(prompt_text, output_path, page)
            if success:
                print(f"  -> Generated via Gemini: {rel_output}")
                image_set.append(rel_output)
                used_paths.add(rel_output)
                results["gemini"] += 1
                time.sleep(5)  # cooldown between Gemini requests
                continue

        # Step 2: Fall back to library
        print(f"  Matching from library...")
        lib_rel, lib_abs = find_best_library_image(
            slide_type, prompt_text, props, lib_index, ref_map, used_paths
        )

        if lib_rel:
            # Copy to generated/ for consistency
            dest = GENERATED_DIR / filename
            shutil.copy2(lib_abs, str(dest))
            print(f"  -> Library match: {lib_rel}")
            image_set.append(rel_output)
            used_paths.add(lib_rel)
            results["library"] += 1
        else:
            print(f"  -> No match found!")
            image_set.append(rel_output)  # placeholder path
            results["failed"] += 1

        print()

    # Clean up Gemini browser
    if browser:
        try:
            browser.close()
        except Exception:
            pass
    if pw:
        try:
            pw.stop()
        except Exception:
            pass

    # Update imageSet in the verse JSON
    props["imageSet"] = image_set
    with open(props_path, "w") as f:
        json.dump(props, f, ensure_ascii=False, indent=2)
        f.write("\n")

    # Summary
    print(f"\n{'=' * 60}")
    print(f"  Results for BG {chapter}.{verse}")
    print(f"  Gemini generated: {results['gemini']}")
    print(f"  Library matched:  {results['library']}")
    print(f"  Failed:           {results['failed']}")
    print(f"  imageSet updated in: {props_path}")
    print(f"{'=' * 60}")
    print(f"\nimageSet:")
    for img in image_set:
        exists = (PROJECT_ROOT / img).exists()
        status = "OK" if exists else "MISSING"
        print(f"  [{status}] {img}")


def main():
    parser = argparse.ArgumentParser(description="Generate images for today's Gita verse")
    parser.add_argument("--props", help="Path to props JSON (default: latest_gita_verse.json)")
    parser.add_argument("--gemini", action="store_true", help="Try Gemini web generation first")
    parser.add_argument("--dry-run", action="store_true", help="Show plan without generating")
    args = parser.parse_args()

    props_path = args.props or str(LATEST_JSON)
    if not Path(props_path).exists():
        print(f"Error: {props_path} not found")
        sys.exit(1)

    run(props_path, use_gemini=args.gemini, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
