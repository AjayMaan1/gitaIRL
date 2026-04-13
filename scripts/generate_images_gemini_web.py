#!/usr/bin/env python3
"""
Automate image generation via Gemini web chat (gemini.google.com).

Launches a real Chrome browser with your Google login, pastes each prompt
into the Gemini chat, waits for the image to generate, and downloads it.

Usage:
    python scripts/generate_images_gemini_web.py                # generate all pending (reverse)
    python scripts/generate_images_gemini_web.py --start 120    # start from prompt #120
    python scripts/generate_images_gemini_web.py --batch 01     # only batch-01
    python scripts/generate_images_gemini_web.py --dry-run      # show what would be generated
"""

import argparse
import json
import os
import re
import sys
import time
import base64
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# --- Config ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = PROJECT_ROOT / "output" / "image-prompts"
LIBRARY_DIR = PROJECT_ROOT / "library"
PROGRESS_FILE = PROMPTS_DIR / ".progress.json"
GEMINI_URL = "https://gemini.google.com/app"
IMAGE_WAIT_TIMEOUT = 180  # seconds — max wait for image generation
DELAY_BETWEEN_PROMPTS = 5  # seconds between prompts
MAX_RETRIES = 3  # retry a prompt this many times on failure

# Instagram Reels / Stories optimal resolution
TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920

# Flush prints immediately so background runs show output
sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None


def parse_batch_file(filepath: Path) -> list[dict]:
    """Parse a batch .md file into a list of prompt dicts."""
    content = filepath.read_text()
    prompts = []
    blocks = re.split(r"\n---\n", content)

    for block in blocks:
        match = re.search(
            r"\*\*(\d+)\s*·\s*(.+?)\*\*\s*→\s*`(library/.+?)/`",
            block,
        )
        if not match:
            continue

        num = int(match.group(1))
        filename = match.group(2).strip()
        folder = match.group(3).strip()

        lines = block.split("\n")
        prompt_lines = []
        started = False
        for line in lines:
            if line.startswith("**") or line.startswith("===") or not line.strip():
                if started:
                    prompt_lines.append(line)
                continue
            if line.startswith("Ch ") or line.startswith("Hook ") or line.startswith("General ") or line.startswith("For Stories"):
                started = True
                continue
            if started or (not line.startswith("**") and not line.startswith("===")):
                started = True
                prompt_lines.append(line)

        prompt_text = "\n".join(prompt_lines).strip()
        prompts.append({
            "num": num,
            "filename": filename,
            "folder": folder,
            "prompt": prompt_text,
            "source": filepath.name,
        })

    return prompts


def load_all_prompts(batch_filter=None) -> list[dict]:
    all_prompts = []
    for bf in sorted(PROMPTS_DIR.glob("batch-*.md")):
        if batch_filter and batch_filter not in bf.name:
            continue
        all_prompts.extend(parse_batch_file(bf))
    all_prompts.sort(key=lambda p: p["num"])
    return all_prompts


def load_progress() -> set:
    if PROGRESS_FILE.exists():
        return set(json.loads(PROGRESS_FILE.read_text()).get("completed", []))
    return set()


def save_progress(completed: set):
    PROGRESS_FILE.write_text(json.dumps({"completed": sorted(completed)}, indent=2) + "\n")


def find_chrome_profile():
    """Find the default Chrome user data directory on macOS."""
    candidates = [
        Path.home() / "Library" / "Application Support" / "Google" / "Chrome",
        Path.home() / "Library" / "Application Support" / "Chromium",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def upscale_to_instagram(path: Path):
    """
    Upscale an image to Instagram Reels optimal (1080x1920) using high-quality
    LANCZOS resampling.  Preserves the 9:16 aspect ratio; if the source is
    already ≥ 1080 wide it is left untouched.
    """
    try:
        with Image.open(path) as img:
            w, h = img.size
            if w >= TARGET_WIDTH and h >= TARGET_HEIGHT:
                return  # already large enough

            # Scale to fill TARGET dimensions while keeping aspect ratio
            scale = max(TARGET_WIDTH / w, TARGET_HEIGHT / h)
            new_w = int(w * scale)
            new_h = int(h * scale)
            img = img.resize((new_w, new_h), Image.LANCZOS)

            # Centre-crop to exact target if overshot on one axis
            left = (new_w - TARGET_WIDTH) // 2
            top = (new_h - TARGET_HEIGHT) // 2
            img = img.crop((left, top, left + TARGET_WIDTH, top + TARGET_HEIGHT))

            img.save(path, format="PNG", optimize=True)
            print(f"    [UPSCALE] {w}x{h} → {TARGET_WIDTH}x{TARGET_HEIGHT}")
    except Exception as e:
        print(f"    [WARN] Upscale failed: {e}")


# ---------------------------------------------------------------------------
# Browser helpers
# ---------------------------------------------------------------------------

def wait_for_chat_input(page, timeout_s=120):
    """Wait until the Gemini chat input is ready. Returns the element or None."""
    # Gemini's input area is a contenteditable div inside various wrappers.
    # We try multiple selectors from most specific to least.
    selectors = [
        'div.ql-editor[contenteditable="true"]',
        'rich-textarea .ql-editor',
        'div[aria-label*="prompt" i][contenteditable]',
        '.input-area [contenteditable="true"]',
        '[contenteditable="true"]',
    ]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            for sel in selectors:
                el = page.query_selector(sel)
                if el:
                    return el
        except Exception:
            pass  # page might be navigating
        time.sleep(2)
        elapsed = int(timeout_s - (deadline - time.time()))
        if elapsed % 20 == 0 and elapsed > 0:
            print(f"  Still waiting for chat input... ({elapsed}s)")
    return None


def inject_prompt(page, input_el, text):
    """
    Paste text into the Gemini chat input using clipboard.
    Much faster and more reliable than keyboard.type() for long prompts.
    Falls back to execCommand and then keyboard.type().
    """
    # Method 1: Focus, select-all, then use execCommand('insertText')
    # This bypasses Trusted Types CSP and works with contenteditable divs.
    try:
        input_el.click()
        time.sleep(0.2)
        page.keyboard.press("Meta+a")
        page.keyboard.press("Backspace")
        time.sleep(0.2)
        # execCommand insertText mimics a real paste and is trusted by the framework
        page.evaluate("""(text) => {
            document.execCommand('insertText', false, text);
        }""", text)
        time.sleep(0.3)
        # Verify text was inserted
        content = input_el.text_content() or ""
        if len(content.strip()) > 20:
            return True
        print("    [WARN] execCommand insertText produced no content, trying fallback")
    except Exception as e:
        print(f"    [WARN] execCommand method failed: {e}")

    # Method 2: Use textContent (Trusted Types safe) + dispatch events
    try:
        success = page.evaluate("""(args) => {
            const [selector, text] = args;
            const el = document.querySelector(selector) ||
                       document.querySelector('[contenteditable="true"]');
            if (!el) return false;
            el.focus();
            // Use textContent (not innerHTML) to avoid Trusted Types
            el.textContent = text;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
        }""", ['div.ql-editor[contenteditable="true"], rich-textarea .ql-editor, [contenteditable="true"]', text])
        if success:
            time.sleep(0.3)
            return True
    except Exception as e:
        print(f"    [WARN] textContent method failed: {e}")

    # Method 3: Last resort — slow keyboard typing
    try:
        input_el.click()
        time.sleep(0.2)
        page.keyboard.press("Meta+a")
        page.keyboard.press("Backspace")
        time.sleep(0.2)
        page.keyboard.type(text, delay=5)
        time.sleep(0.3)
        return True
    except Exception as e:
        print(f"    [WARN] All text input methods failed: {e}")
        return False


def click_send(page):
    """Click the send button. Returns True if a button was found and clicked."""
    # Try several selectors for the send button
    send_selectors = [
        'button[aria-label*="Send" i]',
        'button[aria-label*="submit" i]',
        'button[data-mat-icon-name="send"]',
        '.send-button',
        'button.send-button',
        # Gemini often uses a mat-icon-button with a send icon
        'button mat-icon[data-mat-icon-name="send"]',
    ]
    for sel in send_selectors:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                btn.click()
                return True
            # For nested selectors like 'button mat-icon[...]', click the parent button
            if btn:
                parent = btn.evaluate_handle("el => el.closest('button')")
                if parent:
                    parent.as_element().click()
                    return True
        except Exception:
            continue

    # Fallback: press Enter (works if the input is focused)
    try:
        page.keyboard.press("Enter")
        return True
    except Exception:
        return False


def is_response_streaming(page):
    """Check whether Gemini is still generating a response."""
    # Modern Gemini uses various indicators. We check multiple signals.
    checks = [
        # Streaming/loading indicators
        '.loading-indicator',
        '.thinking-indicator',
        '[aria-label*="loading" i]',
        '.response-streaming',
        # The "stop" button appears while generating
        'button[aria-label*="Stop" i]',
        'button[aria-label*="stop" i]',
        # mat-progress-spinner or similar
        'mat-progress-spinner',
        '.progress-spinner',
        # Gemini's thinking animation
        '.thinking-animation',
        '.model-thinking',
    ]
    try:
        for sel in checks:
            el = page.query_selector(sel)
            if el and el.is_visible():
                return True
    except Exception:
        pass
    return False


def response_was_stopped(page):
    """Check if Gemini shows 'You stopped this response'."""
    try:
        text = page.evaluate("""() => {
            const body = document.body.innerText || '';
            return body.includes('You stopped this response');
        }""")
        return text
    except Exception:
        return False


def find_generated_image(page):
    """
    Find a generated image in the latest Gemini response.
    Returns (element, src_url) or (None, None).

    Strategy: look for <img> tags with large natural dimensions,
    prioritising those inside response containers.
    """
    try:
        # Use JS to scan all images and return info about the best candidate
        result = page.evaluate("""() => {
            const imgs = document.querySelectorAll('img');
            let best = null;
            let bestArea = 0;
            for (const img of imgs) {
                const w = img.naturalWidth;
                const h = img.naturalHeight;
                const src = img.src || '';
                // Skip tiny images (profile icons, UI elements)
                if (w < 256 || h < 256) continue;
                // Skip SVGs
                if (src.startsWith('data:image/svg')) continue;
                // Skip very small file-size base64 (likely placeholders)
                if (src.startsWith('data:') && src.length < 1000) continue;
                const area = w * h;
                if (area > bestArea) {
                    bestArea = area;
                    best = { src: src, width: w, height: h, index: Array.from(imgs).indexOf(img) };
                }
            }
            return best;
        }""")

        if result and result.get("src"):
            # Get the actual element handle for blob extraction if needed
            imgs = page.query_selector_all("img")
            idx = result["index"]
            if idx < len(imgs):
                return imgs[idx], result["src"]
    except Exception as e:
        print(f"    [WARN] Image scan error: {e}")

    return None, None


def download_generated_image(page, img_el, src, output_path):
    """
    Download the generated image to disk.
    Handles blob:, data:, and regular URLs.
    Returns True on success.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        if src.startswith("data:image"):
            # Base64-encoded data URL
            if "," not in src:
                return False
            b64_data = src.split(",", 1)[1]
            data = base64.b64decode(b64_data)
            if len(data) < 5000:
                print(f"    [WARN] Image data too small ({len(data)} bytes), likely a placeholder")
                return False
            output_path.write_bytes(data)
            print(f"    [OK] Saved (base64, {len(data):,} bytes)")
            return True

        if src.startswith("blob:"):
            # Method A: Draw image to canvas and export as PNG data URL
            data_url = page.evaluate("""(imgEl) => {
                try {
                    const canvas = document.createElement('canvas');
                    canvas.width = imgEl.naturalWidth;
                    canvas.height = imgEl.naturalHeight;
                    const ctx = canvas.getContext('2d');
                    ctx.drawImage(imgEl, 0, 0);
                    return canvas.toDataURL('image/png');
                } catch(e) {
                    return 'error:' + e.message;
                }
            }""", img_el)

            if data_url and data_url.startswith("data:image") and "," in data_url:
                b64_data = data_url.split(",", 1)[1]
                data = base64.b64decode(b64_data)
                if len(data) < 5000:
                    print(f"    [WARN] Canvas data too small ({len(data)} bytes)")
                else:
                    output_path.write_bytes(data)
                    print(f"    [OK] Saved (canvas, {len(data):,} bytes)")
                    return True

            if data_url and data_url.startswith("error:"):
                print(f"    [WARN] Canvas export failed: {data_url}")

            # Method B: Use Playwright's element screenshot as last resort
            try:
                print("    [INFO] Trying element screenshot fallback...")
                img_el.screenshot(path=str(output_path))
                fsize = output_path.stat().st_size if output_path.exists() else 0
                if fsize > 5000:
                    print(f"    [OK] Saved (screenshot, {fsize:,} bytes)")
                    return True
                else:
                    print(f"    [WARN] Screenshot too small ({fsize} bytes)")
                    if output_path.exists():
                        output_path.unlink()
            except Exception as e2:
                print(f"    [WARN] Element screenshot failed: {e2}")

            return False

        # Regular URL — download via urllib
        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        if len(data) < 5000:
            print(f"    [WARN] Downloaded file too small ({len(data)} bytes)")
            return False
        output_path.write_bytes(data)
        print(f"    [OK] Saved (url, {len(data):,} bytes)")
        return True

    except Exception as e:
        print(f"    [WARN] Download failed: {e}")
        return False


def try_click_download_button(page):
    """
    Some Gemini responses have a download button on the image.
    Try to click it and handle the download.
    """
    download_sels = [
        'button[aria-label*="Download" i]',
        'button[aria-label*="download" i]',
        '[data-mat-icon-name="download"]',
        'button[aria-label*="Save" i]',
    ]
    for sel in download_sels:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                return btn
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Reusable helpers for other scripts (match QA, dynamic prompts)
# ---------------------------------------------------------------------------

CHROME_PROFILE_DIR = PROJECT_ROOT / ".chrome-automation-profile"


def create_gemini_session(playwright_instance, headless=False):
    """
    Launch Chrome with persistent profile and navigate to Gemini.
    Returns (browser_context, page) ready for interaction.

    The browser context shares the Chrome automation profile, so Google
    login persists across runs. On first use, sign in manually in the
    browser window that opens.
    """
    launch_args = ["--disable-blink-features=AutomationControlled"]

    browser = playwright_instance.chromium.launch_persistent_context(
        user_data_dir=str(CHROME_PROFILE_DIR),
        headless=headless,
        channel="chrome",
        args=launch_args,
        viewport={"width": 1920, "height": 1080},
        accept_downloads=True,
    )
    page = browser.pages[0] if browser.pages else browser.new_page()

    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)

    print("[AUTH] Waiting for Gemini chat to load...")
    print("  If you see a login page, sign in manually in the browser window.")

    input_el = wait_for_chat_input(page, timeout_s=120)
    if not input_el:
        browser.close()
        raise RuntimeError("Could not find Gemini chat input after 120s")

    print("[READY] Gemini session active.\n")
    return browser, page


def extract_response_text(page, timeout_s=120):
    """
    Wait for Gemini to finish responding, then extract the text content
    of the most recent model response.
    """
    start_time = time.time()
    # Brief grace period for streaming to start
    time.sleep(3)

    while time.time() - start_time < timeout_s:
        if not is_response_streaming(page):
            time.sleep(2)
            if not is_response_streaming(page):
                break
        time.sleep(2)
        elapsed = int(time.time() - start_time)
        if elapsed % 20 == 0 and elapsed > 0:
            print(f"    Still waiting for response... ({elapsed}s)")

    text = page.evaluate("""() => {
        // Strategy 1: model turns by role attribute
        let turns = document.querySelectorAll('[data-message-author-role="model"]');
        if (turns.length > 0) {
            return turns[turns.length - 1].innerText || '';
        }
        // Strategy 2: message-content elements
        turns = document.querySelectorAll('message-content');
        if (turns.length > 0) {
            return turns[turns.length - 1].innerText || '';
        }
        // Strategy 3: response containers
        turns = document.querySelectorAll('.model-response-text, .response-container');
        if (turns.length > 0) {
            return turns[turns.length - 1].innerText || '';
        }
        // Strategy 4: longest text block (heuristic fallback)
        const blocks = document.querySelectorAll('.markdown, .markdown-main-panel, [class*="response"]');
        let longest = '';
        for (const b of blocks) {
            const t = b.innerText || '';
            if (t.length > longest.length) longest = t;
        }
        return longest;
    }""")

    return text.strip()


def upload_image_to_chat(page, image_path):
    """
    Upload an image file to the Gemini chat input area.
    Returns True if the upload succeeded.
    """
    image_path = Path(image_path)
    if not image_path.exists():
        print(f"    [ERROR] Image not found: {image_path}")
        return False

    # Method 1: Set files on hidden input elements directly
    try:
        file_inputs = page.query_selector_all('input[type="file"]')
        for fi in file_inputs:
            try:
                fi.set_input_files(str(image_path))
                time.sleep(3)
                return True
            except Exception:
                continue
    except Exception as e:
        print(f"    [WARN] Direct file input failed: {e}")

    # Method 2: Use file chooser triggered by upload button
    upload_selectors = [
        'button[aria-label*="Upload" i]',
        'button[aria-label*="Attach" i]',
        'button[aria-label*="Add image" i]',
        'button[aria-label*="image" i]',
        'button[aria-label*="Add file" i]',
        '[data-mat-icon-name="add_photo_alternate"]',
    ]
    for sel in upload_selectors:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                with page.expect_file_chooser(timeout=5000) as fc_info:
                    btn.click()
                fc = fc_info.value
                fc.set_files(str(image_path))
                time.sleep(3)
                return True
        except Exception:
            continue

    print(f"    [ERROR] Could not upload image to Gemini chat")
    return False


def send_text_and_get_response(page, prompt_text, timeout_s=120):
    """
    Navigate to a fresh Gemini chat, send a text prompt, wait for
    the response, and return it as a string. Returns None on failure.
    """
    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
    time.sleep(2)

    input_el = wait_for_chat_input(page, timeout_s=30)
    if not input_el:
        print("    [ERROR] Could not find chat input")
        return None

    if not inject_prompt(page, input_el, prompt_text):
        print("    [ERROR] Could not inject prompt")
        return None

    time.sleep(0.5)
    if not click_send(page):
        print("    [ERROR] Could not send prompt")
        return None

    return extract_response_text(page, timeout_s=timeout_s)


def upload_image_and_get_response(page, image_path, prompt_text, timeout_s=180):
    """
    Navigate to a fresh Gemini chat, upload an image with a text prompt,
    wait for the response, and return it as a string. Returns None on failure.
    """
    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
    time.sleep(2)

    input_el = wait_for_chat_input(page, timeout_s=30)
    if not input_el:
        print("    [ERROR] Could not find chat input")
        return None

    if not upload_image_to_chat(page, image_path):
        print("    [ERROR] Could not upload image")
        return None

    # Re-find input after upload (DOM may have changed)
    input_el = wait_for_chat_input(page, timeout_s=10)
    if not input_el:
        print("    [ERROR] Chat input lost after image upload")
        return None

    if not inject_prompt(page, input_el, prompt_text):
        print("    [ERROR] Could not inject prompt after image upload")
        return None

    time.sleep(0.5)
    if not click_send(page):
        print("    [ERROR] Could not send prompt")
        return None

    return extract_response_text(page, timeout_s=timeout_s)


# ---------------------------------------------------------------------------
# Main generation loop
# ---------------------------------------------------------------------------

def run_generation(pending: list[dict], headless: bool = False):
    """Run the browser automation to generate images."""
    chrome_profile = find_chrome_profile()

    with sync_playwright() as p:
        print("[BROWSER] Launching Chrome...")
        print("  If this is your first run, you may need to log into Google.")
        print("  The script will wait for you to be on the Gemini page.\n")

        launch_args = [
            "--disable-blink-features=AutomationControlled",
        ]

        if chrome_profile:
            profile_dir = PROJECT_ROOT / ".chrome-automation-profile"
            browser = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                headless=headless,
                channel="chrome",
                args=launch_args,
                viewport={"width": 1920, "height": 1080},
                accept_downloads=True,
            )
            page = browser.pages[0] if browser.pages else browser.new_page()
        else:
            browser = p.chromium.launch(headless=headless, args=launch_args)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                accept_downloads=True,
            )
            page = context.new_page()

        # Navigate to Gemini
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)

        # Wait for chat to be ready
        print("[AUTH] Waiting for Gemini chat to load...")
        print("  If you see a login page, sign in manually in the browser window.")
        print("  The script will auto-detect when the chat is ready.\n")

        input_el = wait_for_chat_input(page, timeout_s=120)
        if not input_el:
            print("[ERROR] Could not find Gemini chat input after 120s. Exiting.")
            browser.close()
            return

        print("[READY] Gemini chat detected. Starting generation...\n")

        completed = load_progress()
        success = 0
        failed = 0

        for i, p_data in enumerate(pending):
            output_path = LIBRARY_DIR / p_data["folder"].replace("library/", "") / p_data["filename"]
            print(f"\n[{i+1}/{len(pending)}] #{p_data['num']:03d} · {p_data['filename']}")

            if output_path.exists():
                print(f"    [SKIP] Already exists")
                completed.add(p_data["num"])
                save_progress(completed)
                continue

            prompt_text = f"Generate a high-resolution portrait 9:16 image (1080x1920), ultra detailed, best quality: {p_data['prompt']}"
            img_saved = False

            for attempt in range(1, MAX_RETRIES + 1):
                if attempt > 1:
                    print(f"    [RETRY {attempt}/{MAX_RETRIES}] Navigating to fresh chat...")
                    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                    time.sleep(3)

                try:
                    # 1. Find the input
                    input_el = wait_for_chat_input(page, timeout_s=20)
                    if not input_el:
                        print("    [ERROR] Could not find chat input")
                        continue

                    # 2. Inject the prompt text
                    if not inject_prompt(page, input_el, prompt_text):
                        print("    [ERROR] Could not inject prompt text")
                        continue

                    time.sleep(0.5)

                    # 3. Send the prompt
                    if not click_send(page):
                        print("    [ERROR] Could not send prompt")
                        continue

                    print(f"    [SENT] Waiting for image generation...")

                    # 4. Wait for the response to complete and image to appear.
                    #    Image generation typically takes 15-60 seconds.
                    #    We poll every 5 seconds, passively.
                    poll_start = time.time()
                    img_el = None
                    img_src = None

                    while time.time() - poll_start < IMAGE_WAIT_TIMEOUT:
                        time.sleep(5)

                        elapsed = int(time.time() - poll_start)

                        # Check if we got an image
                        img_el, img_src = find_generated_image(page)
                        if img_el and img_src:
                            print(f"    [IMG] Found generated image ({elapsed}s)")
                            break

                        # Check if response was stopped (error state)
                        if response_was_stopped(page):
                            print(f"    [WARN] Response was stopped by Gemini ({elapsed}s)")
                            break

                        # Check if still streaming
                        streaming = is_response_streaming(page)
                        if streaming:
                            if elapsed % 15 == 0:
                                print(f"    [WAIT] Still generating... ({elapsed}s)")
                        else:
                            # Not streaming — give it a grace period before giving up
                            # (response text might have finished but image still loading)
                            if elapsed > 30:
                                # One more check for images after a brief pause
                                time.sleep(3)
                                img_el, img_src = find_generated_image(page)
                                if img_el and img_src:
                                    print(f"    [IMG] Found generated image ({elapsed}s)")
                                break

                    # 5. Try to download the image
                    if img_el and img_src:
                        if download_generated_image(page, img_el, img_src, output_path):
                            img_saved = True
                            break
                        else:
                            print("    [WARN] Image found but download failed")
                    else:
                        print(f"    [WARN] No generated image found after {IMAGE_WAIT_TIMEOUT}s")
                        # Take debug screenshot
                        debug_path = PROJECT_ROOT / "output" / "image-prompts" / f"debug-{p_data['num']:03d}.png"
                        try:
                            page.screenshot(path=str(debug_path))
                            print(f"    [DEBUG] Screenshot saved: {debug_path}")
                        except Exception:
                            pass

                except Exception as e:
                    print(f"    [ERROR] {e}")
                    # Try to recover
                    try:
                        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                    except Exception:
                        pass
                    time.sleep(3)

            if img_saved:
                # Upscale to Instagram optimal resolution
                upscale_to_instagram(output_path)
                success += 1
                completed.add(p_data["num"])
                save_progress(completed)
                fsize = output_path.stat().st_size
                print(f"    [DONE] {output_path.name} ({fsize:,} bytes) — {success} done, {len(pending)-i-1} left")
            else:
                failed += 1
                print(f"    [FAIL] Could not generate image after {MAX_RETRIES} attempts")

            # Navigate to a fresh chat for the next prompt
            if i < len(pending) - 1:
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                time.sleep(DELAY_BETWEEN_PROMPTS)

        print(f"\n{'='*60}")
        print(f"  Generated: {success}")
        print(f"  Failed:    {failed}")
        print(f"  Total:     {len(completed)}/{len(load_all_prompts())} complete")
        print(f"{'='*60}")

        # Close browser (don't block on input when running non-interactively)
        try:
            if sys.stdin.isatty():
                input("\nPress Enter to close browser...")
        except (EOFError, OSError):
            pass
        browser.close()


def main():
    parser = argparse.ArgumentParser(description="Generate images via Gemini web chat")
    parser.add_argument("--batch", type=str, help="Only process specific batch (e.g., '01')")
    parser.add_argument("--start", type=int, default=1, help="Start from prompt number N")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be generated")
    parser.add_argument("--no-reverse", action="store_true", help="Generate in forward order (default is reverse)")
    args = parser.parse_args()

    all_prompts = load_all_prompts(args.batch)
    completed = load_progress()

    pending = [
        p for p in all_prompts
        if p["num"] >= args.start and p["num"] not in completed
    ]

    # Skip if file already exists
    truly_pending = []
    for p in pending:
        output_path = LIBRARY_DIR / p["folder"].replace("library/", "") / p["filename"]
        if output_path.exists():
            completed.add(p["num"])
        else:
            truly_pending.append(p)
    pending = truly_pending
    save_progress(completed)

    # Default to reverse order
    if not args.no_reverse:
        pending = list(reversed(pending))

    print(f"\n{'='*60}")
    print(f"  Total prompts: {len(all_prompts)}")
    print(f"  Already done:  {len(completed)}")
    print(f"  Pending:       {len(pending)}")
    print(f"  Order:         {'forward' if args.no_reverse else 'reverse (120→1)'}")
    print(f"{'='*60}\n")

    if not pending:
        print("Nothing to generate!")
        return

    if args.dry_run:
        for p in pending:
            output_path = LIBRARY_DIR / p["folder"].replace("library/", "") / p["filename"]
            print(f"  #{p['num']:03d} → {output_path}")
        print(f"\n  Would generate {len(pending)} images.")
        return

    run_generation(pending)


if __name__ == "__main__":
    main()
