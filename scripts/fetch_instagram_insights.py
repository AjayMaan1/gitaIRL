#!/usr/bin/env python3
"""
Fetch Instagram Insights from Meta Business API

Requires:
1. Instagram Business Account connected to Facebook Page
2. Access token with instagram_insights permission

Usage:
    python3 scripts/fetch_instagram_insights.py          # get recent metrics
    python3 scripts/fetch_instagram_insights.py --days 7 # last 7 days
    python3 scripts/fetch_instagram_insights.py --media  # get media-level insights
"""

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
CREDS_FILE = DATA_DIR / "instagram_credentials.json"

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"


def load_credentials():
    """Load Instagram API credentials."""
    if not CREDS_FILE.exists():
        print(f"[ERROR] {CREDS_FILE} not found.", file=sys.stderr)
        print("  Setup required:", file=sys.stderr)
        print("  1. Create Meta App at developers.facebook.com", file=sys.stderr)
        print("  2. Add Instagram Graph API product", file=sys.stderr)
        print("  3. Add permission: instagram_insights", file=sys.stderr)
        print("  4. Save credentials to scripts/data/instagram_credentials.json", file=sys.stderr)
        print("  Format:", file=sys.stderr)
        print('    {"access_token": "YOUR_TOKEN", "instagram_account_id": "YOUR_ID"}')
        sys.exit(1)
    
    creds = json.loads(CREDS_FILE.read_text())
    required = ["access_token", "instagram_account_id"]
    for key in required:
        if key not in creds:
            print(f"[ERROR] Missing '{key}' in {CREDS_FILE}", file=sys.stderr)
            sys.exit(1)
    return creds


def fetch_account_insights(token: str, ig_id: str, days: int = 7) -> dict:
    """Fetch account-level insights."""
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    until = datetime.now().strftime("%Y-%m-%d")
    
    metrics = [
        "follower_count",
        "likes",
        "comments",
        "shares",
        "saves",
        "total_interactions",
        "reach",
        "impressions",
        "video_views",
        "IG_reels_video_views",
    ]
    
    params = {
        "access_token": token,
        "metric": ",".join(metrics),
        "period": "day",
        "since": since,
        "until": until,
    }
    
    url = f"{GRAPH_API_BASE}/{ig_id}/insights"
    print(f"Fetching account insights from {since} to {until}...")
    
    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        
        if "data" in data:
            return {"success": True, "insights": data["data"]}
        elif "error" in data:
            return {"success": False, "error": data["error"]}
        return {"success": False, "error": "Unknown response format"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def fetch_media_insights(token: str, ig_id: str, limit: int = 10) -> dict:
    """Fetch media-level insights (recent posts/reels)."""
    params = {
        "access_token": token,
        "fields": "id,caption,media_type,timestamp,like_count,comment_count,share_count,save_count,insights.metric(reach,impressions,video_views,IG_reels_video_views)",
        "limit": limit,
    }
    
    url = f"{GRAPH_API_BASE}/{ig_id}/media"
    print(f"Fetching recent {limit} media items...")
    
    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        
        if "data" in data:
            return {"success": True, "media": data["data"]}
        elif "error" in data:
            return {"success": False, "error": data["error"]}
        return {"success": False, "error": "Unknown response format"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def fetch_reels_insights(token: str, ig_id: str, limit: int = 10) -> dict:
    """Fetch Reels-specific insights."""
    params = {
        "access_token": token,
        "fields": "id,caption,timestamp,like_count,comment_count,share_count,save_count,views,reels_video_views",
        "media_type": "VIDEO",
        "limit": limit,
    }
    
    url = f"{GRAPH_API_BASE}/{ig_id}/media"
    print(f"Fetching recent {limit} Reels...")
    
    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        
        if "data" in data:
            # Filter for Reels
            reels = [m for m in data["data"] if m.get("media_type") == "VIDEO"]
            return {"success": True, "reels": reels}
        elif "error" in data:
            return {"success": False, "error": data["error"]}
        return {"success": False, "error": "Unknown response format"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def format_insights(insights: list) -> str:
    """Format insights data for display."""
    output = []
    
    for item in insights:
        title = item.get("title", "Unknown")
        values = item.get("values", [])
        
        if values:
            latest = values[-1]
            value = latest.get("value", 0)
            end_time = latest.get("end_time", "")
            
            if isinstance(value, dict):
                # Some metrics have sub-values
                output.append(f"  {title}: {value}")
            else:
                output.append(f"  {title}: {value:,}")
    
    return "\n".join(output)


def main():
    parser = argparse.ArgumentParser(description="Fetch Instagram Insights from Meta API")
    parser.add_argument("--days", type=int, default=7, help="Number of days to fetch (default: 7)")
    parser.add_argument("--media", action="store_true", help="Fetch media-level insights")
    parser.add_argument("--reels", action="store_true", help="Fetch Reels-specific insights")
    parser.add_argument("--output", type=str, help="Save JSON to file")
    
    args = parser.parse_args()
    
    print("📊 Instagram Insights Fetcher")
    print("=" * 50)
    
    # Load credentials
    creds = load_credentials()
    token = creds["access_token"]
    ig_id = creds["instagram_account_id"]
    
    if args.media:
        result = fetch_media_insights(token, ig_id)
    elif args.reels:
        result = fetch_reels_insights(token, ig_id)
    else:
        result = fetch_account_insights(token, ig_id, args.days)
    
    if result.get("success"):
        print("\n✅ Fetch successful!\n")
        
        if "insights" in result:
            print("📈 Account Insights:")
            print(format_insights(result["insights"]))
        
        elif "media" in result:
            print(f"📱 Recent Media ({len(result['media'])} items):")
            for m in result["media"][:5]:
                likes = m.get("like_count", 0)
                comments = m.get("comment_count", 0)
                shares = m.get("share_count", 0)
                caption = m.get("caption", "")[:50] or "(no caption)"
                print(f"  {m['timestamp'][:10]} | {likes} likes, {comments} comments, {shares} shares")
                print(f"    {caption}...")
        
        elif "reels" in result:
            print(f"🎬 Recent Reels ({len(result['reels'])} items):")
            for r in result["reels"][:5]:
                views = r.get("views", r.get("reels_video_views", 0))
                likes = r.get("like_count", 0)
                shares = r.get("share_count", 0)
                caption = r.get("caption", "")[:50] or "(no caption)"
                print(f"  {r['timestamp'][:10]} | {views:,} views, {likes} likes, {shares} shares")
                print(f"    {caption}...")
        
        # Save to file if requested
        if args.output:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "w") as f:
                json.dump(result, f, indent=2)
            print(f"\n💾 Saved to: {output_path}")
            
    else:
        print(f"\n❌ Error: {result.get('error', 'Unknown error')}")
        
        # Common error handling
        error = result.get("error", {})
        if isinstance(error, dict):
            code = error.get("code", "")
            msg = error.get("message", "")
            
            if "permission" in msg.lower() or code == 190:
                print("\n🔐 Permission Error:")
                print("  Your access token needs 'instagram_insights' permission.")
                print("  Update your Meta App permissions and regenerate token.")
            
            if "OAuth" in msg or code == 190:
                print("\n🔑 Token Error:")
                print("  Your access token may have expired.")
                print("  Refresh it at: https://developers.facebook.com/tools/explorer/")


if __name__ == "__main__":
    main()