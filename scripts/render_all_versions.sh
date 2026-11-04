#!/bin/bash

# Render All Versions - Gita IRL
# Generates reel videos + story images + teaser stories + covers for selected angles
#
# New layout: output/{chapter}/{verse}/{angle}/
# Legacy compat: output/YYYY-MM-DD/gita_verse_v{N}.json

set -e  # Exit on error

REMOTION_DIR="remotion-template"
PLATFORM="instagram"  # default platform
SKIP_CAROUSEL=true  # skip carousel rendering by default; use --with-carousel to enable
ANGLES=""  # comma-separated angle slugs
CHAPTER=""
VERSE=""

# Legacy compat
DATE=${DATE:-$(date +%Y-%m-%d)}
VERSIONS=""

# Helper: ensure flag has a value
require_arg() {
  if [[ $# -lt 2 || "$2" == --* ]]; then
    echo "Error: $1 requires a value"; exit 1
  fi
}

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --chapter)
            require_arg "$@"
            CHAPTER="$2"
            shift 2
            ;;
        --verse)
            require_arg "$@"
            VERSE="$2"
            shift 2
            ;;
        --angles)
            require_arg "$@"
            ANGLES="$2"
            shift 2
            ;;
        --versions)
            require_arg "$@"
            VERSIONS="$2"
            shift 2
            ;;
        --date)
            require_arg "$@"
            DATE="$2"
            shift 2
            ;;
        --platform)
            require_arg "$@"
            PLATFORM="$2"
            shift 2
            ;;
        --skip-carousel)
            SKIP_CAROUSEL=true
            shift
            ;;
        --with-carousel)
            SKIP_CAROUSEL=false
            shift
            ;;
        instagram|youtube|tiktok|both|all)
            PLATFORM="$1"
            shift
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: $0 [--chapter N --verse N] [--angles a,b,c] [--platform instagram|youtube|tiktok|both|all] [--with-carousel]"
            echo "  Legacy: $0 [--versions v1,v5] [--date YYYY-MM-DD]"
            exit 1
            ;;
    esac
done

# Auto-detect chapter/verse from latest_gita_verse.json if not specified
if [ -z "$CHAPTER" ] || [ -z "$VERSE" ]; then
  LATEST="${GITA_OUTPUT_DIR:-output}/latest_gita_verse.json"
  if [ -f "$LATEST" ]; then
    CHAPTER=$(python3 -c "import json; d=json.load(open('$LATEST')); print(d['chapter'])" 2>/dev/null || echo "")
    VERSE=$(python3 -c "import json; d=json.load(open('$LATEST')); print(d['verse'])" 2>/dev/null || echo "")
  fi
fi

# Determine output directory (GITA_OUTPUT_DIR may redirect the output tree; absolute or relative)
OUTPUT_ROOT="${GITA_OUTPUT_DIR:-output}"
if [ -n "$CHAPTER" ] && [ -n "$VERSE" ]; then
  OUTPUT_DIR="$OUTPUT_ROOT/$CHAPTER/$VERSE"
  USE_ANGLES=true
  echo "Using verse-based layout: $OUTPUT_DIR"
else
  OUTPUT_DIR="$OUTPUT_ROOT/$DATE"
  USE_ANGLES=false
  echo "Using legacy date-based layout: $OUTPUT_DIR"
fi
# Path of the output dir as seen from the remotion-template directory
case "$OUTPUT_DIR" in
  /*) OUT_FROM_REMOTION="$OUTPUT_DIR" ;;
  *)  OUT_FROM_REMOTION="../$OUTPUT_DIR" ;;
esac

# Check if output directory exists
if [ ! -d "$OUTPUT_DIR" ]; then
  echo "Error: $OUTPUT_DIR does not exist"
  echo "   Run /daily-verse first to generate verse data"
  exit 1
fi

# Determine what to render
if [ "$USE_ANGLES" = "true" ]; then
  # New layout: angle subdirectories
  if [ -n "$ANGLES" ]; then
    IFS=',' read -ra ANGLE_ARRAY <<< "$ANGLES"
  else
    # Auto-detect angle directories containing gita_verse.json
    ANGLE_ARRAY=()
    for d in "$OUTPUT_DIR"/*/; do
      [ -f "${d}gita_verse.json" ] && ANGLE_ARRAY+=("$(basename "$d")")
    done
    if [ ${#ANGLE_ARRAY[@]} -eq 0 ]; then
      echo "Error: No angle directories with gita_verse.json found in $OUTPUT_DIR"
      exit 1
    fi
    echo "Auto-detected angles: ${ANGLE_ARRAY[*]}"
  fi

  # Verify each angle directory exists AND carries a valid QA certificate.
  # The certificate hashes the exact on-screen text; any edit after QA aborts the render.
  CERT_FAILED=0
  for angle in "${ANGLE_ARRAY[@]}"; do
    if [ ! -f "$OUTPUT_DIR/$angle/gita_verse.json" ]; then
      echo "Error: $OUTPUT_DIR/$angle/gita_verse.json not found"
      exit 1
    fi
    if ! python3 scripts/verify_certificate.py --dir "$OUTPUT_DIR/$angle"; then
      CERT_FAILED=1
    fi
  done
  if [ "$CERT_FAILED" = "1" ]; then
    echo "Error: one or more angles failed certificate verification. Run: python3 scripts/qa_content.py --chapter $CHAPTER --verse $VERSE"
    exit 1
  fi
else
  # Legacy: version-numbered files
  if [ -n "$VERSIONS" ]; then
    IFS=',' read -ra VERSION_ARRAY <<< "$VERSIONS"
    for i in "${!VERSION_ARRAY[@]}"; do
      VERSION_ARRAY[$i]=${VERSION_ARRAY[$i]#v}
    done
  elif [ -f "$OUTPUT_DIR/text-variants.json" ]; then
    VERSION_ARRAY=($(python3 -c "
import json
with open('$OUTPUT_DIR/text-variants.json') as f:
    data = json.load(f)
print(' '.join([v['id'].replace('v','') for v in data['variants']]))
" 2>/dev/null || echo "1 2 3 4 5 6"))
    echo "Auto-detected versions from text-variants.json"
  else
    VERSION_ARRAY=()
    for i in {1..6}; do
      [ -f "$OUTPUT_DIR/gita_verse_v$i.json" ] && VERSION_ARRAY+=($i)
    done
    if [ ${#VERSION_ARRAY[@]} -eq 0 ]; then
      echo "Error: No version JSON files found in $OUTPUT_DIR"
      exit 1
    fi
  fi

  # Verify each version JSON exists
  for i in "${VERSION_ARRAY[@]}"; do
    if [ ! -f "$OUTPUT_DIR/gita_verse_v$i.json" ]; then
      echo "Error: $OUTPUT_DIR/gita_verse_v$i.json not found"
      exit 1
    fi
  done
fi

# Normalize platform flags
if [ "$PLATFORM" = "all" ]; then
  PLATFORM_INSTAGRAM=true; PLATFORM_YOUTUBE=true; PLATFORM_TIKTOK=true
elif [ "$PLATFORM" = "both" ]; then
  PLATFORM_INSTAGRAM=true; PLATFORM_YOUTUBE=true; PLATFORM_TIKTOK=false
elif [ "$PLATFORM" = "tiktok" ]; then
  PLATFORM_INSTAGRAM=false; PLATFORM_YOUTUBE=false; PLATFORM_TIKTOK=true
elif [ "$PLATFORM" = "youtube" ]; then
  PLATFORM_INSTAGRAM=false; PLATFORM_YOUTUBE=true; PLATFORM_TIKTOK=false
else
  PLATFORM_INSTAGRAM=true; PLATFORM_YOUTUBE=false; PLATFORM_TIKTOK=false
fi

if [ "$USE_ANGLES" = "true" ]; then
  ITEM_COUNT=${#ANGLE_ARRAY[@]}
  ITEM_DESC="angles"
  ITEM_LIST="${ANGLE_ARRAY[*]}"
else
  ITEM_COUNT=${#VERSION_ARRAY[@]}
  ITEM_DESC="versions"
  ITEM_LIST="${VERSION_ARRAY[*]}"
fi

echo ""
echo "Rendering $ITEM_COUNT $ITEM_DESC: $ITEM_LIST"
echo "   Platform: $PLATFORM"
echo ""

cd "$REMOTION_DIR" || exit 1

# Create persistent log directory
LOG_DIR="$OUT_FROM_REMOTION/logs"
mkdir -p "$LOG_DIR"

# Explicit PID array
PIDS=()

echo ""
echo "Rendering all assets in true parallel ($ITEM_COUNT $ITEM_DESC)..."
echo "  Assets per item: reel + story + teaser + cover"
echo ""

if [ "$USE_ANGLES" = "true" ]; then
  # ── New layout: render from angle subdirectories ──────────────────────────
  for angle in "${ANGLE_ARRAY[@]}"; do
    echo "  Starting $angle (4 assets)..."
    PROPS_PATH="$OUT_FROM_REMOTION/$angle/gita_verse.json"
    ASSET_DIR="$OUT_FROM_REMOTION/$angle"

    # Reel video
    npx remotion render \
      src/index.ts GitaVerseDaily \
      --props="$PROPS_PATH" \
      --codec=h264 \
      --muted \
      --output="$ASSET_DIR/gita-irl-final.mp4" \
      > "$LOG_DIR/render-reel-$angle.log" 2>&1 &
    PIDS+=($!)

    # Story image
    npx remotion still \
      src/index.ts InstagramStory \
      --props="$PROPS_PATH" \
      --output="$ASSET_DIR/gita-story.png" \
      > "$LOG_DIR/render-story-$angle.log" 2>&1 &
    PIDS+=($!)

    # Teaser story
    npx remotion still \
      src/index.ts InstagramStoryTeaser \
      --props="$PROPS_PATH" \
      --output="$ASSET_DIR/gita-story-teaser.png" \
      > "$LOG_DIR/render-story-teaser-$angle.log" 2>&1 &
    PIDS+=($!)

    # Cover image
    npx remotion still \
      src/index.ts GitaVerseCover \
      --props="$PROPS_PATH" \
      --output="$ASSET_DIR/cover.png" \
      > "$LOG_DIR/render-cover-$angle.log" 2>&1 &
    PIDS+=($!)
  done
else
  # ── Legacy layout: render from version-numbered files ────────────────────
  for i in "${VERSION_ARRAY[@]}"; do
    echo "  Starting v$i (4 assets)..."

    npx remotion render \
      src/index.ts GitaVerseDaily \
      --props="$OUT_FROM_REMOTION/gita_verse_v$i.json" \
      --codec=h264 \
      --muted \
      --output="$OUT_FROM_REMOTION/gita-irl-v$i-final.mp4" \
      > "$LOG_DIR/render-reel-v$i.log" 2>&1 &
    PIDS+=($!)

    npx remotion still \
      src/index.ts InstagramStory \
      --props="$OUT_FROM_REMOTION/gita_verse_v$i.json" \
      --output="$OUT_FROM_REMOTION/gita-story-v$i.png" \
      > "$LOG_DIR/render-story-v$i.log" 2>&1 &
    PIDS+=($!)

    npx remotion still \
      src/index.ts InstagramStoryTeaser \
      --props="$OUT_FROM_REMOTION/gita_verse_v$i.json" \
      --output="$OUT_FROM_REMOTION/gita-story-teaser-v$i.png" \
      > "$LOG_DIR/render-story-teaser-v$i.log" 2>&1 &
    PIDS+=($!)

    npx remotion still \
      src/index.ts GitaVerseCover \
      --props="$OUT_FROM_REMOTION/gita_verse_v$i.json" \
      --output="$OUT_FROM_REMOTION/cover-v$i.png" \
      > "$LOG_DIR/render-cover-v$i.log" 2>&1 &
    PIDS+=($!)
  done
fi

# Carousel rendering (optional)
if [ "$SKIP_CAROUSEL" = "true" ]; then
  echo ""
  echo "Skipping carousel rendering (--skip-carousel flag)"
elif grep -q "CarouselSlide" src/index.ts 2>/dev/null; then
  echo ""
  echo "Rendering carousel slides (1080x1350, in parallel)..."

  SLIDE_NAMES=("hook" "english" "dailyLife" "applyToday" "CTA")

  if [ "$USE_ANGLES" = "true" ]; then
    for angle in "${ANGLE_ARRAY[@]}"; do
      for s in {1..5}; do
        SLIDE_INDEX=$((s - 1))
        npx remotion still \
          src/index.ts CarouselSlide \
          --props="$OUT_FROM_REMOTION/$angle/gita_verse.json" \
          --image-sequence \
          --frame="$SLIDE_INDEX" \
          --width=1080 \
          --height=1350 \
          --output="$OUT_FROM_REMOTION/$angle/carousel-slide-$s.png" \
          > "$LOG_DIR/render-carousel-$angle-s$s.log" 2>&1 &
        PIDS+=($!)
      done
    done
  else
    for i in "${VERSION_ARRAY[@]}"; do
      for s in {1..5}; do
        SLIDE_INDEX=$((s - 1))
        npx remotion still \
          src/index.ts CarouselSlide \
          --props="$OUT_FROM_REMOTION/gita_verse_v$i.json" \
          --image-sequence \
          --frame="$SLIDE_INDEX" \
          --width=1080 \
          --height=1350 \
          --output="$OUT_FROM_REMOTION/carousel-v$i-slide-$s.png" \
          > "$LOG_DIR/render-carousel-v$i-s$s.log" 2>&1 &
        PIDS+=($!)
      done
    done
  fi
fi

echo ""
echo "Waiting for all renders to complete..."

# Wait for all tracked PIDs and check each exit code
FAIL_COUNT=0
for pid in "${PIDS[@]}"; do
  if ! wait "$pid"; then
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
done

echo ""
if [ "$FAIL_COUNT" -gt 0 ]; then
  echo "WARNING: $FAIL_COUNT render(s) failed. Check $LOG_DIR/render-*.log for details."
else
  echo "All renders complete!"
fi
echo ""

# Show results
echo "Output files:"
echo ""

if [ "$USE_ANGLES" = "true" ]; then
  for angle in "${ANGLE_ARRAY[@]}"; do
    echo "  $angle/:"
    ls -lh ../$OUTPUT_DIR/$angle/gita-irl-final.mp4 2>/dev/null | awk '{printf "    %-40s %s\n", $9, $5}'
    ls -lh ../$OUTPUT_DIR/$angle/gita-story.png 2>/dev/null | awk '{printf "    %-40s %s\n", $9, $5}'
    ls -lh ../$OUTPUT_DIR/$angle/gita-story-teaser.png 2>/dev/null | awk '{printf "    %-40s %s\n", $9, $5}'
    ls -lh ../$OUTPUT_DIR/$angle/cover.png 2>/dev/null | awk '{printf "    %-40s %s\n", $9, $5}'
    echo ""
  done
else
  echo "Reels:"
  ls -lh ../$OUTPUT_DIR/gita-irl-v*-final.mp4 2>/dev/null | awk '{printf "  %-40s %s\n", $9, $5}'
  echo ""
  echo "Stories:"
  ls -lh ../$OUTPUT_DIR/gita-story-v*.png 2>/dev/null | awk '{printf "  %-40s %s\n", $9, $5}'
  echo ""
  echo "Covers:"
  ls -lh ../$OUTPUT_DIR/cover-v*.png 2>/dev/null | awk '{printf "  %-40s %s\n", $9, $5}'
fi

# YouTube audio attachment
if [ "$PLATFORM_YOUTUBE" = "true" ]; then
  echo ""
  echo "Attaching audio for YouTube..."
  cd ..
  if [ "$USE_ANGLES" = "true" ]; then
    for angle in "${ANGLE_ARRAY[@]}"; do
      AUDIO_FILE="$OUTPUT_DIR/music.mp4"
      if [ -f "$AUDIO_FILE" ]; then
        python3 scripts/attach_gita_audio.py \
          --audio-file "$AUDIO_FILE" \
          --video "$OUTPUT_DIR/$angle/gita-irl-final.mp4" \
          --output "$OUTPUT_DIR/$angle/gita-irl-youtube.mp4" \
          > "$OUTPUT_DIR/logs/attach-audio-$angle.log" 2>&1 || echo "  Warning: audio failed for $angle"
      else
        echo "  No music file found — skipping audio"
        break
      fi
    done
  else
    for i in "${VERSION_ARRAY[@]}"; do
      AUDIO_FILE="$OUTPUT_DIR/music.mp4"
      if [ -f "$AUDIO_FILE" ]; then
        python3 scripts/attach_gita_audio.py \
          --audio-file "$AUDIO_FILE" \
          --video "$OUTPUT_DIR/gita-irl-v$i-final.mp4" \
          --output "$OUTPUT_DIR/gita-irl-v$i-youtube.mp4" \
          > "$OUTPUT_DIR/logs/attach-audio-v$i.log" 2>&1 || echo "  Warning: audio failed for v$i"
      else
        echo "  No music file found — skipping audio"
        break
      fi
    done
  fi
  cd "$REMOTION_DIR"
fi

echo ""
echo "Ready to post!"
echo ""
echo "Next steps:"
echo "  1. Run QA: python3 scripts/qa_render.py"
echo "  2. Review variants-review.md to pick your favorite(s)"
echo ""

# `set -e` does not cover background jobs: a failed render used to print a WARNING and exit 0, and the
# orchestrator recorded the step as PASS. Fail loudly instead.
if [ "$FAIL_COUNT" -gt 0 ]; then
  echo "ERROR: $FAIL_COUNT render(s) failed." >&2
  exit 1
fi
