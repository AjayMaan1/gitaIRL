#!/usr/bin/env python3
from __future__ import annotations
"""
Upload Gita reel to YouTube Shorts with scheduling.

Parses title, description, and tags from caption-youtube.txt,
uploads via YouTube Data API v3, and schedules publication.

Usage:
    python scripts/upload_youtube_short.py              # schedule at 6:00 AM IST
    python scripts/upload_youtube_short.py --now        # publish immediately
    python scripts/upload_youtube_short.py --time 07:00 # custom IST time
    python scripts/upload_youtube_short.py --video path/to.mp4

Requires:
    pip install google-api-python-client google-auth-oauthlib

Setup:
    1. Create a Google Cloud project with YouTube Data API v3 enabled
    2. Create OAuth 2.0 credentials (Desktop app type)
    3. Download client_secrets.json to scripts/data/client_secrets.json
    4. First run will open browser for OAuth consent
"""

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
CLIENT_SECRETS = DATA_DIR / "client_secrets.json"
TOKEN_FILE = DATA_DIR / "youtube_token.json"

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_PUBLISH_HOUR = 6  # 6:00 AM IST
DEFAULT_PUBLISH_MINUTE = 0

PLAYLIST_TITLE = "Bhagavad Gita Explained"


def get_authenticated_service():
    """Build an authenticated YouTube API service."""
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        print("[ERROR] Missing dependencies. Run:", file=sys.stderr)
        print("  pip install google-api-python-client google-auth-oauthlib", file=sys.stderr)
        sys.exit(1)

    scopes = ["https://www.googleapis.com/auth/youtube.upload",
              "https://www.googleapis.com/auth/youtube"]

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), scopes)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRETS.exists():
                print(f"[ERROR] {CLIENT_SECRETS} not found.", file=sys.stderr)
                print("  Download OAuth credentials from Google Cloud Console.", file=sys.stderr)
                sys.exit(1)
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS), scopes)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return build("youtube", "v3", credentials=creds)


def parse_caption_file(caption_path: str) -> dict:
    """Parse caption-youtube.txt into title, description, tags, chapters."""
    with open(caption_path) as f:
        content = f.read()

    sections = {}
    current_section = None
    current_lines = []

    for line in content.split("\n"):
        if line.strip() == "---":
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = None
            current_lines = []
            continue

        if line.startswith("TITLE:"):
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = "title"
            remainder = line[len("TITLE:"):].strip()
            current_lines = [remainder] if remainder else []
        elif line.startswith("DESCRIPTION:"):
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = "description"
            remainder = line[len("DESCRIPTION:"):].strip()
            current_lines = [remainder] if remainder else []
        elif line.startswith("PLAYLIST:"):
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = "playlist"
            remainder = line[len("PLAYLIST:"):].strip()
            current_lines = [remainder] if remainder else []
        elif line.startswith("TAGS:"):
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = "tags"
            remainder = line[len("TAGS:"):].strip()
            current_lines = [remainder] if remainder else []
        elif line.startswith("CHAPTERS"):
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = "chapters"
            current_lines = []
        else:
            current_lines.append(line)

    if current_section:
        sections[current_section] = "\n".join(current_lines).strip()

    # Parse tags string into list
    tags_str = sections.get("tags", "")
    tags = [t.strip() for t in tags_str.split(",") if t.strip()]

    return {
        "title": sections.get("title", "Bhagavad Gita Verse of the Day"),
        "description": sections.get("description", ""),
        "tags": tags[:500],  # YouTube limit
        "playlist": sections.get("playlist", PLAYLIST_TITLE),
    }


def compute_publish_time(hour: int = DEFAULT_PUBLISH_HOUR,
                         minute: int = DEFAULT_PUBLISH_MINUTE) -> str:
    """Compute the next publish time in ISO 8601 UTC format."""
    now_ist = datetime.now(IST)
    target_ist = now_ist.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # If the target time has passed today, schedule for tomorrow
    if target_ist <= now_ist:
        target_ist += timedelta(days=1)

    # Convert to UTC for YouTube API
    target_utc = target_ist.astimezone(timezone.utc)
    return target_utc.strftime("%Y-%m-%dT%H:%M:%S.0Z")


def find_or_create_playlist(youtube, title: str) -> str:
    """Find existing playlist by title, or create it."""
    # Search existing playlists
    request = youtube.playlists().list(part="snippet", mine=True, maxResults=50)
    response = request.execute()

    for item in response.get("items", []):
        if item["snippet"]["title"] == title:
            return item["id"]

    # Create new playlist
    request = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": title, "description": "Daily Bhagavad Gita verse explained"},
            "status": {"privacyStatus": "public"},
        },
    )
    response = request.execute()
    print(f"  Created playlist: {title} ({response['id']})")
    return response["id"]


def upload_video(youtube, video_path: str, caption: dict,
                 publish_at: str | None = None, publish_now: bool = False) -> dict:
    """Upload video to YouTube."""
    from googleapiclient.http import MediaFileUpload

    privacy = "public" if publish_now else "private"

    body = {
        "snippet": {
            "title": caption["title"],
            "description": caption["description"],
            "tags": caption["tags"],
            "categoryId": "22",  # People & Blogs (or 27 for Education)
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "madeForKids": False,
        },
    }

    if publish_at and not publish_now:
        body["status"]["publishAt"] = publish_at

    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    print(f"  Uploading: {video_path}")
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            pct = int(status.progress() * 100)
            print(f"  Upload progress: {pct}%")

    video_id = response["id"]
    return {
        "video_id": video_id,
        "url": f"https://youtube.com/shorts/{video_id}",
        "title": caption["title"],
        "privacy": privacy,
        "publish_at": publish_at if not publish_now else "immediate",
    }


def add_to_playlist(youtube, video_id: str, playlist_id: str) -> None:
    """Add video to a playlist."""
    youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()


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
    parser = argparse.ArgumentParser(description="Upload Gita reel to YouTube Shorts")
    parser.add_argument("--now", action="store_true", help="Publish immediately")
    parser.add_argument("--time", help="Custom publish time in IST (HH:MM)")
    parser.add_argument("--video", help="Override video file path")
    parser.add_argument("--dry-run", action="store_true", help="Parse caption only, don't upload")
    args = parser.parse_args()

    # Load today's verse props
    with open(LATEST_JSON) as f:
        props = json.load(f)

    today_str = date.today().strftime("%Y-%m-%d")
    today_dir = OUTPUT_DIR / today_str

    # Find video file
    video_path = args.video or str(today_dir / "gita-english-ai-with-audio.mp4")
    if not os.path.exists(video_path):
        # Fall back to version without audio
        video_path = str(today_dir / "gita-english-ai.mp4")
    if not os.path.exists(video_path) and not args.dry_run:
        print(f"[ERROR] No video found in {today_dir}", file=sys.stderr)
        sys.exit(1)
    if os.path.exists(video_path) and not args.dry_run and not _require_certificate_for(video_path):
        sys.exit(1)

    # Parse caption
    caption_path = today_dir / "caption-youtube.txt"
    if not caption_path.exists():
        print(f"[ERROR] {caption_path} not found. Run Step 9 first.", file=sys.stderr)
        sys.exit(1)

    caption = parse_caption_file(str(caption_path))
    print(f"[UPLOAD] BG {props['chapter']}.{props['verse']}")
    print(f"  Title: {caption['title']}")
    print(f"  Tags: {len(caption['tags'])} tags")

    # Compute publish time
    if args.now:
        publish_at = None
        print(f"  Publishing: immediately")
    elif args.time:
        h, m = map(int, args.time.split(":"))
        publish_at = compute_publish_time(h, m)
        print(f"  Scheduled: {args.time} IST ({publish_at} UTC)")
    else:
        publish_at = compute_publish_time()
        print(f"  Scheduled: {DEFAULT_PUBLISH_HOUR:02d}:{DEFAULT_PUBLISH_MINUTE:02d} IST ({publish_at} UTC)")

    if args.dry_run:
        print("\n  [DRY RUN] Would upload with above settings. Exiting.")
        return

    # Authenticate and upload
    youtube = get_authenticated_service()

    result = upload_video(youtube, video_path, caption,
                          publish_at=publish_at, publish_now=args.now)
    print(f"  Uploaded: {result['url']}")

    # Add to playlist
    try:
        playlist_id = find_or_create_playlist(youtube, caption.get("playlist", PLAYLIST_TITLE))
        add_to_playlist(youtube, result["video_id"], playlist_id)
        result["playlist"] = caption.get("playlist", PLAYLIST_TITLE)
        result["playlist_id"] = playlist_id
        print(f"  Added to playlist: {result['playlist']}")
    except Exception as e:
        print(f"  [WARN] Could not add to playlist: {e}")

    # Write metadata
    meta_path = today_dir / "youtube-upload-meta.json"
    result["date"] = today_str
    result["chapter"] = props["chapter"]
    result["verse"] = props["verse"]
    with open(meta_path, "w") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"  Metadata: {meta_path}")


if __name__ == "__main__":
    main()
