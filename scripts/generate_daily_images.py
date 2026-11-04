#!/usr/bin/env python3
"""
Auto-generate images for today's verse using Gemini web chat (Playwright).

Reads the daily image-prompts.json, generates each image via browser
automation, checks for watermarks, and saves clean images to the library
based on the reference_image_map.json character/emotion mapping.

Watermark handling (per image):
  Attempt 1: Generate image. If watermark detected -> try automated removal.
  Attempt 2: If still watermarked -> regenerate with tweaked prompt.
  Attempt 3: If still watermarked -> regenerate one more time.
  Fallback:  After 3 failed attempts -> search library for a matching image.

Clean images are auto-saved to the library (krishna/, arjuna/, scenes/, modern/).

Usage:
    python scripts/generate_daily_images.py                  # generate for today (2 parallel tabs)
    python scripts/generate_daily_images.py --date 2026-04-11
    python scripts/generate_daily_images.py --dry-run        # show what would be generated
    python scripts/generate_daily_images.py --force          # regenerate even if exists
    python scripts/generate_daily_images.py --skip-library   # don't save to library
    python scripts/generate_daily_images.py --sequential     # single tab (default; parallel tabs are NOT supported:
                                                             #   Gemini web rate-limits them and Playwright's sync API
                                                             #   is not thread-safe)
    python scripts/generate_daily_images.py --workers 2      # experimental, unsupported
    python scripts/generate_daily_images.py --full-quality   # 4 retry attempts per image (slower)

Requires:
    pip install playwright Pillow
    playwright install chromium
"""

import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LIBRARY_DIR = PROJECT_ROOT / "library"
QUARANTINE_DIR = LIBRARY_DIR / "_quarantine" / "watermarked"
REFERENCE_MAP_PATH = PROJECT_ROOT / "scripts" / "reference_image_map.json"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"

DELAY_BETWEEN_IMAGES = 4  # seconds between Gemini-web generations (rate-limit courtesy; keep)
POLL_INTERVAL = 2         # seconds between checks for the generated <img> (was 5: ~3 s saved per image)
# Slides served from the curated library first (PERF I1e): the scriptural/speaker slide is where iconography
# errors are most costly and where the library is strongest. Empty string disables.
LIBRARY_FIRST_SLIDES = tuple(x.strip() for x in os.environ.get("GITA_LIBRARY_FIRST_SLIDES", "stanza,speaker").split(",") if x.strip())
# Every first prompt already asks for a clean image (PERF I5) so fewer generations need a watermark retry.
CLEAN_SUFFIX = "\n\nNo text, no captions, no logos, no watermarks or stamps of any kind in the image."
MAX_RETRIES = 3           # retries per API call (with exponential backoff)
MAX_WATERMARK_ATTEMPTS = 2  # total generate attempts before falling back to library (OPTIMIZED: 2 for speed, use --full-quality for 4)
DEFAULT_PARALLEL_WORKERS = 1  # single tab. Parallel tabs are unsupported (rate limits + sync-API thread affinity).

# Module-level cache for reference image map (avoid reloading JSON multiple times)
_reference_map_cache = None

# Slide type -> library folder mapping
SLIDE_TO_FOLDER = {
    "hook": "scenes",
    "speaker": None,       # determined by verse speaker
    "context": "scenes",
    "stanza": None,        # determined by content
    "english": "scenes",   # english slide multi-image visuals
    "daily_life": "modern",
    "arc": "scenes",
}


IMAGE_WAIT_TIMEOUT = 180  # seconds — max wait for Gemini to generate an image


# ── Prompt-hash index: identical prompts across angles (e.g. the stanza slide) are generated once ──────
# Filenames are per-angle now ({angle}-hook-2-47.png); without this index the fix would multiply Gemini
# time by the number of angles even when the prompt text is byte-identical.

def _prompt_key(prompt_text: str) -> str:
    import hashlib
    return hashlib.sha256(prompt_text.strip().encode("utf-8")).hexdigest()[:20]


def _index_path(images_dir: Path) -> Path:
    return images_dir / ".prompt-index.json"


def _index_load(images_dir: Path) -> dict:
    try:
        with open(_index_path(images_dir)) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _index_record(images_dir: Path, prompt_text: str, filename: str) -> None:
    idx = _index_load(images_dir)
    idx[_prompt_key(prompt_text)] = filename
    tmp = _index_path(images_dir).with_suffix(".tmp")
    tmp.write_text(json.dumps(idx, indent=2))
    tmp.replace(_index_path(images_dir))


_api_providers_cache = None


def _api_providers():
    global _api_providers_cache
    if _api_providers_cache is None:
        try:
            from image_providers import providers_from_env
            _api_providers_cache = providers_from_env()
        except Exception as e:  # noqa: BLE001
            print(f"  [providers] unavailable: {e}")
            _api_providers_cache = []
    return _api_providers_cache


_browser_session = None


def _browser_used() -> bool:
    return bool(_browser_session and _browser_session.get("page") is not None)


def _timing_record(images_dir: Path, filename: str, provider: str, seconds: float, result: str) -> None:
    """Append one per-image timing row to images/.timings.jsonl (read by flow/report.py)."""
    try:
        with open(images_dir / ".timings.jsonl", "a") as f:
            f.write(json.dumps({"file": filename, "provider": provider, "seconds": round(seconds, 1), "result": result,
                                "at": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")
    except OSError:
        pass


def reuse_from_index(images_dir: Path, prompt: dict, output_path: Path) -> bool:
    """Copy an already-generated image with the identical prompt to output_path. True if reused."""
    src_name = _index_load(images_dir).get(_prompt_key(prompt["prompt"]))
    if not src_name:
        return False
    src = images_dir / src_name
    if not src.exists() or src == output_path:
        return False
    shutil.copy2(src, output_path)
    return True


def check_watermark(image_path: Path) -> bool:
    """
    Check if image has a Gemini watermark.

    Primary: uses GeminiEngine from remove-ai-watermarks (detects star/sparkle
    watermarks that Gemini currently adds).
    Fallback: brightness heuristics for older text/logo style watermarks.

    Returns True if watermark detected, False if clean.
    """
    # Primary: GeminiEngine detection (handles modern star/sparkle watermarks)
    try:
        from remove_ai_watermarks.gemini_engine import GeminiEngine
        import cv2

        engine = GeminiEngine()
        img_cv = cv2.imread(str(image_path))
        if img_cv is not None:
            result = engine.detect_watermark(img_cv)
            if result.detected and result.confidence >= 0.50:
                return True
            return False
    except ImportError:
        pass  # library not installed, fall through to brightness heuristics
    except Exception:
        pass  # engine error, fall through

    # Fallback: brightness heuristics (catches old-style bright text/logo watermarks)
    try:
        from PIL import Image
        import statistics

        img = Image.open(image_path).convert("RGB")
        w, h = img.size

        # Check bottom-right corner (last 8% width, last 4% height)
        crop_x = int(w * 0.92)
        crop_y = int(h * 0.96)
        corner = img.crop((crop_x, crop_y, w, h))

        pixels = list(corner.getdata())
        if not pixels:
            return False

        brightnesses = [(r + g + b) / 3 for r, g, b in pixels]
        avg_brightness = statistics.mean(brightnesses)
        brightness_stdev = statistics.stdev(brightnesses) if len(brightnesses) > 1 else 0

        if avg_brightness > 200 and brightness_stdev < 30:
            return True

        bright_count = sum(1 for b in brightnesses if b > 220)
        bright_ratio = bright_count / len(brightnesses)
        if bright_ratio > 0.3 and brightness_stdev > 60:
            return True

        # Check bottom-center strip too
        center_x1 = int(w * 0.35)
        center_x2 = int(w * 0.65)
        center_y1 = int(h * 0.97)
        bottom_center = img.crop((center_x1, center_y1, center_x2, h))
        bc_pixels = list(bottom_center.getdata())
        if bc_pixels:
            bc_bright = [(r + g + b) / 3 for r, g, b in bc_pixels]
            bc_avg = statistics.mean(bc_bright)
            bc_stdev = statistics.stdev(bc_bright) if len(bc_bright) > 1 else 0
            if bc_avg > 200 and bc_stdev < 25:
                return True

    except ImportError:
        return False
    except Exception:
        return False

    return False


def determine_library_folder(slide_type: str, verse_data: dict) -> str:
    """
    Determine which library folder an image belongs in based on
    slide type and verse metadata.

    Returns folder name relative to library/ (e.g., "krishna", "scenes").
    """
    # Direct mapping for known types
    base_type = slide_type.split("_")[0] if "_" in slide_type else slide_type
    # stanza_1, stanza_2 -> stanza; english_1, english_2 -> english
    if base_type.startswith("stanza"):
        base_type = "stanza"
    elif base_type.startswith("english"):
        base_type = "english"

    folder = SLIDE_TO_FOLDER.get(base_type)
    if folder:
        return folder

    # Speaker slide -> character folder
    if base_type == "speaker":
        speaker = verse_data.get("speaker", "Sri Krishna")
        speaker_to_folder = {
            "Sri Krishna": "krishna",
            "Arjuna": "arjuna",
            "Sanjaya": "scenes",
            "Dhritarashtra": "scenes",
        }
        return speaker_to_folder.get(speaker, "scenes")

    # Stanza slide -> determine by speaker and theme
    if base_type == "stanza":
        speaker = verse_data.get("speaker", "Sri Krishna")
        theme = verse_data.get("theme", "saffron")
        # If the prompt is about a specific character, use their folder
        if speaker == "Sri Krishna" and theme in ("blue", "gold"):
            return "krishna"
        elif speaker == "Arjuna" and theme == "crimson":
            return "arjuna"
        # Default stanza images go to scenes
        return "scenes"

    return "scenes"


def determine_emotion_tag(slide_type: str, verse_data: dict) -> str:
    """
    Determine the emotion/category tag for library filename based on
    verse metadata (used for the reference_image_map matching).
    """
    theme = verse_data.get("theme", "saffron")
    yoga_path = verse_data.get("yogaPath", "")

    theme_to_emotion = {
        "saffron": "duty-action",
        "gold": "divine-blessing",
        "blue": "devotion",
        "teal": "meditation-peace",
        "purple": "metaphysical",
        "crimson": "conflict-despair",
    }

    base_emotion = theme_to_emotion.get(theme, "general")

    # Slide-specific overrides
    if slide_type == "hook":
        return f"hook-{base_emotion}"
    if slide_type == "speaker":
        speaker = verse_data.get("speaker", "Sri Krishna").lower().replace(" ", "-")
        return f"{speaker}-{base_emotion}"
    if slide_type == "daily_life":
        return "modern-life"
    if slide_type == "context":
        return f"scene-{base_emotion}"

    return base_emotion


def save_to_library(image_path: Path, slide_type: str, verse_data: dict):
    """
    Save a generated image to the appropriate library folder.

    Returns the library path if saved, None if skipped.
    """
    folder = determine_library_folder(slide_type, verse_data)
    emotion = determine_emotion_tag(slide_type, verse_data)
    chapter = verse_data.get("chapter", 0)
    verse = verse_data.get("verse", 0)

    # Build library filename: {emotion}-ch{chapter}-v{verse}.png
    ext = image_path.suffix
    lib_filename = f"{emotion}-ch{chapter}-v{verse}{ext}"
    lib_path = LIBRARY_DIR / folder / lib_filename

    # Don't overwrite existing library images
    if lib_path.exists():
        # Add numeric suffix
        for n in range(2, 10):
            alt = LIBRARY_DIR / folder / f"{emotion}-ch{chapter}-v{verse}-{n}{ext}"
            if not alt.exists():
                lib_path = alt
                break
        else:
            return None  # All slots taken

    lib_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(image_path, lib_path)
    return lib_path


def generate_image_once(page, prompt_text: str, output_path: Path, reference_image: Path = None) -> bool:
    """
    Generate a single image via Gemini web chat (Playwright browser automation).

    Args:
        page: Playwright page object
        prompt_text: The image generation prompt
        output_path: Where to save the generated image
        reference_image: Optional path to a reference image from library to upload

    Returns:
        True if image was successfully generated and saved
    """
    from generate_images_gemini_web import (
        wait_for_chat_input, inject_prompt, click_send,
        find_generated_image, download_generated_image,
        is_response_streaming, response_was_stopped,
        upscale_to_instagram, upload_image_to_chat, GEMINI_URL,
    )

    print(f"      [LOG] Playwright | Prompt length: {len(prompt_text)} chars")
    print(f"      [LOG] Prompt preview: {prompt_text[:120]}...")
    if reference_image:
        print(f"      [LOG] Using reference image: {reference_image.name}")

    try:
        # Navigate to a fresh chat
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
        time.sleep(2)

        input_el = wait_for_chat_input(page, timeout_s=30)
        if not input_el:
            print("      [LOG] Could not find chat input")
            return False

        # If reference image provided, upload it first
        if reference_image and reference_image.exists():
            print(f"      [LOG] Uploading reference image...")
            if not upload_image_to_chat(page, reference_image):
                print("      [LOG] Reference image upload failed, continuing without it")
            else:
                print(f"      [LOG] Reference image uploaded successfully")
                time.sleep(1)
                # Re-find input after upload (DOM may have changed)
                input_el = wait_for_chat_input(page, timeout_s=10)
                if not input_el:
                    print("      [LOG] Chat input lost after upload")
                    return False

        gen_prompt = (
            f"Generate a high-resolution portrait 9:16 image (1080x1920), "
            f"ultra detailed, best quality"
        )
        if reference_image:
            gen_prompt += f", using the uploaded image as style and composition reference"
        gen_prompt += f": {prompt_text}"

        if not inject_prompt(page, input_el, gen_prompt):
            print("      [LOG] Could not inject prompt")
            return False

        time.sleep(0.5)
        if not click_send(page):
            print("      [LOG] Could not send prompt")
            return False

        print(f"      [LOG] Sent. Waiting for image generation...")

        # Poll for generated image
        poll_start = time.time()
        img_el = None
        img_src = None

        last_log = 0
        while time.time() - poll_start < IMAGE_WAIT_TIMEOUT:
            time.sleep(POLL_INTERVAL)
            elapsed = int(time.time() - poll_start)

            img_el, img_src = find_generated_image(page)
            if img_el and img_src:
                print(f"      [LOG] Found generated image ({elapsed}s)")
                break

            if response_was_stopped(page):
                print(f"      [LOG] Response was stopped by Gemini ({elapsed}s)")
                break

            streaming = is_response_streaming(page)
            if streaming:
                if elapsed - last_log >= 15:
                    last_log = elapsed
                    print(f"      [LOG] Still generating... ({elapsed}s)")
            else:
                if elapsed > 30:
                    time.sleep(1)
                    img_el, img_src = find_generated_image(page)
                    if img_el and img_src:
                        print(f"      [LOG] Found generated image ({elapsed}s)")
                    break

        if img_el and img_src:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            if download_generated_image(page, img_el, img_src, output_path):
                upscale_to_instagram(output_path)
                size_bytes = output_path.stat().st_size
                print(f"      [LOG] Saved to {output_path.name} ({size_bytes:,} bytes)")
                return True
            else:
                print("      [LOG] Image found but download failed")
                return False
        else:
            print(f"      [LOG] No generated image found after {IMAGE_WAIT_TIMEOUT}s")
            return False

    except Exception as e:
        print(f"      [LOG] Exception: {type(e).__name__}: {e}")
        return False


def try_remove_watermark(image_path: Path) -> bool:
    """
    Attempt to remove watermark using remove_gemini_watermark.py engine.
    Returns True if watermark was successfully removed, False otherwise.
    """
    try:
        from remove_ai_watermarks.gemini_engine import GeminiEngine
        import cv2

        engine = GeminiEngine()
        img_cv = cv2.imread(str(image_path))
        if img_cv is None:
            return False

        result = engine.detect_watermark(img_cv)
        if not result.detected or result.confidence < 0.50:
            # Engine can't detect it — might be a different kind of watermark
            return False

        cleaned = engine.remove_watermark(img_cv)

        ext = image_path.suffix.lower()
        if ext in (".jpg", ".jpeg"):
            cv2.imwrite(str(image_path), cleaned, [cv2.IMWRITE_JPEG_QUALITY, 95])
        else:
            cv2.imwrite(str(image_path), cleaned)

        print(f"      Watermark removed (confidence: {result.confidence:.2f})")
        return True

    except ImportError:
        print(f"      remove-ai-watermarks not installed — skipping auto-removal")
        return False
    except Exception as e:
        print(f"      Removal failed: {e}")
        return False


def find_reference_image(slide_type: str, verse_data: dict):
    """
    Find a suitable reference image from the library to guide generation.

    This selects an image with similar style, character, or mood that Gemini
    can use as a visual reference while generating the new image.

    Args:
        slide_type: Type of slide (hook, speaker, stanza, daily_life, etc.)
        verse_data: The verse JSON data with theme, yoga path, etc.

    Returns:
        Path to a library image to use as reference, or None
    """
    global _reference_map_cache

    if not REFERENCE_MAP_PATH.exists():
        return None

    # Load reference map from cache or file (cached to avoid reloading on every call)
    if _reference_map_cache is None:
        with open(REFERENCE_MAP_PATH) as f:
            _reference_map_cache = json.load(f)

    ref_map = _reference_map_cache

    # Build keyword set from verse data
    keywords = set()
    theme = verse_data.get("theme", "")
    if theme:
        keywords.add(theme.lower())
    yoga_path = verse_data.get("yogaPath", "")
    for word in yoga_path.lower().split():
        keywords.add(word)
    summary = verse_data.get("overallSummary", "").lower()
    for word in summary.split():
        if len(word) > 4:
            keywords.add(word)
    speaker = verse_data.get("speaker", "Sri Krishna")

    # Determine which folder to search based on slide type
    base_type = slide_type.split("_")[0] if "_" in slide_type else slide_type
    if base_type.startswith("stanza"):
        base_type = "stanza"

    search_sections = []
    if base_type == "speaker" or base_type == "stanza":
        if "Krishna" in speaker:
            search_sections.append("krishna")
        elif "Arjuna" in speaker:
            search_sections.append("arjuna")
    if base_type in ("hook", "context", "arc"):
        search_sections.append("scenes")
    if base_type == "daily_life":
        search_sections.append("modern")

    # Fallback to krishna and scenes
    if "krishna" not in search_sections:
        search_sections.append("krishna")
    if "scenes" not in search_sections:
        search_sections.append("scenes")

    # Find best matching image from reference map
    for section in search_sections:
        section_data = ref_map.get(section, {})
        for emotion, data in section_data.items():
            triggers = data.get("triggers", [])
            files = data.get("files", [])

            # Check for keyword matches
            for trigger in triggers:
                trigger_lower = trigger.lower()
                if trigger_lower in keywords or any(trigger_lower in kw for kw in keywords):
                    # Found a match — return first existing file
                    for f in files:
                        if _icon_forbidden(f, chapter):
                            continue   # post-Gita events / out-of-chapter Vishvarupa never illustrate a Gita verse
                        full_path = LIBRARY_DIR / f.replace("library/", "")
                        if full_path.exists():
                            return full_path
                        # Try public dir
                        pub_path = PROJECT_ROOT / "remotion-template" / "public" / f
                        if pub_path.exists():
                            return pub_path

    # If no reference map match, pick a random image from the target folder
    folder = determine_library_folder(slide_type, verse_data)
    folder_path = LIBRARY_DIR / folder
    if folder_path.exists():
        images = list(folder_path.glob("*.png")) + list(folder_path.glob("*.jpg")) + list(folder_path.glob("*.jpeg"))
        images = [i for i in images if not _icon_forbidden(f"library/{folder}/{i.name}", chapter)]
        if images:
            import random
            return random.choice(images[:5])  # Pick from first 5 to avoid always same ref

    return None


def _icon_forbidden(path, chapter) -> bool:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from iconography import is_forbidden_library_path
        return is_forbidden_library_path(str(path), int(chapter or 0))
    except Exception:  # noqa: BLE001
        return False


def find_library_fallback(slide_type: str, verse_data: dict):
    """
    Search the library for an existing image that matches this slide's
    character/emotion needs. Uses the reference_image_map.json triggers.

    Returns path to a matching library image, or None if nothing found.
    """
    if not REFERENCE_MAP_PATH.exists():
        return None

    with open(REFERENCE_MAP_PATH) as f:
        ref_map = json.load(f)

    # Build a simple keyword set from verse data
    keywords = set()
    theme = verse_data.get("theme", "")
    if theme:
        keywords.add(theme)
    yoga_path = verse_data.get("yogaPath", "")
    for word in yoga_path.lower().split():
        keywords.add(word)
    summary = verse_data.get("overallSummary", "").lower()
    for word in summary.split():
        if len(word) > 4:
            keywords.add(word)
    speaker = verse_data.get("speaker", "Sri Krishna")
    chapter = verse_data.get("chapter", 0)

    # Determine which character sections to search
    search_sections = []
    base_type = slide_type.split("_")[0] if "_" in slide_type else slide_type
    if base_type.startswith("stanza"):
        base_type = "stanza"

    if base_type == "speaker" or base_type == "stanza":
        if "Krishna" in speaker:
            search_sections.append("krishna")
        elif "Arjuna" in speaker:
            search_sections.append("arjuna")
    if base_type in ("hook", "context", "arc"):
        search_sections.append("scenes")
    if base_type == "daily_life":
        search_sections.append("modern")
    # Always fall back to krishna default and scenes
    if "krishna" not in search_sections:
        search_sections.append("krishna")
    if "scenes" not in search_sections:
        search_sections.append("scenes")

    public_dir = PROJECT_ROOT / "remotion-template" / "public"

    for section in search_sections:
        section_data = ref_map.get(section, {})
        for emotion, data in section_data.items():
            triggers = data.get("triggers", [])
            files = data.get("files", [])

            # Check if any trigger matches our keywords
            matched = False
            for trigger in triggers:
                if trigger.startswith("chapter:"):
                    try:
                        if int(trigger.split(":")[1]) == chapter:
                            matched = True
                            break
                    except (ValueError, IndexError):
                        continue
                elif trigger.lower() in keywords or any(trigger.lower() in kw for kw in keywords):
                    matched = True
                    break

            if matched and files:
                # Return the first file that actually exists
                for f in files:
                    full_path = public_dir / f
                    if full_path.exists():
                        return full_path
                # Try library dir directly
                for f in files:
                    lib_path = PROJECT_ROOT / f
                    if lib_path.exists():
                        return lib_path

    # Last resort: grab any image from the determined folder
    folder = determine_library_folder(slide_type, verse_data)
    folder_path = LIBRARY_DIR / folder
    if folder_path.exists():
        images = list(folder_path.glob("*.png")) + list(folder_path.glob("*.jpeg")) + list(folder_path.glob("*.jpg"))
        if images:
            return images[0]

    return None


def generate_clean_image(page, prompt: dict, output_path: Path,
                         verse_data: dict, skip_library: bool,
                         use_reference: bool = True) -> str:
    """Timing wrapper: records provider + seconds per image, then delegates."""
    t0 = time.time()
    _provider_used["name"] = "browser"
    result = _generate_clean_image_inner(page, prompt, output_path, verse_data, skip_library, use_reference)
    _timing_record(output_path.parent, prompt.get("filename", output_path.name), _provider_used["name"],
                   time.time() - t0, result)
    return result


_provider_used = {"name": "browser"}


def _generate_clean_image_inner(page, prompt: dict, output_path: Path,
                                verse_data: dict, skip_library: bool,
                                use_reference: bool = True) -> str:
    """
    Generate a clean image with full watermark retry logic.

    Attempt 1: Generate with optional reference image. If watermarked -> try automated removal.
    Attempt 2: Regenerate with tweaked prompt.
    Attempt 3: Regenerate one more time.
    Fallback:  Search library for matching image.

    Args:
        page: Playwright page object
        prompt: Prompt dict with "prompt" and "slide" keys
        output_path: Where to save the generated image
        verse_data: Verse JSON data
        skip_library: If True, don't save to library
        use_reference: If True, find and upload a reference image to guide generation

    Returns: "clean", "library_fallback", or "failed"
    """
    prompt_text = prompt["prompt"]
    slide_type = prompt["slide"]

    # --- Library first for the scriptural/speaker slide (PERF I1e) ---
    if any(slide_type.startswith(x) for x in LIBRARY_FIRST_SLIDES):
        lib = find_library_fallback(slide_type, verse_data)
        if lib:
            shutil.copy2(lib, output_path)
            rel = lib.relative_to(PROJECT_ROOT) if str(lib).startswith(str(PROJECT_ROOT)) else lib
            print(f"    [LIBRARY-FIRST] {slide_type}: using curated {rel}")
            _provider_used["name"] = "library"
            return "library_first"

    # --- Direct API providers before the browser (image_providers.py; each has a daily cap).
    #     Routed per slide: iconography-bearing slides → Gemini, modern scenes → Cloudflare (9:16 native). ---
    try:
        from image_providers import route as _route
        ordered = _route(slide_type, prompt_text, _api_providers())
    except Exception:  # noqa: BLE001
        ordered = _api_providers()
    for prov in ordered:
        if not prov.available():
            continue
        print(f"    [API:{prov.name}] Generating ({prov.remaining()} left today)...")
        if prov.generate(prompt_text, output_path):
            _provider_used["name"] = prov.name
            if not check_watermark(output_path):
                _index_record(output_path.parent, prompt_text, output_path.name)
                if not skip_library:
                    lib_path = save_to_library(output_path, slide_type, verse_data)
                    if lib_path:
                        print(f"      Saved to library: {lib_path.relative_to(PROJECT_ROOT)}")
                return "clean"
            print(f"      [API:{prov.name}] watermark detected; trying removal once")
            if try_remove_watermark(output_path) and not check_watermark(output_path):
                _index_record(output_path.parent, prompt_text, output_path.name)
                return "clean"

    # --- Gemini web (Playwright, single tab). The browser is launched lazily on first use. ---
    page = page() if callable(page) else page
    if page is None:
        print("    [SKIP] no browser session available and no API provider succeeded")
        fallback = find_library_fallback(slide_type, verse_data)
        if fallback:
            shutil.copy2(fallback, output_path)
            return "library_fallback"
        return "failed"

    # Find reference image if requested
    reference_image = None
    if use_reference:
        reference_image = find_reference_image(slide_type, verse_data)
        if reference_image:
            print(f"    [REFERENCE] Using: {reference_image.name}")

    for attempt in range(1, MAX_WATERMARK_ATTEMPTS + 1):
        # --- Generate ---
        # On retry attempts, tweak the prompt to get a different result
        current_prompt = prompt_text + CLEAN_SUFFIX
        if attempt > 1:
            current_prompt = (
                prompt_text + f"\n\nIMPORTANT: Generate a completely clean image with "
                f"absolutely no watermarks, no text stamps, no logos, no overlays "
                f"of any kind. (Retry attempt {attempt})"
            )

        print(f"    [Attempt {attempt}/{MAX_WATERMARK_ATTEMPTS}] Generating...")
        ok = generate_image_once(page, current_prompt, output_path, reference_image=reference_image)

        if not ok:
            print(f"      Generation failed")
            time.sleep(3)
            continue

        size_kb = output_path.stat().st_size // 1024
        print(f"      Generated: {size_kb} KB")

        # --- Watermark check ---
        has_watermark = check_watermark(output_path)

        if not has_watermark:
            print(f"      Clean — no watermark")
            _index_record(output_path.parent, prompt_text, output_path.name)

            # Save to library
            if not skip_library:
                lib_path = save_to_library(output_path, slide_type, verse_data)
                if lib_path:
                    rel_path = lib_path.relative_to(PROJECT_ROOT)
                    print(f"      Saved to library: {rel_path}")

            return "clean"

        # --- Watermark detected — try removal twice before regenerating ---
        print(f"      Watermark detected — trying removal (2 passes)...")

        for removal_pass in range(1, 3):
            print(f"      Removal pass {removal_pass}/2...")
            removed = try_remove_watermark(output_path)
            if removed:
                still_watermarked = check_watermark(output_path)
                if not still_watermarked:
                    print(f"      Pass {removal_pass} successful — image is clean")
                    _index_record(output_path.parent, prompt_text, output_path.name)

                    if not skip_library:
                        lib_path = save_to_library(output_path, slide_type, verse_data)
                        if lib_path:
                            rel_path = lib_path.relative_to(PROJECT_ROOT)
                            print(f"      Saved to library: {rel_path}")
                    return "clean"
                else:
                    print(f"      Still watermarked after pass {removal_pass}")
            else:
                print(f"      Removal pass {removal_pass} failed — engine couldn't detect watermark")
                break  # No point retrying if the engine can't detect it
        else:
            # removal loop completed without break (all passes failed)
            print(f"      Removal exhausted — will regenerate with new prompt")
            time.sleep(DELAY_BETWEEN_IMAGES)
            continue

        # Broke out of removal loop (engine can't detect watermark), try regenerating
        time.sleep(DELAY_BETWEEN_IMAGES)

    # --- All attempts exhausted — fall back to library ---
    print(f"    [FALLBACK] {MAX_WATERMARK_ATTEMPTS} attempts failed — searching library...")
    fallback = find_library_fallback(slide_type, verse_data)

    if fallback:
        shutil.copy2(fallback, output_path)
        rel = fallback.relative_to(PROJECT_ROOT) if str(fallback).startswith(str(PROJECT_ROOT)) else fallback
        print(f"    [LIBRARY] Using existing: {rel}")
        return "library_fallback"

    print(f"    [FAILED] No clean image and no library fallback found")
    return "failed"


def generate_images_worker(worker_id: int, page, tasks: list, verse_data: dict,
                          skip_library: bool, use_reference: bool) -> tuple:
    """
    Worker function for parallel image generation.

    Args:
        worker_id: Worker identification number (for logging)
        page: Playwright page object (dedicated tab for this worker)
        tasks: List of (prompt_dict, output_path) tuples to process
        verse_data: Verse JSON data
        skip_library: If True, don't save to library
        use_reference: If True, find and upload reference images

    Returns:
        (clean_count, fallback_count, failed_count)
    """
    clean_count = 0
    fallback_count = 0
    failed_count = 0

    print(f"\n[Worker {worker_id}] Starting with {len(tasks)} images")

    for i, (p, output_path) in enumerate(tasks):
        print(f"\n[Worker {worker_id}] [{i+1}/{len(tasks)}] {p['role']}")
        print(f"    -> {p['filename']}")

        result = generate_clean_image(
            page, p, output_path, verse_data, skip_library,
            use_reference=use_reference
        )

        if result == "clean":
            clean_count += 1
        elif result in ("library_fallback", "library_first"):
            fallback_count += 1
        else:
            failed_count += 1

        # Rate limit delay between images (within this worker's queue)
        if i < len(tasks) - 1 and result == "clean":
            time.sleep(DELAY_BETWEEN_IMAGES)

    print(f"\n[Worker {worker_id}] Complete: {clean_count} clean, {fallback_count} fallback, {failed_count} failed")
    return clean_count, fallback_count, failed_count


def main():
    parser = argparse.ArgumentParser(description="Generate daily verse images via Gemini web chat")
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    parser.add_argument("--date", help="Date folder to use (YYYY-MM-DD), default: today")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be generated")
    parser.add_argument("--force", action="store_true", help="Regenerate even if file exists")
    parser.add_argument("--skip-library", action="store_true", help="Don't save to library folders")
    parser.add_argument("--use-reference", action="store_true", default=True,
                        help="Upload reference images from library to guide generation (default: True)")
    parser.add_argument("--no-reference", dest="use_reference", action="store_false",
                        help="Don't use reference images")
    parser.add_argument("--versions", type=str,
                        help="Comma-separated version IDs to generate (e.g., v1,v5,v9)")
    parser.add_argument("--max-retries", type=int, default=None,
                        help="Override MAX_WATERMARK_ATTEMPTS (default: 2, full-quality: 4)")
    parser.add_argument("--full-quality", action="store_true",
                        help="Set MAX_WATERMARK_ATTEMPTS to 4 (old behavior, slower but higher quality)")
    parser.add_argument("--workers", type=int, default=DEFAULT_PARALLEL_WORKERS,
                        help=f"Number of parallel browser tabs for generation (default: {DEFAULT_PARALLEL_WORKERS})")
    parser.add_argument("--sequential", action="store_true",
                        help="Use sequential generation (single tab, slower but safer for rate limits)")
    parser.add_argument("--only", type=str, default=None,
                        help="Comma-separated filenames to (re)generate (used by the image QA repair); implies --force for them")
    args = parser.parse_args()
    only_files = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
    if os.environ.get("GITA_SKIP_LIBRARY") == "1":
        args.skip_library = True

    # Update MAX_WATERMARK_ATTEMPTS based on flags
    global MAX_WATERMARK_ATTEMPTS
    if args.max_retries is not None:
        MAX_WATERMARK_ATTEMPTS = args.max_retries
        print(f"[RETRY MODE] MAX_WATERMARK_ATTEMPTS set to {MAX_WATERMARK_ATTEMPTS} (custom)")
    elif args.full_quality:
        MAX_WATERMARK_ATTEMPTS = 4
        print("[FULL QUALITY MODE] MAX_WATERMARK_ATTEMPTS set to 4 (slower but higher quality)")
    else:
        print(f"[OPTIMIZED MODE] MAX_WATERMARK_ATTEMPTS = {MAX_WATERMARK_ATTEMPTS} (use --full-quality for 4 attempts)")

    from output_paths import (
        verse_dir as _verse_dir, list_angles as _list_angles,
        current_verse as _current_verse, legacy_date_dir,
    )

    # Resolve chapter/verse and output dir
    ch, vs = getattr(args, 'chapter', None), getattr(args, 'verse', None)
    if ch is None or vs is None:
        cv = _current_verse()
        if cv:
            ch, vs = cv

    date_str = args.date or date.today().strftime("%Y-%m-%d")
    if ch is not None and vs is not None:
        today_dir = _verse_dir(ch, vs)
    else:
        today_dir = legacy_date_dir(date_str)

    images_dir = today_dir / "images"  # shared images dir (legacy compat)

    # Determine which angles/versions to process
    if args.versions:
        version_ids = [v.strip() for v in args.versions.split(",")]
        print(f"[IMAGES] Generating for selected versions: {', '.join(version_ids)}\n")
    elif ch is not None and vs is not None:
        # New layout: auto-detect angle subdirs
        angles = _list_angles(ch, vs)
        if angles:
            version_ids = angles
            print(f"[IMAGES] Auto-detected angles: {', '.join(angles)}\n")
        else:
            # Check text-variants.json
            tv_path = today_dir / "text-variants.json"
            if tv_path.exists():
                with open(tv_path) as f:
                    variants_data = json.load(f)
                version_ids = [v["id"] for v in variants_data["variants"]]
                print(f"[IMAGES] Found {len(version_ids)} variants\n")
            else:
                version_ids = [None]
                print(f"[IMAGES] No angles found, single version mode\n")
    else:
        # Legacy: check text-variants.json
        text_variants_path = today_dir / "text-variants.json"
        if text_variants_path.exists():
            with open(text_variants_path) as f:
                variants_data = json.load(f)
            version_ids = [v["id"] for v in variants_data["variants"]]
            print(f"[IMAGES] Found {len(version_ids)} variants\n")
        else:
            version_ids = [None]
            print(f"[IMAGES] Generating for single version (legacy mode)\n")

    # Load verse data for library categorization
    verse_data = {}
    if LATEST_JSON.exists():
        with open(LATEST_JSON) as f:
            verse_data = json.load(f)

    print(f"[IMAGES] Output: {today_dir}")
    print(f"  Verse: {verse_data.get('_id', 'unknown')}")

    images_dir.mkdir(parents=True, exist_ok=True)

    total_clean = 0
    total_fallback = 0
    total_failed = 0

    # --- Dry-run: scan prompts files without launching a browser ---
    if args.dry_run:
        for version_id in version_ids:
            if version_id is None:
                prompts_path = today_dir / "image-prompts.json"
                print(f"\n{'='*60}\nPROCESSING SINGLE VERSION\n{'='*60}")
            else:
                prompts_path = today_dir / f"image-prompts-{version_id}.json"
                print(f"\n{'='*60}\nPROCESSING {version_id}\n{'='*60}")

            if not prompts_path.exists():
                print(f"[ERROR] {prompts_path} not found.")
                print(f"  Run: python3 scripts/generate_image_prompts.py --versions {version_id or ''}")
                continue

            with open(prompts_path) as f:
                prompts = json.load(f)

            pending = []
            skipped = 0
            for p in prompts:
                output_path = images_dir / p["filename"]
                if output_path.exists() and not args.force:
                    skipped += 1
                    print(f"  [SKIP] {p['filename']} (exists)")
                else:
                    pending.append((p, output_path))

            print(f"  Prompts: {len(prompts)}  |  To generate: {len(pending)}  |  Skipped: {skipped}")
            if pending:
                print("\n  [DRY RUN] Would generate:")
                for p, path in pending:
                    folder = determine_library_folder(p["slide"], verse_data)
                    print(f"    {p['position']}. {p['role']:40s} -> {p['filename']}  (library: {folder}/)")
        return

    # --- Real run. The browser is launched lazily: if direct providers (image_providers.py) or the library
    #     cover every image, Playwright is never started. ---
    try:
        from image_providers import status_line
        print(f"\n[PROVIDERS] {status_line()}")
    except Exception:  # noqa: BLE001
        pass

    _session = {"pw": None, "browser": None, "page": None, "failed": False}

    def get_page():
        if _session["page"] is not None or _session["failed"]:
            return _session["page"]
        try:
            from playwright.sync_api import sync_playwright
            from generate_images_gemini_web import create_gemini_session
            print("\n[BROWSER] Launching Gemini web session...")
            _session["pw"] = sync_playwright().start()
            _session["browser"], _session["page"] = create_gemini_session(_session["pw"])
        except Exception as e:  # noqa: BLE001
            print(f"[BROWSER] Could not start Gemini web session: {e}")
            _session["failed"] = True
        return _session["page"]

    global _browser_session
    _browser_session = _session

    if True:
        page = get_page            # callable; generate_clean_image resolves it on first need
        browser = None

        try:
            # Process each version/angle
            for version_id in version_ids:
                if version_id is None:
                    # Legacy single-version mode
                    prompts_path = today_dir / "image-prompts.json"
                    suffix = ""
                    print(f"\n{'='*60}")
                    print(f"PROCESSING SINGLE VERSION")
                    print(f"{'='*60}")
                elif (today_dir / f"image-prompts-{version_id}.json").exists():
                    # Prompts file exists at verse level (legacy or shared)
                    prompts_path = today_dir / f"image-prompts-{version_id}.json"
                    suffix = f"-{version_id}"
                    print(f"\n{'='*60}")
                    print(f"PROCESSING {version_id}")
                    print(f"{'='*60}")
                else:
                    # Try angle-level prompts, fall back to shared
                    prompts_path = today_dir / f"image-prompts-{version_id}.json"
                    suffix = f"-{version_id}"
                    print(f"\n{'='*60}")
                    print(f"PROCESSING {version_id}")
                    print(f"{'='*60}")

                if not prompts_path.exists():
                    print(f"[ERROR] {prompts_path} not found.")
                    print(f"  Run: python3 scripts/generate_image_prompts.py --versions {version_id or ''}")
                    continue

                with open(prompts_path) as f:
                    prompts = json.load(f)
                qa_feedback = {}
                if only_files is not None and version_id:
                    qa_path = today_dir / version_id / "image-qa.json"
                    if qa_path.exists():
                        try:
                            qa_feedback = json.loads(qa_path.read_text()).get("feedback", {})
                        except (OSError, json.JSONDecodeError):
                            qa_feedback = {}

                print(f"  Prompts file: {prompts_path}")
                print(f"  Slide count: {len(prompts)}")

                # Determine what needs generation
                pending = []
                skipped = 0
                for p in prompts:
                    output_path = images_dir / p["filename"]
                    if only_files is not None:
                        if p["filename"] in only_files:
                            # forced regeneration of a QA-failed image, with the reviewer's note in the prompt
                            p = dict(p)
                            note = qa_feedback.get(p["filename"])
                            if note:
                                p["prompt"] = p["prompt"] + f"\n\nAVOID (previous attempt was rejected): {note}"
                            pending.append((p, output_path))
                        else:
                            skipped += 1
                        continue
                    if output_path.exists() and not args.force:
                        skipped += 1
                        print(f"  [SKIP] {p['filename']} (exists)")
                    elif not args.force and reuse_from_index(images_dir, p, output_path):
                        skipped += 1
                        print(f"  [REUSE] {p['filename']} (identical prompt already generated)")
                    else:
                        pending.append((p, output_path))

                print(f"  To generate: {len(pending)}")
                print(f"  Skipped:     {skipped}")

                if not pending:
                    print(f"  All images for {version_id or 'single version'} already exist.")
                    continue

                # Generate images for this version
                clean_count = 0
                fallback_count = 0
                failed_count = 0

                # Determine whether to use parallel or sequential generation
                num_workers = 1 if args.sequential else min(args.workers, len(pending))

                if num_workers == 1:
                    # Sequential generation (single tab)
                    print(f"\n[SEQUENTIAL MODE] Generating {len(pending)} images with single tab...")
                    for i, (p, output_path) in enumerate(pending):
                        print(f"\n[{i+1}/{len(pending)}] {p['role']}")
                        print(f"    -> {p['filename']}")

                        result = generate_clean_image(
                            page, p, output_path, verse_data, args.skip_library,
                            use_reference=args.use_reference
                        )

                        if result == "clean":
                            clean_count += 1
                        elif result in ("library_fallback", "library_first"):
                            fallback_count += 1
                        else:
                            failed_count += 1

                        # Rate limit delay between browser generations only
                        if i < len(pending) - 1 and result == "clean" and _browser_used():
                            time.sleep(DELAY_BETWEEN_IMAGES)

                else:
                    # Parallel generation (multiple tabs)
                    print(f"\n[PARALLEL MODE] Generating {len(pending)} images with {num_workers} tabs...")
                    print(f"  Expected speedup: ~{num_workers}x (rate limits permitting)")

                    # Create additional pages (tabs) from the browser context (unsupported mode, kept as is)
                    page = get_page()
                    browser = _session["browser"]
                    worker_pages = [page]  # Reuse the main page as worker 0
                    for i in range(1, num_workers):
                        new_page = browser.new_page()
                        new_page.goto(page.url, wait_until="domcontentloaded", timeout=60000)
                        worker_pages.append(new_page)
                        print(f"  Created tab {i+1}/{num_workers}")

                    # Distribute pending images across workers (round-robin)
                    worker_tasks = [[] for _ in range(num_workers)]
                    for idx, task in enumerate(pending):
                        worker_id = idx % num_workers
                        worker_tasks[worker_id].append(task)

                    print(f"\n  Distribution:")
                    for i, tasks in enumerate(worker_tasks):
                        print(f"    Worker {i}: {len(tasks)} images")

                    # Launch parallel workers
                    try:
                        with ThreadPoolExecutor(max_workers=num_workers) as executor:
                            futures = []
                            for worker_id, tasks in enumerate(worker_tasks):
                                if tasks:  # Only submit if worker has tasks
                                    future = executor.submit(
                                        generate_images_worker,
                                        worker_id,
                                        worker_pages[worker_id],
                                        tasks,
                                        verse_data,
                                        args.skip_library,
                                        args.use_reference
                                    )
                                    futures.append(future)

                            # Collect results as workers complete
                            for future in as_completed(futures):
                                try:
                                    worker_clean, worker_fallback, worker_failed = future.result()
                                    clean_count += worker_clean
                                    fallback_count += worker_fallback
                                    failed_count += worker_failed
                                except Exception as e:
                                    print(f"\n[ERROR] Worker failed: {e}")
                                    failed_count += 1

                    finally:
                        # Close additional pages (keep the main page open)
                        for i in range(1, len(worker_pages)):
                            try:
                                worker_pages[i].close()
                            except Exception:
                                pass

                # Version summary
                print(f"\n  {version_id or 'Single version'} summary:")
                print(f"    Clean generated:  {clean_count}")
                print(f"    Library fallback: {fallback_count}")
                print(f"    Failed:           {failed_count}")

                total_clean += clean_count
                total_fallback += fallback_count
                total_failed += failed_count

        finally:
            if _session["browser"] is not None:
                try:
                    _session["browser"].close()
                except Exception:  # noqa: BLE001
                    pass
            if _session["pw"] is not None:
                try:
                    _session["pw"].stop()
                except Exception:  # noqa: BLE001
                    pass

    # Copy all generated images to Remotion public dir for rendering
    remotion_gen = PROJECT_ROOT / "remotion-template" / "public" / "library" / "generated"
    remotion_gen.mkdir(parents=True, exist_ok=True)

    for img in images_dir.glob("*.png"):
        shutil.copy2(img, remotion_gen / img.name)
    for img in images_dir.glob("*.jpg"):
        shutil.copy2(img, remotion_gen / img.name)
    for img in images_dir.glob("*.jpeg"):
        shutil.copy2(img, remotion_gen / img.name)

    # Update imageSet in each version/angle JSON so Remotion can find images via staticFile()
    for version_id in version_ids:
        if version_id is None:
            prompts_path = today_dir / "image-prompts.json"
            version_json_path = today_dir / "gita_verse.json"
        else:
            prompts_path = today_dir / f"image-prompts-{version_id}.json"
            # New layout: angle subdir
            angle_json_path = today_dir / version_id / "gita_verse.json"
            # Legacy: version-numbered file
            num = version_id.lstrip("v")
            legacy_json_path = today_dir / f"gita_verse_v{num}.json"
            version_json_path = angle_json_path if angle_json_path.exists() else legacy_json_path

        if not prompts_path.exists() or not version_json_path.exists():
            continue

        with open(prompts_path) as f:
            prompts = json.load(f)

        # Separate english-slide images from the main imageSet.
        # English slide images go into englishImages (used by CyclingKenBurnsBackground)
        # and are kept OUT of imageSet to preserve the sequential slide-to-image mapping.
        main_image_set = []
        english_image_paths = []
        for p in prompts:
            path = f"library/generated/{p['filename']}"
            if p.get("slide", "").startswith("english_"):
                english_image_paths.append(path)
            else:
                main_image_set.append(path)

        with open(version_json_path) as f:
            version_data = json.load(f)

        version_data["imageSet"] = main_image_set

        if len(english_image_paths) > 1:
            version_data["englishImages"] = english_image_paths
        else:
            version_data.pop("englishImages", None)

        with open(version_json_path, "w") as f:
            json.dump(version_data, f, ensure_ascii=False, indent=2)
            f.write("\n")

        eng_msg = f" + {len(english_image_paths)} englishImages" if len(english_image_paths) > 1 else ""
        print(f"  Updated imageSet in {version_json_path}: {len(main_image_set)} images{eng_msg}")

    # --- Overall Summary ---
    print(f"\n{'='*60}")
    print(f"TOTAL ACROSS ALL VERSIONS")
    print(f"{'='*60}")
    print(f"  Clean generated:  {total_clean}")
    print(f"  Library fallback: {total_fallback}")
    print(f"  Failed:           {total_failed}")
    print(f"  Copied to Remotion: {remotion_gen}")
    print(f"{'='*60}")

    if total_fallback > 0:
        print(f"\n  [INFO] {total_fallback} images used library fallbacks (watermark couldn't be cleared).")

    if total_failed > 0:
        print(f"\n  [WARN] {total_failed} images failed entirely. Generate manually.")


if __name__ == "__main__":
    main()
