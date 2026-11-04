#!/usr/bin/env python3
"""
Generate a "Lord Krishna" persona TTS script and audio via Gemini Web + AI Studio.
1. Generates the script via Gemini Web chat.
2. Uses the AI Studio TTS tool for high-quality Algenib voice output.

Usage:
    python scripts/generate_krishna_tts_aistudio.py --topic "Fear of the future"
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
AISTUDIO_TTS_URL = "https://aistudio.google.com/generate-speech?model=gemini-2.5-pro-preview-tts"
AUDIO_WAIT_TIMEOUT = 120

MASTER_PROMPT_TEMPLATE = """
Role: You are an expert Creative Director and Scriptwriter. Your goal is to recreate the persona of Lord Krishna—wise, calm, divine, and comforting.

Task Requirements:
When I give you a topic or a problem, you must provide three distinct sections:

1. Scene Description: A vivid, atmospheric setting.
2. Sample Context: Instructions for the persona (warm, steady, philosophical).
3. The Hinglish Script:
    * Use a natural mix of Hindi and English.
    * Use [tags] like [pause] and [smile] (I will clean these for the final TTS).
    * Keep it rhythmic and slow with commas and ellipses (...).

Current Topic: {topic}

Return the output in this structure:
SCENE: [description]
CONTEXT: [instructions]
SCRIPT: [the script text]
"""

# Helper to find Chrome profile
def find_chrome_profile():
    candidates = [
        Path.home() / "Library" / "Application Support" / "Google" / "Chrome",
        Path.home() / "Library" / "Application Support" / "Chromium",
    ]
    for c in candidates:
        if c.exists(): return str(c)
    return None

def extract_script(text):
    scene = re.search(r"SCENE:\s*(.*?)(?=\nCONTEXT:|\nSCRIPT:|$)", text, re.DOTALL | re.IGNORECASE)
    context = re.search(r"CONTEXT:\s*(.*?)(?=\nSCRIPT:|$)", text, re.DOTALL | re.IGNORECASE)
    script = re.search(r"SCRIPT:\s*(.*)", text, re.DOTALL | re.IGNORECASE)
    return {
        "scene": scene.group(1).strip() if scene else "Divine setting.",
        "context": context.group(1).strip() if context else "Calm/Wise.",
        "script": script.group(1).strip() if script else text
    }

def run_automation(topic, output_path):
    chrome_profile = find_chrome_profile()
    profile_dir = PROJECT_ROOT / ".chrome-automation-profile"

    with sync_playwright() as p:
        print("[BROWSER] Launching Chrome with profile...")
        browser = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            channel="chrome",
            args=["--disable-blink-features=AutomationControlled"],
            viewport={"width": 1440, "height": 900},
            accept_downloads=True
        )
        page = browser.pages[0]

        # --- PART 1: GENERATE SCRIPT ---
        print("[STAGE 1] Navigating to Gemini for script...")
        page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)
        
        # Simple selector logic for Gemini input
        input_sel = 'div[contenteditable="true"], .ql-editor'
        page.wait_for_selector(input_sel, timeout=60000)
        
        prompt = MASTER_PROMPT_TEMPLATE.format(topic=topic)
        page.click(input_sel)
        page.keyboard.type(prompt, delay=10)
        page.keyboard.press("Enter")
        
        print("    Waiting for AI response...")
        time.sleep(15) # Wait for initial stream
        
        # Poll for completion
        try:
            page.wait_for_selector('button[aria-label*="Listen" i], .read-aloud-button', timeout=60000)
        except:
            print("    [WARN] Wait for completion timed out, attempting to read anyway...")
        
        # Get the text
        responses = page.query_selector_all(".model-response-text, message-content, .response-container")
        if not responses:
            print("[ERROR] Could not find any response text.")
            browser.close()
            return
            
        raw_text = responses[-1].inner_text()
        content = extract_script(raw_text)
        print(f"    [OK] Script generated. Length: {len(content['script'])} chars.")

        # --- PART 2: GENERATE TTS IN AI STUDIO ---
        print("[STAGE 2] Navigating to AI Studio TTS...")
        page.goto(AISTUDIO_TTS_URL, wait_until="domcontentloaded", timeout=60000)
        
        # Selector for the text area in AI Studio Generate Speech
        textarea_sel = 'textarea, .ql-editor, [contenteditable="true"]'
        page.wait_for_selector(textarea_sel, timeout=30000)
        
        # Clean the script for TTS
        clean_script = content['script'].replace("[pause]", " ... ").replace("[smile]", "").replace("[wise]", "").replace("[calm]", "")
        
        # Fill the text
        page.fill(textarea_sel, clean_script)
        print("    Text injected into AI Studio.")

        # Select Algenib voice
        print("    Selecting Algenib voice...")
        # AI Studio uses a dropdown/select for voices
        try:
            page.click('mat-select, .voice-selector, button:has-text("Voice")')
            time.sleep(1)
            page.click('mat-option:has-text("Algenib"), .option:has-text("Algenib")')
        except:
            print("    [WARN] Could not automate voice selection. Please select 'Algenib' manually if needed.")

        # Intercept audio response
        captured_audio = {"data": None}
        def on_response(response):
            if "audio" in response.headers.get("content-type", ""):
                body = response.body()
                if len(body) > 5000:
                    captured_audio["data"] = body
                    print(f"    [INTERCEPT] Captured audio: {len(body):,} bytes")

        page.on("response", on_response)

        print("[ACTION] Click 'Generate' or 'Listen' in AI Studio to produce audio.")
        print("    (Script will wait for network capture or manual download)")
        
        # Wait for capture
        start_time = time.time()
        while time.time() - start_time < AUDIO_WAIT_TIMEOUT:
            if captured_audio["data"]:
                output_path.write_bytes(captured_audio["data"])
                print(f"    [OK] Audio saved to {output_path.name}")
                break
            time.sleep(2)

        if not captured_audio["data"]:
            print("    [TIMEOUT] Auto-capture failed. Please download manually in the browser.")
            print(f"    Target path: {output_path}")

        # Save metadata
        with open(output_path.with_suffix(".json"), "w") as f:
            json.dump(content, f, indent=2)

        print("\nPress Enter to finish and close...")
        try: input()
        except: pass
        browser.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", type=str, required=True)
    parser.add_argument("--output", type=str)
    args = parser.parse_args()

    safe_topic = re.sub(r'[^a-zA-Z0-9]', '_', args.topic[:30]).lower()
    output_dir = Path("output/krishna_tts_aistudio")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = Path(args.output) if args.output else output_dir / f"{safe_topic}.mp3"

    run_automation(args.topic, output_path)

if __name__ == "__main__":
    main()
