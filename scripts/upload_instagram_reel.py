#!/usr/bin/env python3
"""
Upload Gita reel to Instagram via Meta Graph API with scheduling.

Uploads video, sets caption from instagram-captions.md, and optionally
schedules publication.

Usage:
    python scripts/upload_instagram_reel.py              # schedule at 6:00 AM IST
    python scripts/upload_instagram_reel.py --now        # publish immediately
    python scripts/upload_instagram_reel.py --time 07:00 # custom IST time
    python scripts/upload_instagram_reel.py --version 2  # use v2 instead of v1
    python scripts/upload_instagram_reel.py --video path/to.mp4
    python scripts/upload_instagram_reel.py --dry-run    # parse caption only

Setup:
    1. Convert your Instagram to a Business or Creator account
    2. Connect it to a Facebook Page
    3. Create a Meta App at developers.facebook.com
       - Add "Instagram Graph API" product
       - Add permissions: instagram_content_publish, instagram_basic, pages_read_engagement
    4. Generate a long-lived Page Access Token:
       a. Get short-lived user token from Graph API Explorer
       b. Exchange for long-lived token:
          GET /oauth/access_token?grant_type=fb_exchange_token
            &client_id={app-id}&client_secret={app-secret}
            &fb_exchange_token={short-lived-token}
       c. Get page token:
          GET /me/accounts?access_token={long-lived-user-token}
       d. Page tokens from long-lived user tokens don't expire
    5. Save credentials to scripts/data/instagram_credentials.json:
       {
         "access_token": "your-page-access-token",
         "instagram_account_id": "your-ig-business-account-id"
       }

    To find your Instagram Business Account ID:
       GET /me/accounts?fields=instagram_business_account&access_token={token}

Requires:
    pip install requests
"""

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
CREDS_FILE = DATA_DIR / "instagram_credentials.json"

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"
IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_PUBLISH_HOUR = 6
DEFAULT_PUBLISH_MINUTE = 0

# Container status polling
POLL_INTERVAL = 10  # seconds
POLL_TIMEOUT = 300  # 5 minutes max wait

sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None


def load_credentials() -> dict:
    """Load Meta API credentials."""
    if not CREDS_FILE.exists():
        print(f"[ERROR] {CREDS_FILE} not found.", file=sys.stderr)
        print("  See script docstring for setup instructions.", file=sys.stderr)
        sys.exit(1)

    creds = json.loads(CREDS_FILE.read_text())
    required = ["access_token", "instagram_account_id"]
    for key in required:
        if key not in creds or not creds[key]:
            print(f"[ERROR] Missing '{key}' in {CREDS_FILE}", file=sys.stderr)
            sys.exit(1)

    return creds


def parse_instagram_caption(caption_path: Path, version: int = 1) -> str:
    """Extract the caption for a specific version from instagram-captions.md."""
    content = caption_path.read_text()

    # Split by version headers (## Version 1, ## Version 2, etc.)
    pattern = rf"## Version {version}\b"
    match = re.search(pattern, content, re.IGNORECASE)
    if not match:
        # Fallback: try "## V1", "### Version 1", etc.
        pattern = rf"##+ (?:Version |V){version}\b"
        match = re.search(pattern, content, re.IGNORECASE)

    if not match:
        print(f"  [WARN] Could not find Version {version} header, using full content")
        # Fallback: grab everything up to first "##" after first line
        lines = content.strip().split("\n")
        return "\n".join(lines[:20]).strip()

    start = match.end()

    # Find the next version header or end of file
    next_match = re.search(r"\n## ", content[start:])
    if next_match:
        section = content[start:start + next_match.start()]
    else:
        section = content[start:]

    # Extract caption text (skip metadata lines, extract the actual caption)
    lines = section.strip().split("\n")
    caption_lines = []
    in_caption = False

    for line in lines:
        stripped = line.strip()
        # Skip metadata labels
        if stripped.startswith("**Caption") or stripped.startswith("**Instagram"):
            in_caption = True
            continue
        if stripped.startswith("**Pinned") or stripped.startswith("**CTA"):
            continue
        if stripped.startswith("**TikTok") or stripped.startswith("**YouTube"):
            break  # Stop at other platform sections
        if stripped.startswith("**Alt"):
            break
        if stripped.startswith("---"):
            break
        if in_caption or (not stripped.startswith("**") and stripped):
            in_caption = True
            caption_lines.append(line)

    caption = "\n".join(caption_lines).strip()

    # If extraction failed, just use the raw section
    if not caption or len(caption) < 20:
        caption = section.strip()
        # Trim to Instagram's 2200 char limit
        if len(caption) > 2200:
            caption = caption[:2197] + "..."

    return caption


def compute_publish_timestamp(hour: int = DEFAULT_PUBLISH_HOUR,
                              minute: int = DEFAULT_PUBLISH_MINUTE) -> int:
    """Compute the next publish time as a Unix timestamp."""
    now_ist = datetime.now(IST)
    target_ist = now_ist.replace(hour=hour, minute=minute, second=0, microsecond=0)

    if target_ist <= now_ist:
        target_ist += timedelta(days=1)

    return int(target_ist.timestamp())


def upload_video_to_hosting(video_path: str, creds: dict) -> str:
    """
    Upload video and get a public URL for Meta API.

    Meta Graph API requires the video to be at a publicly accessible URL.
    This function uploads to Meta's own video hosting via resumable upload.
    """
    ig_id = creds["instagram_account_id"]
    token = creds["access_token"]

    # Step 1: Initialize resumable upload
    init_url = f"{GRAPH_API_BASE}/{ig_id}/media"
    file_size = Path(video_path).stat().st_size

    init_resp = requests.post(init_url, params={
        "access_token": token,
        "media_type": "REELS",
        "upload_type": "resumable",
        "file_size": file_size,
    })

    if init_resp.status_code != 200:
        raise Exception(f"Upload init failed: {init_resp.status_code} {init_resp.text}")

    upload_url = init_resp.headers.get("x-ig-resumable-upload-url")
    container_id = init_resp.json().get("id")

    if not upload_url:
        raise Exception(f"No upload URL in response. Response: {init_resp.text}")

    # Step 2: Upload the video file
    print(f"  Uploading video ({file_size / 1024 / 1024:.1f} MB)...")

    with open(video_path, "rb") as f:
        upload_resp = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(file_size),
                "Content-Type": "video/mp4",
            },
            data=f,
        )

    if upload_resp.status_code != 200:
        raise Exception(f"Upload failed: {upload_resp.status_code} {upload_resp.text}")

    print(f"  Upload complete.")
    return container_id


def create_reel_container(creds: dict, video_url: str = None, caption: str = "",
                          publish_at: int = None) -> str:
    """Create a media container for the reel (URL-based upload)."""
    ig_id = creds["instagram_account_id"]
    token = creds["access_token"]

    params = {
        "access_token": token,
        "media_type": "REELS",
        "caption": caption,
    }

    if video_url:
        params["video_url"] = video_url

    if publish_at:
        params["scheduled_publish_time"] = publish_at

    resp = requests.post(f"{GRAPH_API_BASE}/{ig_id}/media", params=params)

    if resp.status_code != 200:
        raise Exception(f"Container creation failed: {resp.status_code} {resp.text}")

    container_id = resp.json().get("id")
    print(f"  Container created: {container_id}")
    return container_id


def wait_for_container(creds: dict, container_id: str) -> bool:
    """Poll container status until ready or failed."""
    token = creds["access_token"]
    start = time.time()

    while time.time() - start < POLL_TIMEOUT:
        resp = requests.get(
            f"{GRAPH_API_BASE}/{container_id}",
            params={"access_token": token, "fields": "status_code,status"},
        )

        if resp.status_code != 200:
            print(f"  [WARN] Status check failed: {resp.text}")
            time.sleep(POLL_INTERVAL)
            continue

        data = resp.json()
        status = data.get("status_code", "UNKNOWN")
        elapsed = int(time.time() - start)

        if status == "FINISHED":
            print(f"  Container ready ({elapsed}s)")
            return True
        elif status == "ERROR":
            error_msg = data.get("status", "Unknown error")
            print(f"  [ERROR] Container failed: {error_msg}")
            return False
        elif status == "IN_PROGRESS":
            if elapsed % 30 == 0 and elapsed > 0:
                print(f"  Processing... ({elapsed}s)")
        else:
            print(f"  Status: {status} ({elapsed}s)")

        time.sleep(POLL_INTERVAL)

    print(f"  [ERROR] Container timed out after {POLL_TIMEOUT}s")
    return False


def publish_container(creds: dict, container_id: str) -> dict:
    """Publish the media container."""
    ig_id = creds["instagram_account_id"]
    token = creds["access_token"]

    resp = requests.post(
        f"{GRAPH_API_BASE}/{ig_id}/media_publish",
        params={"access_token": token, "creation_id": container_id},
    )

    if resp.status_code != 200:
        raise Exception(f"Publish failed: {resp.status_code} {resp.text}")

    media_id = resp.json().get("id")
    print(f"  Published! Media ID: {media_id}")

    # Fetch permalink
    permalink_resp = requests.get(
        f"{GRAPH_API_BASE}/{media_id}",
        params={"access_token": token, "fields": "permalink,timestamp"},
    )
    permalink = ""
    if permalink_resp.status_code == 200:
        permalink = permalink_resp.json().get("permalink", "")

    return {"media_id": media_id, "permalink": permalink}


def _require_certificate_for(video_path):
    """Refuse to upload a reel whose angle directory lacks a valid QA certificate."""
    import sys as _sys
    from pathlib import Path as _P
    _sys.path.insert(0, str(_P(__file__).resolve().parent))
    from fidelity import verify_certificate, enforcing
    adir = _P(video_path).resolve().parent
    if not (adir / "gita_verse.json").exists():
        print("[CERT] legacy layout (no angle JSON next to video): certificate check skipped", file=_sys.stderr)
        return True
    ok, msg = verify_certificate(adir)
    print(f"[CERT {'OK' if ok else 'FAIL'}] {adir.name}: {msg}")
    if ok or not enforcing():
        return True
    print("[ERROR] Upload refused: QA certificate missing or stale. Run qa_content.py and re-render.", file=_sys.stderr)
    return False


def main():
    parser = argparse.ArgumentParser(description="Upload Gita reel to Instagram")
    parser.add_argument("--now", action="store_true", help="Publish immediately")
    parser.add_argument("--time", help="Custom publish time in IST (HH:MM)")
    parser.add_argument("--version", type=int, default=1, help="Caption version (1-6)")
    parser.add_argument("--video", help="Override video file path")
    parser.add_argument("--video-url", help="Public video URL (skip local upload)")
    parser.add_argument("--dry-run", action="store_true", help="Parse caption only")
    args = parser.parse_args()

    # Load verse props
    with open(LATEST_JSON) as f:
        props = json.load(f)

    today_str = date.today().strftime("%Y-%m-%d")
    today_dir = OUTPUT_DIR / today_str

    # Find video
    if args.video:
        video_path = args.video
    else:
        # Try versioned file first, then default
        candidates = [
            today_dir / f"gita-english-ai-v{args.version}-with-audio.mp4",
            today_dir / f"gita-english-ai-v{args.version}.mp4",
            today_dir / "gita-english-ai-with-audio.mp4",
            today_dir / "gita-english-ai.mp4",
        ]
        video_path = None
        for c in candidates:
            if c.exists():
                video_path = str(c)
                break

    if not video_path and not args.dry_run and not args.video_url:
        print(f"[ERROR] No video found in {today_dir}", file=sys.stderr)
        sys.exit(1)
    if video_path and not args.dry_run and not _require_certificate_for(video_path):
        sys.exit(1)

    # Parse caption
    caption_path = today_dir / "instagram-captions.md"
    if not caption_path.exists():
        print(f"[ERROR] {caption_path} not found.", file=sys.stderr)
        sys.exit(1)

    caption = parse_instagram_caption(caption_path, args.version)

    print(f"[UPLOAD] BG {props['chapter']}.{props['verse']} (v{args.version})")
    print(f"  Video: {video_path or args.video_url or 'N/A'}")
    print(f"  Caption length: {len(caption)} chars")
    print(f"  Caption preview: {caption[:150]}...")

    # Compute schedule
    publish_at = None
    if args.now:
        print(f"  Publishing: immediately")
    elif args.time:
        h, m = map(int, args.time.split(":"))
        publish_at = compute_publish_timestamp(h, m)
        target_ist = datetime.fromtimestamp(publish_at, IST)
        print(f"  Scheduled: {target_ist.strftime('%H:%M IST %Y-%m-%d')}")
    else:
        publish_at = compute_publish_timestamp()
        target_ist = datetime.fromtimestamp(publish_at, IST)
        print(f"  Scheduled: {target_ist.strftime('%H:%M IST %Y-%m-%d')}")

    if args.dry_run:
        print(f"\n  [DRY RUN] Would upload with above settings.")
        print(f"\n  Full caption:\n{'='*50}")
        print(caption)
        print(f"{'='*50}")
        return

    # Load credentials and upload
    creds = load_credentials()

    if args.video_url:
        # URL-based upload
        container_id = create_reel_container(
            creds, video_url=args.video_url, caption=caption, publish_at=publish_at
        )
    else:
        # Resumable upload (local file)
        container_id = upload_video_to_hosting(video_path, creds)

        # Update container with caption
        token = creds["access_token"]
        update_params = {"access_token": token, "caption": caption}
        if publish_at:
            update_params["scheduled_publish_time"] = publish_at

        resp = requests.post(
            f"{GRAPH_API_BASE}/{container_id}",
            params=update_params,
        )
        if resp.status_code != 200:
            print(f"  [WARN] Caption update: {resp.text}")

    # Wait for processing
    print(f"  Waiting for Instagram to process video...")
    if not wait_for_container(creds, container_id):
        print("[ERROR] Video processing failed.", file=sys.stderr)
        sys.exit(1)

    # Publish (skip if scheduled, Meta handles it)
    if publish_at and not args.now:
        result = {"media_id": container_id, "permalink": "(scheduled)", "scheduled": True}
        print(f"  Scheduled for publishing. Container: {container_id}")
    else:
        result = publish_container(creds, container_id)

    # Write metadata
    meta_path = today_dir / "instagram-upload-meta.json"
    result["date"] = today_str
    result["chapter"] = props["chapter"]
    result["verse"] = props["verse"]
    result["version"] = args.version
    result["caption_length"] = len(caption)
    with open(meta_path, "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"  Metadata: {meta_path}")
    if result.get("permalink"):
        print(f"  URL: {result['permalink']}")

    print(f"\n[DONE] Instagram upload complete.")


if __name__ == "__main__":
    main()
