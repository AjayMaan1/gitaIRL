#!/usr/bin/env python3
"""
Generate Instagram profile picture options for @GitaIRL via Gemini web chat.

Reuses browser automation from generate_images_gemini_web.py.

Usage:
    python scripts/generate_profile_pics.py              # generate all options
    python scripts/generate_profile_pics.py --dry-run    # show prompts only
"""

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

# Add scripts dir to path so we can import helpers
sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_images_gemini_web import (
    find_chrome_profile,
    wait_for_chat_input,
    inject_prompt,
    click_send,
    is_response_streaming,
    response_was_stopped,
    find_generated_image,
    download_generated_image,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output" / "profile-pics"
GEMINI_URL = "https://gemini.google.com/app"
IMAGE_WAIT_TIMEOUT = 180
MAX_RETRIES = 3

sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None

PROMPTS = [
    # --- Refined Option 7: Book + feather + flute, higher contrast for avatar ---
    {
        "name": "final_F_book_feather_bold",
        "prompt": (
            "Generate a high quality square 1:1 image for an Instagram profile picture. "
            "Oil painting style with rich visible brush strokes. "
            "An open ancient Bhagavad Gita book at the center with golden Sanskrit text on yellowed pages. "
            "A bamboo flute and a single vivid peacock feather resting across the open pages. "
            "Strong golden divine light beam from above illuminating the book. "
            "Very dark moody background in deep midnight blue and black. "
            "High contrast between the brightly lit book and the dark surroundings. "
            "The light creates a natural circular spotlight on the subjects. "
            "Warm, sacred, atmospheric, intimate. Tight centered composition. "
            "No text overlays, no people, no watermarks."
        ),
    },
    {
        "name": "final_G_book_feather_closeup",
        "prompt": (
            "Generate a high quality square 1:1 image for an Instagram profile picture. "
            "Rich oil painting style. Extreme close up, tightly framed view of an open ancient book "
            "with golden glowing Sanskrit verses on its pages. "
            "A single peacock feather with vivid iridescent eye pattern lays across the right page. "
            "A wooden bamboo flute lays diagonally across the left page. "
            "Warm golden candlelight glow illuminating the scene. "
            "Background is pure darkness, creating strong contrast. "
            "The book, feather, and flute fill almost the entire square frame. "
            "Painterly, warm, sacred. No text, no people, no watermarks."
        ),
    },
    {
        "name": "final_H_book_feather_topdown",
        "prompt": (
            "Generate a high quality square 1:1 image for an Instagram profile picture. "
            "Top down birds eye view, oil painting style. "
            "Looking straight down at an open ancient Bhagavad Gita book on a dark surface. "
            "Golden Sanskrit text glows softly on the aged pages. "
            "A bamboo flute and one peacock feather arranged in a V shape across the open pages. "
            "Warm golden light illuminates the book from above. "
            "The dark surrounding area frames the book like a natural vignette. "
            "Rich warm color palette: gold, amber, deep brown, dark blue black. "
            "Simple, bold, reads well at small sizes. "
            "No text overlays, no people, no watermarks."
        ),
    },
    {
        "name": "final_A_silhouette_golden_halo",
        "prompt": (
            "Generate a high quality square 1:1 image, Instagram profile picture. "
            "Bold black silhouette of Lord Krishna playing the flute, perfectly centered. "
            "Peacock feather clearly visible in the crown of the silhouette. "
            "Behind Krishna, a large perfectly round golden sun creating a radiant warm halo. "
            "The golden light radiates outward with soft rays. "
            "Background fades from deep saffron gold at center to rich black at the edges. "
            "Subtle golden light particles floating around the silhouette. "
            "Sacred, iconic, warm. The composition must work when cropped into a small circle. "
            "High contrast between the dark silhouette and the golden glow. "
            "No text, no border, no watermarks. Ultra detailed, best quality."
        ),
    },
    {
        "name": "final_B_silhouette_painterly_glow",
        "prompt": (
            "Generate a high quality square 1:1 image, Instagram profile picture. "
            "Semi realistic oil painting style with visible brush texture. "
            "Bold dark silhouette of Lord Krishna standing and playing the flute, centered. "
            "Peacock feather in crown. Behind him, a massive warm golden sun or divine light disc. "
            "Rich painterly background blending deep indigo, dark teal, and midnight blue around the edges, "
            "transitioning to warm amber and saffron gold near the central halo. "
            "Ethereal golden dust particles and soft bokeh in the air. "
            "Feels like a sacred painting from a temple wall but with modern artistic polish. "
            "Must be visually striking even at tiny avatar size. "
            "No text, no watermarks."
        ),
    },
    {
        "name": "final_C_feather_eye_macro_glow",
        "prompt": (
            "Generate a high quality square 1:1 image, Instagram profile picture. "
            "Extreme close up macro view of the eye of a single peacock feather, "
            "filling most of the frame. Hyper detailed iridescent colors: deep blue, vivid green, "
            "turquoise, bronze, and gold in the feather barbs and eye pattern. "
            "The eye of the feather glows with a soft warm golden divine light from within, "
            "as if it contains sacred energy. "
            "Dark rich background, slightly out of focus. "
            "Photorealistic but with a magical, ethereal quality. "
            "Simple, bold, instantly recognizable even at very small sizes. "
            "No text, no watermarks, no other elements. Just the glowing feather eye."
        ),
    },
    # --- Fusion: Book + feather + divine light (what user loved in refs) but tighter ---
    {
        "name": "final_D_book_feather_tight",
        "prompt": (
            "Generate a square 1:1 image. Oil painting of an open old book with Sanskrit text, "
            "a bamboo flute and peacock feather laying across its pages. "
            "Golden spotlight from above. Very dark background. "
            "Centered, warm golden tones, painterly brush strokes. No people, no text overlay."
        ),
    },
    {
        "name": "final_E_feather_into_krishna",
        "prompt": (
            "Generate a square 1:1 image. Digital fantasy art. "
            "A tall peacock feather in the center, vibrant green and blue. "
            "The top of the feather merges into a small glowing golden figure playing a flute. "
            "Dark teal background with golden particles. Mystical, elegant. No text."
        ),
    },
]


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Generate profile pics via Gemini web")
    parser.add_argument("--dry-run", action="store_true", help="Show prompts only")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Filter out already generated
    pending = []
    for p in PROMPTS:
        out = OUTPUT_DIR / f"{p['name']}.png"
        if out.exists():
            print(f"  [SKIP] {p['name']} — already exists")
        else:
            pending.append(p)

    print(f"\n{'='*60}")
    print(f"  Total options:  {len(PROMPTS)}")
    print(f"  Already done:   {len(PROMPTS) - len(pending)}")
    print(f"  Pending:        {len(pending)}")
    print(f"{'='*60}\n")

    if not pending:
        print("All profile pictures already generated!")
        return

    if args.dry_run:
        for p in pending:
            print(f"  {p['name']}:")
            print(f"    {p['prompt'][:120]}...\n")
        return

    chrome_profile = find_chrome_profile()

    with sync_playwright() as pw:
        print("[BROWSER] Launching Chrome...")
        print("  If prompted, sign into Google in the browser window.\n")

        profile_dir = PROJECT_ROOT / ".chrome-automation-profile"
        browser = pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            channel="chrome",
            args=["--disable-blink-features=AutomationControlled"],
            viewport={"width": 1920, "height": 1080},
            accept_downloads=True,
        )
        page = browser.pages[0] if browser.pages else browser.new_page()

        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)

        print("[AUTH] Waiting for Gemini chat to load...")
        input_el = wait_for_chat_input(page, timeout_s=120)
        if not input_el:
            print("[ERROR] Could not find Gemini chat input. Exiting.")
            browser.close()
            return

        print("[READY] Starting profile picture generation...\n")

        success = 0
        failed = 0

        for i, p_data in enumerate(pending):
            output_path = OUTPUT_DIR / f"{p_data['name']}.png"
            print(f"\n[{i+1}/{len(pending)}] {p_data['name']}")

            img_saved = False

            for attempt in range(1, MAX_RETRIES + 1):
                if attempt > 1:
                    print(f"    [RETRY {attempt}/{MAX_RETRIES}]")
                    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                    time.sleep(3)

                try:
                    input_el = wait_for_chat_input(page, timeout_s=20)
                    if not input_el:
                        print("    [ERROR] No chat input found")
                        continue

                    if not inject_prompt(page, input_el, p_data["prompt"]):
                        print("    [ERROR] Could not inject prompt")
                        continue

                    time.sleep(0.5)

                    if not click_send(page):
                        print("    [ERROR] Could not send")
                        continue

                    print(f"    [SENT] Waiting for image...")

                    poll_start = time.time()
                    img_el = None
                    img_src = None

                    while time.time() - poll_start < IMAGE_WAIT_TIMEOUT:
                        time.sleep(5)
                        elapsed = int(time.time() - poll_start)

                        img_el, img_src = find_generated_image(page)
                        if img_el and img_src:
                            print(f"    [IMG] Found image ({elapsed}s)")
                            break

                        if response_was_stopped(page):
                            print(f"    [WARN] Response stopped ({elapsed}s)")
                            break

                        streaming = is_response_streaming(page)
                        if streaming:
                            if elapsed % 15 == 0:
                                print(f"    [WAIT] Generating... ({elapsed}s)")
                        elif elapsed > 30:
                            time.sleep(3)
                            img_el, img_src = find_generated_image(page)
                            if img_el and img_src:
                                print(f"    [IMG] Found image ({elapsed}s)")
                            break

                    if img_el and img_src:
                        if download_generated_image(page, img_el, img_src, output_path):
                            img_saved = True
                            break
                        else:
                            print("    [WARN] Download failed")
                    else:
                        print(f"    [WARN] No image after {IMAGE_WAIT_TIMEOUT}s")

                except Exception as e:
                    print(f"    [ERROR] {e}")
                    try:
                        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                    except Exception:
                        pass
                    time.sleep(3)

            if img_saved:
                success += 1
                fsize = output_path.stat().st_size
                print(f"    [DONE] {p_data['name']}.png ({fsize:,} bytes)")
            else:
                failed += 1
                print(f"    [FAIL] Could not generate after {MAX_RETRIES} attempts")

            # Fresh chat for next prompt
            if i < len(pending) - 1:
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                time.sleep(3)

        print(f"\n{'='*60}")
        print(f"  Generated: {success}/{len(pending)}")
        print(f"  Failed:    {failed}")
        print(f"  Output:    {OUTPUT_DIR}")
        print(f"{'='*60}")

        try:
            if sys.stdin.isatty():
                input("\nPress Enter to close browser...")
        except (EOFError, OSError):
            pass
        browser.close()


if __name__ == "__main__":
    main()
