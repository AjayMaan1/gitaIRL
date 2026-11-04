#!/usr/bin/env python3
"""
Generate a "Lord Krishna" persona TTS script and audio via Gemini Web UI.
Uses Playwright to automate the Gemini chat, sending the specialized 
Master Prompt and capturing both the text and the resulting audio.

Usage:
    python scripts/generate_krishna_tts_web.py --topic "Fear of the future"
"""

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

# --- Config ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
GEMINI_URL = "https://gemini.google.com/app"
AUDIO_WAIT_TIMEOUT = 180
MAX_RETRIES = 2

MASTER_PROMPT_TEMPLATE = """
Role: You are an expert Creative Director and Scriptwriter. Your goal is to recreate the persona of Lord Krishna—wise, calm, divine, and comforting.

Task Requirements:
When I give you a topic or a problem, you must provide three distinct sections:

1. Scene Description: A vivid, atmospheric setting (e.g., Kurukshetra at dawn).
2. Sample Context: Instructions for the AI on tone, pacing, and the "Lord Krishna" persona (warm, steady, philosophical).
3. The Hinglish Script:
    * Use a natural mix of Hindi and English.
    * Ensure the wisdom sounds like it’s coming from the Bhagavad Gita but applied to modern contexts.
    * Keep the language rhythmic and slow. Use commas and ellipses (...) frequently.

IMPORTANT: After generating the text, I want you to read it aloud. Use the "Listen" feature voice profile (Algenib/deep warm male).

Current Topic: {topic}

Return the output in this structure:
SCENE: [description]
CONTEXT: [instructions]
SCRIPT: [the script text]
"""

# Import browser helpers from existing web script
from generate_tts_gemini_web import (
    find_chrome_profile, wait_for_chat_input, inject_prompt, 
    click_send, is_response_streaming, find_audio_element,
    download_audio_from_src, find_download_button, click_download_and_capture
)

def extract_script_from_response(text):
    """Parse sections from Gemini's text response."""
    scene = re.search(r"SCENE:\s*(.*?)(?=\nCONTEXT:|\nSCRIPT:|$)", text, re.DOTALL | re.IGNORECASE)
    context = re.search(r"CONTEXT:\s*(.*?)(?=\nSCRIPT:|$)", text, re.DOTALL | re.IGNORECASE)
    script = re.search(r"SCRIPT:\s*(.*)", text, re.DOTALL | re.IGNORECASE)
    
    return {
        "scene": scene.group(1).strip() if scene else "A divine atmosphere.",
        "context": context.group(1).strip() if context else "Calm and wise.",
        "script": script.group(1).strip() if script else text
    }

def generate_krishna_content(topic: str, output_path: Path):
    """Run Playwright to generate content via Gemini Web."""
    chrome_profile = find_chrome_profile()
    prompt_text = MASTER_PROMPT_TEMPLATE.format(topic=topic)

    with sync_playwright() as p:
        print("[BROWSER] Launching Chrome...")
        launch_args = ["--disable-blink-features=AutomationControlled"]
        profile_dir = PROJECT_ROOT / ".chrome-automation-profile"

        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            channel="chrome",
            args=launch_args,
            viewport={"width": 1920, "height": 1080},
            accept_downloads=True,
        )
        page = browser.pages[0] if browser.pages else browser.new_page()

        # Intercept audio
        captured_audio = {"data": None, "content_type": None}
        def handle_response(response):
            try:
                ct = response.headers.get("content-type", "")
                if any(t in ct for t in ["audio/", "application/ogg", "application/octet-stream"]):
                    body = response.body()
                    if len(body) > 5000:
                        captured_audio["data"] = body
                        captured_audio["content_type"] = ct
                        print(f"    [INTERCEPT] Captured audio: {len(body):,} bytes")
            except Exception: pass

        page.on("response", handle_response)
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)

        print("[AUTH] Waiting for chat input...")
        input_el = wait_for_chat_input(page)
        if not input_el:
            print("[ERROR] Input not found.")
            browser.close()
            return

        inject_prompt(page, input_el, prompt_text)
        time.sleep(0.5)
        click_send(page)

        print("[SENT] Waiting for script generation...")
        
        # Wait for streaming to finish
        time.sleep(5)
        while is_response_streaming(page):
            time.sleep(2)
        
        # Extract text
        last_response = page.query_selector_all(".model-response-text")[-1]
        raw_text = last_response.inner_text()
        content = extract_script_from_response(raw_text)
        
        print("\n--- GENERATED SCRIPT ---")
        print(f"SCENE: {content['scene']}")
        print(f"SCRIPT:\n{content['script']}\n")

        # Now trigger the "Listen" feature if possible, or wait for auto-gen
        print("[TTS] Looking for 'Listen' button or intercepted audio...")
        
        listen_selectors = [
            'button[aria-label*="Listen" i]',
            'button[mattooltip*="Listen" i]',
            '.read-aloud-button',
            'button:has(mat-icon[data-mat-icon-name="volume_up"])'
        ]
        
        for sel in listen_selectors:
            btn = page.query_selector(sel)
            if btn and btn.is_visible():
                print("    [ACTION] Clicking Listen button...")
                btn.click()
                break

        # Poll for audio
        poll_start = time.time()
        audio_saved = False
        while time.time() - poll_start < AUDIO_WAIT_TIMEOUT:
            if captured_audio["data"]:
                ext = ".mp3" if "mpeg" in captured_audio["content_type"] else ".wav"
                final_path = output_path.with_suffix(ext)
                final_path.write_bytes(captured_audio["data"])
                print(f"    [OK] Saved audio -> {final_path.name}")
                audio_saved = True
                break
            time.sleep(2)

        if not audio_saved:
            print("    [WARN] No audio captured automatically.")

        # Save metadata
        with open(output_path.with_suffix(".json"), "w") as f:
            json.dump(content, f, indent=2)

        print("\nPress Enter to close browser...")
        try: input()
        except: pass
        browser.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", type=str, required=True)
    parser.add_argument("--output", type=str)
    args = parser.parse_args()

    safe_topic = re.sub(r'[^a-zA-Z0-9]', '_', args.topic[:30]).lower()
    output_dir = Path("output/krishna_tts_web")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = Path(args.output) if args.output else output_dir / f"{safe_topic}.wav"

    generate_krishna_content(args.topic, output_path)

if __name__ == "__main__":
    # Add project root to sys.path so we can import helpers
    sys.path.append(str(PROJECT_ROOT / "scripts"))
    main()
