# Render Gita Verse Video

Render the final videos from generated images. Used after `/daily-verse` completes content + image generation, or for re-rendering specific angles.

**Automated alternative:** `bash scripts/render_all_versions.sh` renders all angles (reels + stories + teasers + covers) in one command. Use the steps below for manual control or single-angle renders.

## Step 1: Verify images exist

Check `output/{chapter}/{verse}/{angle}/images/` for generated images. Read `output/{chapter}/{verse}/image-prompts-{angle}.json` to get expected filenames.

List files and match to the expected image set. If any are missing, stop and tell the user.

**Note:** `generate_daily_images.py` handles watermark detection/retry and library fallback automatically. Manual watermark removal is no longer needed in the normal flow.

## Step 2: Verify angle JSONs

```bash
# Verify angle gita_verse.json files exist
ls output/{chapter}/{verse}/*/gita_verse.json
```

## Step 3: Render all angles

```bash
bash scripts/render_all_versions.sh
```

This renders all angles in parallel: reels + stories + teasers + covers per angle.

For a single angle only:
```bash
cd remotion-template && npx remotion render src/index.ts GitaVerseDaily --props="../output/{chapter}/{verse}/{angle}/gita_verse.json" --codec=h264 --output="../output/{chapter}/{verse}/{angle}/gita-irl-final.mp4"
```

## Step 4: QA renders

```bash
python3 scripts/qa_render.py --fix --thumbnails
```

Checks all assets (reels + stories + teasers + covers + JSONs): file sizes, duration, resolution, cross-angle diversity. Auto-fixes missing/broken assets.

## Step 4b: Final Cut Review (holistic content review)

```bash
python3 scripts/final_cut_review.py
```

Post-render holistic review that evaluates the reel as a viewer, not a technician. Extracts key frames (hook, mid, end) from each rendered video and reviews through 3 perspectives:

| Perspective | Weight | What it checks |
|------------|--------|----------------|
| **Viewer Proxy** | 40% | Would I stop scrolling? Watch to the end? Save or share? |
| **Text Readability** | 30% | Can I read hook text instantly? Body text legible on background? |
| **Arc Coherence** | 30% | Does hook->teach->apply feel like one story? Visual progression? |

Angles scoring below 5/10 are flagged as KILL. Use `--kill-threshold 4` to lower the bar.

Review the report at `output/{chapter}/{verse}/final-cut-review.json`.

## Step 5: Log performance

Once the user confirms which angle they're posting:

```bash
python3 scripts/log_performance.py --quick --chapter {chapter} --verse {verse} --angle {angle}
```

Remind user to update engagement metrics in 24-48h:
```bash
python3 scripts/log_performance.py --update --views N --likes N --saves N --shares N --comments N --retention-3s N --retention-half N --retention-full N --drop-off-slide SLIDE_TYPE
```

## Step 6: Report

Tell the user:
- Render count and paths (reels, stories, teasers, covers)
- QA status (pass/fail per asset)
- Final cut review ratings per angle (from `final-cut-review.json`)
- Captions are in each angle's `gita_verse.json` under `instagram.caption`
- Pre-post check: `python3 scripts/pre_post_check.py --angle {angle}`
- Any issues or QA notes

After posting + getting engagement data (24-48h), remind user to run:
```bash
python3 scripts/log_performance.py --update --views N --likes N --saves N --shares N --comments N
python3 scripts/calibrate_panel.py   # correlate panel scores with actual performance
```
