#!/usr/bin/env python3
"""Generate storyboard images from custom prompts using Gemini web chat."""

import json
import sys
import time
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).parent))

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Generate storyboard images from prompts.json")
    parser.add_argument("--prompts", required=True, help="Path to prompts.json")
    parser.add_argument("--output", required=True, help="Output directory for images")
    parser.add_argument("--panels", type=str, help="Comma-separated panel numbers to generate (e.g., 1,3,4)")
    args = parser.parse_args()

    prompts_path = Path(args.prompts)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    with open(prompts_path) as f:
        panels = json.load(f)

    if args.panels:
        selected = [int(p.strip()) for p in args.panels.split(",")]
        panels = [p for p in panels if p["panel"] in selected]

    print(f"\n{'='*60}")
    print(f"  STORYBOARD GENERATOR")
    print(f"  {len(panels)} panels to generate")
    print(f"  Output: {output_dir}")
    print(f"{'='*60}\n")

    # Import Playwright helpers
    try:
        from playwright.sync_api import sync_playwright
        from generate_images_gemini_web import create_gemini_session
    except ImportError as e:
        print(f"[ERROR] Import failed: {e}")
        sys.exit(1)

    from generate_daily_images import generate_image_once

    # Launch browser
    print("[BROWSER] Launching Playwright browser...")
    pw = sync_playwright().start()
    browser, page = create_gemini_session(pw, headless=False)

    results = []
    for panel in panels:
        num = panel["panel"]
        title = panel["title"]
        prompt = panel["prompt"]
        output_path = output_dir / f"panel-{num}-{title.lower().replace(' ', '-').replace(chr(39), '')}.png"

        print(f"\n  [Panel {num}/{len(panels)}] {title}")
        print(f"    Prompt: {prompt[:100]}...")
        print(f"    Output: {output_path.name}")

        success = generate_image_once(page, prompt, output_path)

        if success:
            print(f"    [OK] Panel {num} generated successfully")
            results.append({"panel": num, "title": title, "path": str(output_path), "status": "ok"})
        else:
            print(f"    [FAIL] Panel {num} failed")
            results.append({"panel": num, "title": title, "path": str(output_path), "status": "failed"})

        time.sleep(2)

    # Cleanup
    try:
        browser.close()
    except Exception:
        pass
    try:
        pw.stop()
    except Exception:
        pass

    # Summary
    ok = sum(1 for r in results if r["status"] == "ok")
    print(f"\n{'='*60}")
    print(f"  DONE: {ok}/{len(panels)} panels generated")
    for r in results:
        icon = "OK" if r["status"] == "ok" else "FAIL"
        print(f"    [{icon}] Panel {r['panel']}: {r['title']}")
    print(f"{'='*60}\n")

    # Save results
    with open(output_dir / "results.json", "w") as f:
        json.dump(results, f, indent=2)

if __name__ == "__main__":
    main()
