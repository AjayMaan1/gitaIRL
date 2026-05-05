#!/usr/bin/env python3
"""
Generate TTS narration for a Gita reel via Gemini web chat.

Uses Playwright to automate Gemini's audio generation. Sends the narration text,
waits for audio generation, intercepts the audio response, and saves it locally.

Usage:
    python scripts/generate_tts_gemini_web.py --props output/2/4/scholar/gita_verse.json
    python scripts/generate_tts_gemini_web.py --props output/2/4/scholar/gita_verse.json --voice warm
    python scripts/generate_tts_gemini_web.py --text "Custom text to narrate"
    python scripts/generate_tts_gemini_web.py --props ... --dry-run
"""

import argparse
import base64
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

# --- Config ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
GEMINI_URL = "https://gemini.google.com/app"
AUDIO_WAIT_TIMEOUT = 180  # seconds
MAX_RETRIES = 2

VOICE_STYLES = {
    "warm": "a warm, calm, storytelling male voice. Speak clearly and naturally, like narrating to a close friend. Moderate pace, gentle tone.",
    "epic": "a deep, resonant male voice with gravitas. Speak as if narrating an ancient epic. Measured pace, dramatic pauses.",
    "young": "a clear, engaging young male voice. Speak conversationally, like explaining something fascinating to a friend. Natural pace.",
    "female": "a warm, clear female voice. Speak with gentle authority, like a wise teacher telling a story. Moderate pace.",
}
DEFAULT_VOICE = "warm"

sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None


# ---------------------------------------------------------------------------
# Browser helpers (from generate_music_gemini_web.py)
# ---------------------------------------------------------------------------

def find_chrome_profile():
    candidates = [
        Path.home() / "Library" / "Application Support" / "Google" / "Chrome",
        Path.home() / "Library" / "Application Support" / "Chromium",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def wait_for_chat_input(page, timeout_s=120):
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
    except Exception:
        pass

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
    except Exception:
        pass

    try:
        input_el.click()
        time.sleep(0.2)
        page.keyboard.press("Meta+a")
        page.keyboard.press("Backspace")
        time.sleep(0.2)
        page.keyboard.type(text, delay=5)
        time.sleep(0.3)
        return True
    except Exception:
        return False


def click_send(page):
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
    checks = [
        '.loading-indicator', '.thinking-indicator',
        '[aria-label*="loading" i]', '.response-streaming',
        'button[aria-label*="Stop" i]', 'button[aria-label*="stop" i]',
        'mat-progress-spinner', '.progress-spinner',
        '.thinking-animation', '.model-thinking',
    ]
    try:
        for sel in checks:
            el = page.query_selector(sel)
            if el and el.is_visible():
                return True
    except Exception:
        pass
    return False


def find_audio_element(page):
    try:
        result = page.evaluate("""() => {
            function searchForAudio(root) {
                const audios = root.querySelectorAll('audio');
                for (const audio of audios) {
                    const src = audio.src || '';
                    const sourceSrc = audio.querySelector('source')?.src || '';
                    if (src) return { src, type: 'audio-element' };
                    if (sourceSrc) return { src: sourceSrc, type: 'audio-source' };
                }
                const videos = root.querySelectorAll('video');
                for (const video of videos) {
                    const src = video.src || '';
                    if (src && src.includes('usercontent.google.com'))
                        return { src, type: 'video-audio' };
                    if (src && src.match(/\\.(mp4|webm|ogg)($|\\?)/i))
                        return { src, type: 'video-audio' };
                }
                const players = root.querySelectorAll(
                    '[class*="audio"], [class*="player"], [data-audio], [aria-label*="audio" i], [aria-label*="play" i]'
                );
                for (const el of players) {
                    const audio = el.querySelector('audio');
                    if (audio && audio.src) return { src: audio.src, type: 'nested-audio' };
                    const video = el.querySelector('video');
                    if (video && video.src) return { src: video.src, type: 'nested-video' };
                }
                const links = root.querySelectorAll('a[href]');
                for (const link of links) {
                    const href = link.href || '';
                    if (href.match(/\\.(wav|mp3|ogg|m4a|webm|flac|mp4)($|\\?)/i))
                        return { src: href, type: 'download-link' };
                    if (href.includes('usercontent.google.com'))
                        return { src: href, type: 'google-download' };
                }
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


def download_audio_from_src(page, src, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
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
                } catch(e) { return 'error:' + e.message; }
            }""", src)
            if data_b64 and not str(data_b64).startswith("error:") and "," in str(data_b64):
                b64_part = data_b64.split(",", 1)[1]
                data = base64.b64decode(b64_part)
                if len(data) > 1000:
                    output_path.write_bytes(data)
                    print(f"    [OK] Saved audio (blob, {len(data):,} bytes)")
                    return True

        elif src.startswith("data:"):
            b64_data = src.split(",", 1)[1]
            data = base64.b64decode(b64_data)
            if len(data) > 1000:
                output_path.write_bytes(data)
                print(f"    [OK] Saved audio (base64, {len(data):,} bytes)")
                return True

        else:
            print(f"    [INFO] Downloading from: {src[:120]}...")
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
                } catch(e) { return 'error:' + e.message; }
            }""", src)
            if data_b64 and not str(data_b64).startswith("error:") and "," in str(data_b64):
                b64_part = data_b64.split(",", 1)[1]
                data = base64.b64decode(b64_part)
                if len(data) > 1000:
                    output_path.write_bytes(data)
                    print(f"    [OK] Saved audio ({len(data):,} bytes)")
                    return True

    except Exception as e:
        print(f"    [WARN] Audio download failed: {e}")
    return False


def _dismiss_overlay(page):
    try:
        page.keyboard.press("Escape")
        time.sleep(0.5)
        page.evaluate("""() => {
            document.querySelectorAll('.cdk-overlay-backdrop').forEach(el => {
                el.style.pointerEvents = 'none';
                el.style.display = 'none';
            });
        }""")
        time.sleep(0.3)
    except Exception:
        pass


def click_download_and_capture(page, dl_btn, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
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
    _dismiss_overlay(page)

    try:
        with page.expect_download(timeout=10000) as download_info:
            dl_btn.click(force=True, timeout=5000)
        download = download_info.value
        filename = download.suggested_filename or "tts.wav"
        ext = Path(filename).suffix or ".wav"
        final_path = output_path.with_suffix(ext)
        download.save_as(str(final_path))
        if final_path.stat().st_size > 1000:
            print(f"    [OK] Saved via browser download ({final_path.stat().st_size:,} bytes)")
            return True
    except Exception:
        pass

    page.evaluate("el => el.click()", dl_btn)
    time.sleep(3)
    blob_data = page.evaluate("() => window.__capturedBlobData")
    if blob_data and "," in blob_data and not str(blob_data).startswith("error"):
        b64_part = blob_data.split(",", 1)[1]
        data = base64.b64decode(b64_part)
        if len(data) > 1000:
            output_path.write_bytes(data)
            print(f"    [OK] Saved via blob capture ({len(data):,} bytes)")
            return True

    audio_src, _ = find_audio_element(page)
    if audio_src:
        return download_audio_from_src(page, audio_src, output_path)
    return False


# ---------------------------------------------------------------------------
# Narration text builder
# ---------------------------------------------------------------------------

def build_narration_text(props: dict) -> str:
    """Build narration text from verse JSON. Combines hook + verseMeaning + closing."""
    parts = []

    # Hook / opening line
    hook = props.get("hookQuestion") or props.get("openingLine") or ""
    if hook:
        parts.append(hook)

    # Main explanation
    body = props.get("overallSummary") or props.get("verseMeaning") or ""
    if body:
        parts.append(body)

    # Closing
    closing = props.get("applyToday") or props.get("closingThought") or ""
    if closing:
        parts.append(closing)

    return "\n\n".join(parts)


def build_tts_prompt(narration: str, voice_style: str) -> str:
    """Build the Gemini prompt for TTS generation."""
    style_desc = VOICE_STYLES.get(voice_style, VOICE_STYLES[DEFAULT_VOICE])
    return (
        f"Generate audio of the following text being read aloud. "
        f"Use {style_desc} "
        f"Add natural pauses between paragraphs. "
        f"Do not add any background music or sound effects. Just the voice.\n\n"
        f"---\n\n"
        f"{narration}"
    )


# ---------------------------------------------------------------------------
# Main generation flow
# ---------------------------------------------------------------------------

def generate_tts(prompt_text: str, output_path: Path):
    """Run Playwright to generate TTS via Gemini and save to output_path."""
    chrome_profile = find_chrome_profile()

    with sync_playwright() as p:
        print("[BROWSER] Launching Chrome...")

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

        # Network interception for audio
        captured_audio = {"data": None, "url": None, "content_type": None}

        def handle_response(response):
            try:
                ct = response.headers.get("content-type", "")
                if any(t in ct for t in ["audio/", "application/ogg", "application/octet-stream"]):
                    body = response.body()
                    if len(body) > 5000:
                        if captured_audio["data"] is None or len(body) > len(captured_audio["data"]):
                            captured_audio["data"] = body
                            captured_audio["url"] = response.url
                            captured_audio["content_type"] = ct
                            print(f"    [INTERCEPT] Captured audio: {len(body):,} bytes ({ct})")
            except Exception:
                pass

        page.on("response", handle_response)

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

                print("[SENT] Waiting for TTS generation...")

                poll_start = time.time()
                while time.time() - poll_start < AUDIO_WAIT_TIMEOUT:
                    time.sleep(3)
                    elapsed = int(time.time() - poll_start)

                    if captured_audio["data"] and len(captured_audio["data"]) > 5000:
                        print(f"    [AUDIO] Network capture ready ({elapsed}s)")
                        break

                    audio_src, audio_type = find_audio_element(page)
                    if audio_src:
                        print(f"    [AUDIO] Found {audio_type} element ({elapsed}s)")
                        break

                    dl_btn = find_download_button(page)
                    if dl_btn:
                        print(f"    [AUDIO] Found download button ({elapsed}s)")
                        break

                    streaming = is_response_streaming(page)
                    if streaming:
                        if elapsed % 15 == 0:
                            print(f"    [WAIT] Still generating... ({elapsed}s)")
                    else:
                        if elapsed > 30:
                            time.sleep(3)
                            if captured_audio["data"]:
                                break
                            audio_src, _ = find_audio_element(page)
                            if audio_src:
                                break
                            dl_btn = find_download_button(page)
                            if dl_btn:
                                break
                            break

                # Save audio
                output_path.parent.mkdir(parents=True, exist_ok=True)

                # Priority 1: Network-intercepted audio
                if captured_audio["data"] and len(captured_audio["data"]) > 5000:
                    ct = captured_audio["content_type"] or ""
                    ext = ".wav"
                    if "ogg" in ct:
                        ext = ".ogg"
                    elif "mpeg" in ct or "mp3" in ct:
                        ext = ".mp3"
                    final_path = output_path.with_suffix(ext)
                    final_path.write_bytes(captured_audio["data"])
                    print(f"    [OK] Saved via network interception ({len(captured_audio['data']):,} bytes) -> {final_path.name}")
                    audio_saved = True
                    break

                # Priority 2: Audio element src
                audio_src, audio_type = find_audio_element(page)
                if audio_src:
                    if download_audio_from_src(page, audio_src, output_path):
                        audio_saved = True
                        break

                # Priority 3: Download button
                dl_btn = find_download_button(page)
                if dl_btn:
                    print("    [INFO] Clicking download button...")
                    if click_download_and_capture(page, dl_btn, output_path):
                        audio_saved = True
                        break

                print(f"    [WARN] No audio captured via standard methods")
                debug_path = output_path.parent / "debug-tts.png"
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
            print("  The audio may still be visible in the Gemini chat.")
            print(f"  Please manually save it to: {output_path}")
            print("\n  Press Enter when done (or Ctrl+C to skip)...")
            try:
                if sys.stdin.isatty():
                    input()
                    candidates = list(output_path.parent.glob("tts.*"))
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
    parser = argparse.ArgumentParser(description="Generate TTS narration via Gemini web chat")
    parser.add_argument("--props", type=str, help="Path to gita_verse.json or render_props.json")
    parser.add_argument("--text", type=str, help="Override narration text directly")
    parser.add_argument("--voice", type=str, default=DEFAULT_VOICE,
                        choices=list(VOICE_STYLES.keys()),
                        help=f"Voice style (default: {DEFAULT_VOICE})")
    parser.add_argument("--output", type=str, help="Override output path")
    parser.add_argument("--dry-run", action="store_true", help="Show prompt only")
    args = parser.parse_args()

    if not args.props and not args.text:
        parser.error("Provide --props (verse JSON) or --text (direct text)")

    # Build narration text
    if args.text:
        narration = args.text
        output_dir = Path(".")
    else:
        props_path = Path(args.props)
        if not props_path.exists():
            print(f"[ERROR] File not found: {props_path}", file=sys.stderr)
            sys.exit(1)
        with open(props_path) as f:
            props = json.load(f)
        narration = build_narration_text(props)
        output_dir = props_path.parent

    prompt_text = build_tts_prompt(narration, args.voice)
    output_path = Path(args.output) if args.output else output_dir / "tts.wav"

    verse_id = ""
    if args.props:
        with open(args.props) as f:
            p = json.load(f)
        verse_id = p.get("_id", "")

    print(f"\n{'=' * 60}")
    print(f"  GEMINI TTS GENERATOR")
    if verse_id:
        print(f"  Verse: {verse_id}")
    print(f"  Voice: {args.voice}")
    print(f"  Narration: {len(narration)} chars, ~{len(narration.split())} words")
    print(f"  Output: {output_path}")
    print(f"{'=' * 60}\n")

    print(f"[NARRATION TEXT]\n{narration}\n")

    if args.dry_run:
        print(f"[FULL PROMPT]\n{prompt_text}")
        print(f"\n  [DRY RUN] Would save to: {output_path}")
        return

    success = generate_tts(prompt_text, output_path)

    if success:
        candidates = list(output_path.parent.glob("tts.*"))
        audio_files = [f for f in candidates if f.suffix in (".wav", ".mp3", ".ogg", ".m4a", ".webm", ".mp4")]
        if audio_files:
            saved = audio_files[0]
            fsize = saved.stat().st_size
            print(f"\n{'=' * 60}")
            print(f"  TTS saved: {saved}")
            print(f"  Size: {fsize:,} bytes ({fsize / 1024 / 1024:.1f} MB)")
            print(f"{'=' * 60}")
            print(f"\n  To attach to video:")
            print(f"  python scripts/attach_gita_audio.py --audio-file {saved} --video <reel.mp4>")
    else:
        print(f"\n  [FAILED] Could not generate TTS automatically.")
        print(f"  Try manually at {GEMINI_URL}")


if __name__ == "__main__":
    main()
