#!/usr/bin/env python3
"""
Generate background music for a Gita Daily reel via Gemini web chat.

Uses Playwright to automate Gemini's music generation. Sends the music prompt,
waits for audio generation, intercepts the audio response, and saves it locally.

Usage:
    python scripts/generate_music_gemini_web.py                       # use today's prompt
    python scripts/generate_music_gemini_web.py --date 2026-04-10     # specific date
    python scripts/generate_music_gemini_web.py --prompt "custom..."  # override prompt
    python scripts/generate_music_gemini_web.py --dry-run             # show prompt only
"""

import argparse
import base64
import json
import sys
import time
from datetime import date
from pathlib import Path

from playwright.sync_api import sync_playwright

# --- Config ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"
GEMINI_URL = "https://gemini.google.com/app"
AUDIO_WAIT_TIMEOUT = 300  # seconds — music generation can be slow
MAX_RETRIES = 2

# Flush prints immediately
sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None


# ---------------------------------------------------------------------------
# Browser helpers (adapted from generate_images_gemini_web.py)
# ---------------------------------------------------------------------------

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


def wait_for_chat_input(page, timeout_s=120):
    """Wait until the Gemini chat input is ready."""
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
            pass
        time.sleep(2)
        elapsed = int(timeout_s - (deadline - time.time()))
        if elapsed % 20 == 0 and elapsed > 0:
            print(f"  Still waiting for chat input... ({elapsed}s)")
    return None


def inject_prompt(page, input_el, text):
    """Paste text into the Gemini chat input."""
    # Method 1: execCommand insertText
    try:
        input_el.click()
        time.sleep(0.2)
        page.keyboard.press("Meta+a")
        page.keyboard.press("Backspace")
        time.sleep(0.2)
        page.evaluate("""(text) => {
            document.execCommand('insertText', false, text);
        }""", text)
        time.sleep(0.3)
        content = input_el.text_content() or ""
        if len(content.strip()) > 20:
            return True
        print("    [WARN] execCommand produced no content, trying fallback")
    except Exception as e:
        print(f"    [WARN] execCommand failed: {e}")

    # Method 2: textContent mutation
    try:
        success = page.evaluate("""(args) => {
            const [selector, text] = args;
            const el = document.querySelector(selector) ||
                       document.querySelector('[contenteditable="true"]');
            if (!el) return false;
            el.focus();
            el.textContent = text;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            return true;
        }""", ['div.ql-editor[contenteditable="true"], rich-textarea .ql-editor, [contenteditable="true"]', text])
        if success:
            time.sleep(0.3)
            return True
    except Exception as e:
        print(f"    [WARN] textContent failed: {e}")

    # Method 3: Slow keyboard typing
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
        print(f"    [WARN] All input methods failed: {e}")
        return False


def click_send(page):
    """Click the send button."""
    send_selectors = [
        'button[aria-label*="Send" i]',
        'button[aria-label*="submit" i]',
        'button[data-mat-icon-name="send"]',
        '.send-button',
        'button.send-button',
        'button mat-icon[data-mat-icon-name="send"]',
    ]
    for sel in send_selectors:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                btn.click()
                return True
            if btn:
                parent = btn.evaluate_handle("el => el.closest('button')")
                if parent:
                    parent.as_element().click()
                    return True
        except Exception:
            continue

    try:
        page.keyboard.press("Enter")
        return True
    except Exception:
        return False


def is_response_streaming(page):
    """Check whether Gemini is still generating a response."""
    checks = [
        '.loading-indicator',
        '.thinking-indicator',
        '[aria-label*="loading" i]',
        '.response-streaming',
        'button[aria-label*="Stop" i]',
        'button[aria-label*="stop" i]',
        'mat-progress-spinner',
        '.progress-spinner',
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


# ---------------------------------------------------------------------------
# Audio detection & download
# ---------------------------------------------------------------------------

def find_audio_element(page):
    """
    Find an audio element in Gemini's response.
    Returns (audio_src, audio_type) or (None, None).
    Searches both regular DOM and shadow DOMs.
    """
    try:
        result = page.evaluate("""() => {
            function searchForAudio(root) {
                // Check <audio> elements
                const audios = root.querySelectorAll('audio');
                for (const audio of audios) {
                    const src = audio.src || '';
                    const sourceSrc = audio.querySelector('source')?.src || '';
                    if (src) return { src, type: 'audio-element' };
                    if (sourceSrc) return { src: sourceSrc, type: 'audio-source' };
                }

                // Check <video> elements — Gemini wraps generated music in <video> with MP4
                const videos = root.querySelectorAll('video');
                for (const video of videos) {
                    const src = video.src || '';
                    if (src && src.includes('usercontent.google.com'))
                        return { src, type: 'video-music' };
                    if (src && src.match(/\\.(mp4|webm|ogg)($|\\?)/i))
                        return { src, type: 'video-music' };
                }

                // Check for audio player wrappers
                const players = root.querySelectorAll(
                    '[class*="audio"], [class*="player"], [data-audio], [aria-label*="audio" i], [aria-label*="play" i]'
                );
                for (const el of players) {
                    const audio = el.querySelector('audio');
                    if (audio && audio.src) return { src: audio.src, type: 'nested-audio' };
                    const video = el.querySelector('video');
                    if (video && video.src) return { src: video.src, type: 'nested-video-music' };
                }

                // Check download links with audio/video extensions
                const links = root.querySelectorAll('a[href]');
                for (const link of links) {
                    const href = link.href || '';
                    if (href.match(/\\.(wav|mp3|ogg|m4a|webm|flac|mp4)($|\\?)/i))
                        return { src: href, type: 'download-link' };
                    if (href.includes('usercontent.google.com'))
                        return { src: href, type: 'google-download' };
                }

                // Recurse into shadow DOMs
                const allEls = root.querySelectorAll('*');
                for (const el of allEls) {
                    if (el.shadowRoot) {
                        const found = searchForAudio(el.shadowRoot);
                        if (found) return found;
                    }
                }
                return null;
            }
            return searchForAudio(document);
        }""")
        if result:
            return result["src"], result["type"]
    except Exception as e:
        print(f"    [WARN] Audio element scan error: {e}")
    return None, None


def find_download_button(page):
    """Find a download button for the generated audio."""
    selectors = [
        'button[aria-label*="Download" i]',
        'button[aria-label*="download" i]',
        '[data-mat-icon-name="download"]',
        'button[aria-label*="Save" i]',
        'a[download]',
    ]
    for sel in selectors:
        try:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                return btn
        except Exception:
            continue
    return None


def _dismiss_overlay(page):
    """Dismiss any CDK overlay backdrops that block clicks."""
    try:
        # Press Escape to close any open tooltips/menus
        page.keyboard.press("Escape")
        time.sleep(0.5)
        # Remove overlay backdrops via JS
        page.evaluate("""() => {
            document.querySelectorAll('.cdk-overlay-backdrop').forEach(el => {
                el.style.pointerEvents = 'none';
                el.style.display = 'none';
            });
        }""")
        time.sleep(0.3)
    except Exception:
        pass


def _js_click(page, element):
    """Click an element via JavaScript, bypassing pointer event interception."""
    try:
        page.evaluate("el => el.click()", element)
        return True
    except Exception as e:
        print(f"    [WARN] JS click failed: {e}")
        return False


def click_download_and_capture(page, dl_btn, output_path):
    """
    Click the download button and capture the resulting file.
    Handles CDK overlay interception, blob downloads, and standard downloads.
    Returns True on success.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Set up blob interception before clicking
    page.evaluate("""() => {
        window.__capturedBlobUrl = null;
        window.__capturedBlobData = null;
        const origCreate = URL.createObjectURL;
        URL.createObjectURL = function(blob) {
            const url = origCreate.call(this, blob);
            if (blob instanceof Blob && blob.size > 10000) {
                window.__capturedBlobUrl = url;
                const reader = new FileReader();
                reader.onload = () => { window.__capturedBlobData = reader.result; };
                reader.readAsDataURL(blob);
            }
            return url;
        };
    }""")

    # Dismiss any CDK overlay blocking the button
    _dismiss_overlay(page)

    # Strategy 1: Try Playwright click with force (bypasses actionability checks)
    try:
        with page.expect_download(timeout=10000) as download_info:
            dl_btn.click(force=True, timeout=5000)
        download = download_info.value
        filename = download.suggested_filename or "music.wav"
        ext = Path(filename).suffix or ".wav"
        final_path = output_path.with_suffix(ext)
        download.save_as(str(final_path))
        fsize = final_path.stat().st_size
        if fsize > 1000:
            print(f"    [OK] Saved via browser download ({fsize:,} bytes) → {final_path.name}")
            return True
    except Exception:
        pass

    # Strategy 2: JS click (bypasses all Playwright checks and overlays)
    _js_click(page, dl_btn)
    time.sleep(3)

    # Check blob capture
    blob_data = page.evaluate("() => window.__capturedBlobData")
    if blob_data and "," in blob_data and not str(blob_data).startswith("error"):
        b64_part = blob_data.split(",", 1)[1]
        data = base64.b64decode(b64_part)
        if len(data) > 1000:
            mime = blob_data.split(";")[0].split(":")[1] if ":" in blob_data else ""
            if "wav" in mime:
                ext = ".wav"
            elif "ogg" in mime:
                ext = ".ogg"
            elif "mp3" in mime or "mpeg" in mime:
                ext = ".mp3"
            else:
                ext = ".wav"
            final_path = output_path.with_suffix(ext)
            final_path.write_bytes(data)
            print(f"    [OK] Saved via blob capture ({len(data):,} bytes) → {final_path.name}")
            return True

    # Strategy 3: Check if downloads folder got a file
    # Also check if the network interceptor caught something by now
    time.sleep(2)

    # Strategy 4: Check if an audio element now has a downloadable src
    audio_src, _ = find_audio_element(page)
    if audio_src:
        return download_audio_from_src(page, audio_src, output_path)

    return False


def download_audio_from_src(page, src, output_path):
    """Download audio/music from a source URL (blob:, data:, or regular URL)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Determine correct file extension from URL
    def _get_ext(url, default=".mp4"):
        import re
        match = re.search(r"filename=([^&]+)", url)
        if match:
            fname = match.group(1)
            if "." in fname:
                return "." + fname.rsplit(".", 1)[1]
        for ext in [".mp4", ".wav", ".mp3", ".ogg", ".webm"]:
            if ext in url.lower():
                return ext
        return default

    try:
        if src.startswith("data:"):
            if "," not in src:
                return False
            b64_data = src.split(",", 1)[1]
            data = base64.b64decode(b64_data)
            if len(data) < 1000:
                print(f"    [WARN] Audio data too small ({len(data)} bytes)")
                return False
            output_path.write_bytes(data)
            print(f"    [OK] Saved audio (base64, {len(data):,} bytes)")
            return True

        if src.startswith("blob:"):
            data_b64 = page.evaluate("""async (src) => {
                try {
                    const resp = await fetch(src);
                    const blob = await resp.blob();
                    return new Promise((resolve) => {
                        const reader = new FileReader();
                        reader.onload = () => resolve(reader.result);
                        reader.readAsDataURL(blob);
                    });
                } catch(e) {
                    return 'error:' + e.message;
                }
            }""", src)

            if data_b64 and not str(data_b64).startswith("error:") and "," in str(data_b64):
                b64_part = data_b64.split(",", 1)[1]
                data = base64.b64decode(b64_part)
                if len(data) < 1000:
                    print(f"    [WARN] Blob audio too small ({len(data)} bytes)")
                    return False
                output_path.write_bytes(data)
                print(f"    [OK] Saved audio (blob, {len(data):,} bytes)")
                return True
            else:
                print(f"    [WARN] Blob fetch failed: {str(data_b64)[:100] if data_b64 else 'None'}")
                return False

        # Regular HTTPS URL — download via page's fetch (keeps auth cookies)
        print(f"    [INFO] Downloading from: {src[:120]}...")
        ext = _get_ext(src)
        final_path = output_path.with_suffix(ext)

        # Use page.evaluate with fetch + readAsDataURL for authenticated download
        data_b64 = page.evaluate("""async (url) => {
            try {
                const resp = await fetch(url, { credentials: 'include' });
                if (!resp.ok) return 'error:HTTP ' + resp.status;
                const blob = await resp.blob();
                return new Promise((resolve) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(reader.result);
                    reader.readAsDataURL(blob);
                });
            } catch(e) {
                return 'error:' + e.message;
            }
        }""", src)

        if data_b64 and not str(data_b64).startswith("error:") and "," in str(data_b64):
            b64_part = data_b64.split(",", 1)[1]
            data = base64.b64decode(b64_part)
            if len(data) < 1000:
                print(f"    [WARN] Downloaded file too small ({len(data)} bytes)")
                return False
            final_path.write_bytes(data)
            print(f"    [OK] Saved music ({len(data):,} bytes, {len(data)/1024/1024:.1f} MB) → {final_path.name}")
            return True
        else:
            err = str(data_b64)[:200] if data_b64 else "None"
            print(f"    [WARN] Fetch failed: {err}")

    except Exception as e:
        print(f"    [WARN] Audio download failed: {e}")

    return False


# ---------------------------------------------------------------------------
# Main generation flow
# ---------------------------------------------------------------------------

def generate_music(prompt_text: str, output_path: Path):
    """Run Playwright to generate music via Gemini and save to output_path."""
    chrome_profile = find_chrome_profile()

    with sync_playwright() as p:
        print("[BROWSER] Launching Chrome...")
        print("  If this is your first run, log into Google in the browser window.")

        launch_args = ["--disable-blink-features=AutomationControlled"]
        profile_dir = PROJECT_ROOT / ".chrome-automation-profile"

        if chrome_profile:
            browser = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                headless=False,
                channel="chrome",
                args=launch_args,
                viewport={"width": 1920, "height": 1080},
                accept_downloads=True,
            )
            page = browser.pages[0] if browser.pages else browser.new_page()
        else:
            browser = p.chromium.launch(headless=False, args=launch_args)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                accept_downloads=True,
            )
            page = context.new_page()

        # Set up network interception to capture audio responses
        captured_audio = {"data": None, "url": None, "content_type": None}

        def handle_response(response):
            try:
                ct = response.headers.get("content-type", "")
                url = response.url
                if any(t in ct for t in ["audio/", "application/ogg", "application/octet-stream"]):
                    # Skip tiny responses (likely not the actual music)
                    body = response.body()
                    if len(body) > 10000:  # At least ~10KB for real audio
                        if captured_audio["data"] is None or len(body) > len(captured_audio["data"]):
                            captured_audio["data"] = body
                            captured_audio["url"] = url
                            captured_audio["content_type"] = ct
                            print(f"    [INTERCEPT] Captured audio: {len(body):,} bytes ({ct})")
            except Exception:
                pass

        page.on("response", handle_response)

        # Navigate to Gemini
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)

        print("[AUTH] Waiting for Gemini chat to load...")
        input_el = wait_for_chat_input(page, timeout_s=120)
        if not input_el:
            print("[ERROR] Could not find Gemini chat input after 120s.")
            browser.close()
            return False

        print("[READY] Gemini chat detected.\n")
        audio_saved = False

        for attempt in range(1, MAX_RETRIES + 1):
            if attempt > 1:
                print(f"\n[RETRY {attempt}/{MAX_RETRIES}] Navigating to fresh chat...")
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                time.sleep(3)
                captured_audio["data"] = None

            try:
                input_el = wait_for_chat_input(page, timeout_s=20)
                if not input_el:
                    print("    [ERROR] Could not find chat input")
                    continue

                if not inject_prompt(page, input_el, prompt_text):
                    print("    [ERROR] Could not inject prompt")
                    continue

                time.sleep(0.5)
                if not click_send(page):
                    print("    [ERROR] Could not send prompt")
                    continue

                print("[SENT] Waiting for music generation (this may take a few minutes)...")

                # Wait for response to complete and audio to appear
                poll_start = time.time()
                while time.time() - poll_start < AUDIO_WAIT_TIMEOUT:
                    time.sleep(5)
                    elapsed = int(time.time() - poll_start)

                    # Check network-intercepted audio first (most reliable)
                    if captured_audio["data"] and len(captured_audio["data"]) > 10000:
                        print(f"    [AUDIO] Network capture ready ({elapsed}s)")
                        break

                    # Check for audio elements in the DOM
                    audio_src, audio_type = find_audio_element(page)
                    if audio_src:
                        print(f"    [AUDIO] Found {audio_type} element ({elapsed}s)")
                        break

                    # Check for download button (appears when audio is ready)
                    dl_btn = find_download_button(page)
                    if dl_btn:
                        print(f"    [AUDIO] Found download button ({elapsed}s)")
                        break

                    # Check if still streaming
                    streaming = is_response_streaming(page)
                    if streaming:
                        if elapsed % 30 == 0:
                            print(f"    [WAIT] Still generating... ({elapsed}s)")
                    else:
                        # Not streaming — give grace period
                        if elapsed > 60:
                            time.sleep(5)
                            if captured_audio["data"]:
                                break
                            audio_src, _ = find_audio_element(page)
                            if audio_src:
                                break
                            dl_btn = find_download_button(page)
                            if dl_btn:
                                print(f"    [AUDIO] Found download button ({elapsed}s)")
                                break
                            break

                # Try to save the audio
                output_path.parent.mkdir(parents=True, exist_ok=True)

                # Priority 1: Network-intercepted audio
                if captured_audio["data"] and len(captured_audio["data"]) > 10000:
                    # Determine extension from content type
                    ct = captured_audio["content_type"] or ""
                    if "wav" in ct:
                        ext = ".wav"
                    elif "ogg" in ct:
                        ext = ".ogg"
                    elif "mpeg" in ct or "mp3" in ct:
                        ext = ".mp3"
                    else:
                        ext = ".wav"  # default

                    final_path = output_path.with_suffix(ext)
                    final_path.write_bytes(captured_audio["data"])
                    print(f"    [OK] Saved via network interception ({len(captured_audio['data']):,} bytes) → {final_path.name}")
                    audio_saved = True
                    break

                # Priority 2: Audio element src
                audio_src, audio_type = find_audio_element(page)
                if audio_src:
                    if download_audio_from_src(page, audio_src, output_path):
                        audio_saved = True
                        break

                # Priority 3: Download button click with blob capture
                dl_btn = find_download_button(page)
                if dl_btn:
                    print("    [INFO] Clicking download button...")
                    if click_download_and_capture(page, dl_btn, output_path):
                        audio_saved = True
                        break

                # Priority 4: Debug — dump all media elements for diagnosis
                print(f"    [WARN] No audio captured via standard methods")
                try:
                    debug_info = page.evaluate("""() => {
                        const info = [];
                        // All audio elements
                        document.querySelectorAll('audio').forEach((a, i) => {
                            info.push('audio#' + i + ' src=' + (a.src || 'none') + ' paused=' + a.paused);
                        });
                        // All video elements (Gemini might wrap audio in video)
                        document.querySelectorAll('video').forEach((v, i) => {
                            info.push('video#' + i + ' src=' + (v.src || 'none'));
                        });
                        // All blob URLs in anchors
                        document.querySelectorAll('a[href^="blob:"]').forEach((a, i) => {
                            info.push('blob-link#' + i + ' href=' + a.href);
                        });
                        // Buttons with download-like labels
                        document.querySelectorAll('button').forEach(b => {
                            const label = b.getAttribute('aria-label') || b.textContent || '';
                            if (label.toLowerCase().includes('download') || label.toLowerCase().includes('save'))
                                info.push('btn: ' + label.trim().substring(0, 80));
                        });
                        return info;
                    }""")
                    if debug_info:
                        print("    [DEBUG] Media elements found:")
                        for item in debug_info:
                            print(f"      {item}")
                except Exception:
                    pass

                # Take debug screenshot
                debug_path = output_path.parent / "debug-music.png"
                try:
                    page.screenshot(path=str(debug_path))
                    print(f"    [DEBUG] Screenshot: {debug_path}")
                except Exception:
                    pass

            except Exception as e:
                print(f"    [ERROR] {e}")
                try:
                    page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass
                time.sleep(3)

        if not audio_saved:
            print("\n[MANUAL] Automatic download failed.")
            print("  The music may still be visible in the Gemini chat.")
            print("  Please manually save it to:")
            print(f"    {output_path}")
            print("\n  Press Enter when done (or Ctrl+C to skip)...")
            try:
                if sys.stdin.isatty():
                    input()
                    # Check if user saved it
                    candidates = list(output_path.parent.glob("music.*"))
                    if candidates:
                        print(f"    [OK] Found: {candidates[0].name}")
                        audio_saved = True
            except (EOFError, KeyboardInterrupt):
                pass

        try:
            if sys.stdin.isatty():
                input("\nPress Enter to close browser...")
        except (EOFError, OSError):
            pass
        browser.close()

    return audio_saved


def main():
    parser = argparse.ArgumentParser(description="Generate music via Gemini web chat")
    parser.add_argument("--date", type=str, help="Date folder (YYYY-MM-DD)")
    parser.add_argument("--prompt", type=str, help="Override prompt text")
    parser.add_argument("--dry-run", action="store_true", help="Show prompt only, don't launch browser")
    args = parser.parse_args()

    # Load verse JSON for date detection and prompt generation
    with open(LATEST_JSON) as f:
        props = json.load(f)

    target_date = args.date or props.get("date", date.today().strftime("%Y-%m-%d"))
    today_dir = OUTPUT_DIR / target_date

    # Load prompt
    if args.prompt:
        prompt_text = args.prompt
    else:
        prompt_file = today_dir / "music-prompt.txt"
        if not prompt_file.exists():
            print(f"[INFO] No music prompt found at {prompt_file}")
            print("[INFO] Generating prompt from verse JSON...")
            sys.path.insert(0, str(Path(__file__).parent))
            from generate_music_prompt import build_prompt
            prompt_text, duration = build_prompt(props)
            today_dir.mkdir(parents=True, exist_ok=True)
            prompt_file.write_text(prompt_text + "\n")
            print(f"[INFO] Prompt written to {prompt_file}")
        else:
            prompt_text = prompt_file.read_text().strip()

    print(f"\n{'=' * 60}")
    print(f"  GEMINI MUSIC GENERATOR")
    print(f"  Date: {target_date}")
    print(f"  Prompt length: {len(prompt_text)} chars")
    print(f"{'=' * 60}\n")

    if args.dry_run:
        print(prompt_text)
        print(f"\n  [DRY RUN] Would save to: {today_dir / 'music.wav'}")
        return

    output_path = today_dir / "music.wav"
    success = generate_music(prompt_text, output_path)

    if success:
        # Find the actual saved file (extension may vary)
        candidates = list(today_dir.glob("music.*"))
        audio_files = [f for f in candidates if f.suffix in (".wav", ".mp3", ".ogg", ".m4a", ".webm")]
        if audio_files:
            saved = audio_files[0]
            fsize = saved.stat().st_size
            print(f"\n{'=' * 60}")
            print(f"  Music saved: {saved}")
            print(f"  Size: {fsize:,} bytes ({fsize / 1024 / 1024:.1f} MB)")
            print(f"{'=' * 60}")
            print(f"\n  Next: attach to video with:")
            print(f"  python scripts/attach_gita_audio.py --audio-file {saved} --video output/{target_date}/gita-daily.mp4")
    else:
        print(f"\n  [FAILED] Could not generate music automatically.")
        print(f"  Try generating manually at {GEMINI_URL} with the prompt in:")
        print(f"    {today_dir / 'music-prompt.txt'}")


if __name__ == "__main__":
    main()
