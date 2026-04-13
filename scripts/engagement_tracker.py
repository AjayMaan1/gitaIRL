#!/usr/bin/env python3
"""
Engagement Tracker for @gitairl

Tracks daily engagement activity (commenting on target accounts) to support
the 15-20 min/day commenting strategy for organic growth.

Usage (workflow order):
    python3 scripts/engagement_tracker.py --targets               # 1. see today's targets
    python3 scripts/engagement_tracker.py --comments              # 2. generate comments
    python3 scripts/engagement_tracker.py --status                # 3. quick check
    python3 scripts/engagement_tracker.py --log --accounts @a,@b --minutes 15  # 4. log session
    python3 scripts/engagement_tracker.py --log --update-visits 42             # 5. profile visits
    python3 scripts/engagement_tracker.py --report                # 6. weekly summary

Target management:
    python3 scripts/engagement_tracker.py --add @handle --category gita --followers 50K
    python3 scripts/engagement_tracker.py --edit @handle --followers 50K --notes "posts daily"
    python3 scripts/engagement_tracker.py --remove @handle
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DATA = PROJECT_ROOT / "scripts" / "data"
TARGETS_FILE = SCRIPTS_DATA / "engagement-targets.json"
LOG_FILE = SCRIPTS_DATA / "engagement-log.json"

CATEGORIES = ("gita", "spiritual", "growth", "stoicism", "therapy", "mindfulness", "wisdom_creators", "books")
DAILY_TARGET_COUNT = 15  # aim for 15-20 across all categories
OUTPUT_DIR = PROJECT_ROOT / "output"

# Cultural contexts where commenting with Gita references may be inappropriate
SENSITIVE_CONTEXTS = {
    "interfaith": "Account posts about other faiths. Only comment on universal themes (anxiety, growth), never reference Gita directly.",
    "political": "Political/activist account. Avoid all religious framing. Only engage with mental health or self-improvement content.",
    "secular_only": "Explicitly secular account. Reference wisdom without attribution to Gita.",
}

# ── Comment Bank ───────────────────────────────────────────────────
# Organized by topic the target account is likely posting about.
# Each comment: genuine, adds value, references Gita naturally, 2-3 sentences.
# {verse} placeholder gets replaced with a real verse the user has covered.

COMMENT_BANK = {
    "karma_action": [
        "This is exactly what BG 2.47 is about — the right to action, never to the fruit. The anxiety isn't about the work, it's about what we think the work owes us.",
        "Love this. Krishna's entire point about Karma Yoga is that action done without attachment isn't passive — it's the most powerful thing you can do. Most people confuse detachment with not caring.",
        "The Gita frames this beautifully — real courage isn't the absence of fear, it's doing your dharma anyway. Duty without desire is the hardest skill to build.",
        "This reminds me of nishkama karma — action without craving the result. The irony is you actually perform better when you stop obsessing over outcomes.",
        "So relevant. The Gita doesn't say don't act — it says stop letting the result control how you act. There's a huge difference between being strategic and being attached.",
    ],
    "anxiety_overthinking": [
        "The Gita nails this — Krishna tells Arjuna that grief comes from identifying with what's temporary. The overthinking isn't about the situation, it's about what we think we'll lose.",
        "This is what BG 2.11 addresses directly. You sound wise but you're falling apart inside. The gap between knowing and doing is where all the anxiety lives.",
        "Felt this. The Gita's take is that anxiety is just attachment wearing a disguise. We're not scared of what might happen — we're scared of not controlling what happens.",
        "Beautifully put. Krishna would say the mind that dwells on sense objects develops attachment, and from attachment comes desire, and from desire comes anger. It's a whole chain reaction starting from one thought we wouldn't let go.",
        "The Gita calls this out — an undisciplined mind is your worst enemy, but a trained mind is your best friend. Same mind, different relationship with it.",
    ],
    "detachment_surrender": [
        "People confuse detachment with indifference. The Gita is saying the opposite — care deeply, act fully, but don't chain your peace to the outcome.",
        "This connects to what Krishna says about equanimity — treating success and failure the same. Not because you don't care, but because your identity isn't dependent on either.",
        "The hardest part of surrender isn't letting go — it's trusting that letting go doesn't mean losing. The Gita frames it as the ultimate strength, not weakness.",
        "Love this perspective. The Gita says the wise person isn't someone who has no desires — they're someone whose desires don't control them. Subtle but massive difference.",
        "This is the core teaching — you're not the doer, you're the witness. The moment you internalize that, the need to control everything starts dissolving.",
    ],
    "self_knowledge": [
        "The Gita frames self-knowledge as the highest form of wisdom — not knowing facts, but knowing what you are beneath all the roles you play.",
        "This is deep. Krishna tells Arjuna that the soul is never born and never dies. Most of our suffering comes from identifying with the part that changes instead of the part that doesn't.",
        "Jnana Yoga in the Gita isn't academic knowledge — it's direct realization. The difference between reading about fire and actually touching it. This post captures that.",
        "The Gita would say the real ignorance isn't not knowing enough — it's not knowing yourself. You can have all the answers and still miss the most important one.",
        "Powerful. The Gita says what's real can never be destroyed, and what's unreal never existed. The question is just — which one are you building your life around?",
    ],
    "relationships_ego": [
        "The Gita addresses this through ego — most relationship conflicts aren't about the issue, they're about protecting a self-image that was never real to begin with.",
        "This hits hard. Krishna would say ego is the root — we don't fight people, we fight anything that threatens how we want to be seen. Relationships just make it visible.",
        "The Gita's take on this is that a person at peace doesn't need validation from others. Not because they're cold — because they're not running on empty anymore.",
        "So true. The Gita frames it as ahamkara — the false ego. Every argument is really just two egos fighting for survival. Drop the ego, the conflict dissolves.",
        "Felt this. The Gita says to treat praise and criticism equally. The person who needs applause is just as trapped as the person who fears rejection.",
    ],
    "peace_meditation": [
        "The Gita says the mind is restless, turbulent, strong — and harder to control than the wind. But then Krishna says: with practice and detachment, it IS possible. That's the hope.",
        "Dhyana Yoga in the Gita isn't about emptying your mind — it's about directing it. Big difference between fighting your thoughts and choosing where to focus.",
        "This resonates. Krishna says a lamp in a windless place doesn't flicker — that's the metaphor for a focused mind. Most of us are lamps in a hurricane, wondering why we can't see clearly.",
        "Beautiful. The Gita doesn't promise you won't have storms — it teaches you to be the eye of the storm. Peace isn't the absence of chaos, it's who you are underneath it.",
        "The Gita frames stillness as the most active state — you're not doing nothing, you're doing the hardest thing: not reacting. That takes more strength than any action.",
    ],
    "general_wisdom": [
        "This is the kind of perspective that sticks with you all day. The Gita is full of these — simple truths that hit completely different when you're actually going through something.",
        "Beautifully said. What I love about the Gita is it doesn't pretend life is easy — it just shows you that your response to difficulty is where the real choice lives.",
        "This is why the Gita still resonates 5000 years later — the problems are exactly the same. Different clothes, same human struggles.",
        "The Gita would agree — clarity isn't about having all the answers, it's about not being controlled by the questions. This post captures that energy.",
        "Real wisdom isn't knowing more — it's needing less to feel certain. The Gita's entire message is about finding that anchor inside yourself, not in circumstances.",
    ],
    "modern_struggles": [
        "This is BG 2.62-63 playing out in real time — dwelling on something leads to attachment, attachment leads to desire, desire leads to frustration. The Gita mapped this chain 5000 years ago.",
        "The Gita predicted this exact pattern — when you tie your peace to external outcomes, you're always one notification away from losing it.",
        "Krishna would look at modern burnout culture and say: you're not exhausted from working, you're exhausted from being attached to what the work should give you back.",
        "This is why the Gita hits different in 2026 — we have more comfort than any generation in history and more anxiety. Because comfort was never the answer. Inner discipline was.",
        "The Gita's take: you're not stuck because of your circumstances. You're stuck because you think your circumstances are you. Change the identification, change everything.",
    ],
}

# Map likely post topics to comment bank keys for each category
CATEGORY_TOPICS = {
    "gita": ["karma_action", "self_knowledge", "detachment_surrender", "anxiety_overthinking", "general_wisdom"],
    "spiritual": ["peace_meditation", "self_knowledge", "detachment_surrender", "general_wisdom", "modern_struggles"],
    "growth": ["anxiety_overthinking", "relationships_ego", "modern_struggles", "general_wisdom", "karma_action"],
}


def load_targets() -> dict:
    if TARGETS_FILE.exists():
        with open(TARGETS_FILE) as f:
            return json.load(f)
    return {"targets": []}


def save_targets(data: dict) -> None:
    TARGETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TARGETS_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def load_log() -> list:
    if LOG_FILE.exists():
        with open(LOG_FILE) as f:
            return json.load(f)
    return []


def save_log(data: list) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _get_or_create_entry(log: list, date_str: str) -> dict:
    """Find today's log entry or create a new one."""
    for e in log:
        if e["date"] == date_str:
            return e
    entry = {"date": date_str, "sessions": [], "profileVisits": None}
    log.append(entry)
    return entry


# ── Targets rotation ────────────────────────────────────────────────


def pick_daily_targets(targets: list, date_str: str, count: int = DAILY_TARGET_COUNT) -> list:
    """Deterministically rotate through target accounts based on date.

    Uses a date-seeded hash to shift the starting index so you cycle
    through different accounts each day while keeping it reproducible.
    """
    if not targets:
        return []

    # Sort for stability, then rotate by date hash
    sorted_targets = sorted(targets, key=lambda t: t["handle"])
    seed = int(hashlib.md5(date_str.encode()).hexdigest(), 16)
    offset = seed % len(sorted_targets)

    rotated = sorted_targets[offset:] + sorted_targets[:offset]
    return rotated[:count]


def show_targets() -> None:
    data = load_targets()
    targets = data.get("targets", [])
    today = datetime.now().strftime("%Y-%m-%d")

    if not targets:
        print("  No target accounts yet. Add some with --add @handle --category gita")
        return

    daily = pick_daily_targets(targets, today)

    print(f"\n{'='*60}")
    print(f"  ENGAGEMENT TARGETS — {today}")
    print(f"  {len(daily)} accounts to engage with today (of {len(targets)} total)")
    print(f"{'='*60}")

    by_cat: dict[str, list] = {}
    for t in daily:
        by_cat.setdefault(t["category"], []).append(t)

    for cat in CATEGORIES:
        accounts = by_cat.get(cat, [])
        if not accounts:
            continue
        print(f"\n  [{cat.upper()}]")
        for a in accounts:
            followers = f" ({a['approxFollowers']})" if a["approxFollowers"] else ""
            notes = f"  — {a['notes']}" if a["notes"] else ""
            print(f"    {a['handle']}{followers}{notes}")

    # Show which accounts are NOT in today's rotation
    daily_handles = {t["handle"] for t in daily}
    skipped = [t for t in targets if t["handle"] not in daily_handles]
    if skipped:
        print(f"\n  Resting today ({len(skipped)}):")
        print(f"    {', '.join(t['handle'] for t in skipped)}")

    print(f"\n  Tip: spend 15-20 min leaving genuine comments on their latest posts.")
    print(f"{'='*60}\n")


# ── Logging ─────────────────────────────────────────────────────────


def log_session(accounts: list[str], minutes: int) -> None:
    log = load_log()
    today = datetime.now().strftime("%Y-%m-%d")
    entry = _get_or_create_entry(log, today)

    # Warn about accounts not in target list
    targets = load_targets().get("targets", [])
    known_handles = {t["handle"].lower() for t in targets}
    for acct in accounts:
        if acct.lower() not in known_handles:
            print(f"  [WARN] {acct} is not in your target list. Add with --add?")

    entry["sessions"].append({
        "accounts": accounts,
        "commentCount": len(accounts),
        "minutes": minutes,
        "timestamp": datetime.now().strftime("%H:%M"),
    })

    save_log(log)

    total_accounts = sum(len(s["accounts"]) for s in entry["sessions"])
    total_minutes = sum(s["minutes"] for s in entry["sessions"])

    print(f"\n  Logged: commented on {len(accounts)} accounts in {minutes} min")
    print(f"  Today's total: {total_accounts} accounts, {total_minutes} min")
    print(f"  Accounts: {', '.join(accounts)}\n")


def update_visits(visit_count: int) -> None:
    log = load_log()
    today = datetime.now().strftime("%Y-%m-%d")
    entry = _get_or_create_entry(log, today)

    entry["profileVisits"] = visit_count
    save_log(log)

    print(f"\n  Updated: {visit_count} profile visits recorded for {today}\n")


# ── Report ──────────────────────────────────────────────────────────


def show_report() -> None:
    log = load_log()
    today = datetime.now()
    week_ago = (today - timedelta(days=7)).strftime("%Y-%m-%d")

    recent = [e for e in log if e["date"] >= week_ago]

    print(f"\n{'='*60}")
    print(f"  ENGAGEMENT REPORT — Last 7 days")
    print(f"{'='*60}")

    if not recent:
        print("\n  No engagement logged this week.")
        print(f"  Start with: python3 scripts/engagement_tracker.py --targets\n")
        print(f"{'='*60}\n")
        return

    days_engaged = len(recent)
    total_minutes = 0
    total_accounts = 0
    all_accounts: list[str] = []

    for entry in recent:
        for session in entry.get("sessions", []):
            total_minutes += session.get("minutes", 0)
            total_accounts += session.get("commentCount", 0)
            all_accounts.extend(session.get("accounts", []))

    avg_minutes = total_minutes / days_engaged if days_engaged else 0

    print(f"\n  Days engaged: {days_engaged}/7")
    print(f"  Total time: {total_minutes} min")
    print(f"  Avg time/day: {avg_minutes:.0f} min")
    print(f"  Total accounts commented: {total_accounts}")

    # Profile visit trend
    visits = [(e["date"], e.get("profileVisits")) for e in recent if e.get("profileVisits") is not None]
    if visits:
        print(f"\n  PROFILE VISITS:")
        for date, v in visits:
            print(f"    {date}: {v}")

        if len(visits) >= 2:
            first_half = visits[:len(visits)//2]
            second_half = visits[len(visits)//2:]
            avg_first = sum(v for _, v in first_half) / len(first_half)
            avg_second = sum(v for _, v in second_half) / len(second_half)
            if avg_second > avg_first * 1.1:
                trend = "UP"
            elif avg_second < avg_first * 0.9:
                trend = "DOWN"
            else:
                trend = "FLAT"
            print(f"    Trend: {trend}")

    # Most engaged accounts
    if all_accounts:
        counts = Counter(all_accounts).most_common(5)
        print(f"\n  MOST ENGAGED:")
        for handle, count in counts:
            print(f"    {handle}: {count}x")

    # Daily breakdown
    print(f"\n  DAILY LOG:")
    for entry in sorted(recent, key=lambda e: e["date"]):
        day_accounts = sum(s.get("commentCount", 0) for s in entry.get("sessions", []))
        day_minutes = sum(s.get("minutes", 0) for s in entry.get("sessions", []))
        visits_str = f", {entry['profileVisits']} visits" if entry.get("profileVisits") is not None else ""
        print(f"    {entry['date']}: {day_accounts} accounts, {day_minutes} min{visits_str}")

    # Consistency check
    print(f"\n  CONSISTENCY:")
    if days_engaged >= 6:
        print(f"    Excellent — {days_engaged}/7 days")
    elif days_engaged >= 4:
        print(f"    Good — {days_engaged}/7 days (aim for 6+)")
    else:
        print(f"    Needs work — {days_engaged}/7 days (consistency is key)")

    if avg_minutes < 15 and days_engaged > 0:
        print(f"    Avg {avg_minutes:.0f} min/day is below target (15-20 min)")

    # Engagement-to-growth correlation (if performance data exists)
    _show_engagement_correlation(recent)

    print(f"\n{'='*60}\n")


def _show_engagement_correlation(engagement_entries: list) -> None:
    """Show whether engagement days correlate with better reel performance."""
    perf_log = SCRIPTS_DATA / "performance-log.json"
    if not perf_log.exists():
        return

    with open(perf_log) as f:
        perf_entries = json.load(f)

    perf_by_date = {e["date"]: e for e in perf_entries if e.get("views") is not None}
    if not perf_by_date:
        return

    engaged_dates = {e["date"] for e in engagement_entries if e.get("sessions")}

    engaged_views = []
    non_engaged_views = []
    for date_str, perf in perf_by_date.items():
        if date_str in engaged_dates:
            engaged_views.append(perf["views"])
        else:
            non_engaged_views.append(perf["views"])

    if not engaged_views or not non_engaged_views:
        return

    avg_engaged = sum(engaged_views) / len(engaged_views)
    avg_non = sum(non_engaged_views) / len(non_engaged_views)

    print(f"\n  ENGAGEMENT vs PERFORMANCE:")
    print(f"    Avg views (engaged days):     {avg_engaged:.0f} (n={len(engaged_views)})")
    print(f"    Avg views (non-engaged days): {avg_non:.0f} (n={len(non_engaged_views)})")
    if avg_engaged > avg_non * 1.1:
        print(f"    Engagement days show {((avg_engaged / avg_non) - 1) * 100:.0f}% more views")
    elif avg_non > avg_engaged * 1.1:
        print(f"    No clear correlation yet (keep tracking)")
    else:
        print(f"    Similar performance — more data needed")


# ── Comment Generator ──────────────────────────────────────────────


def generate_comments(count_per_account: int = 2) -> None:
    """Generate ready-to-copy comments for today's target accounts."""
    data = load_targets()
    targets = data.get("targets", [])
    today = datetime.now().strftime("%Y-%m-%d")

    if not targets:
        print("  No target accounts yet. Add some with --add @handle --category gita")
        return

    daily = pick_daily_targets(targets, today)
    day_seed = int(hashlib.md5(today.encode()).hexdigest(), 16)

    print(f"\n{'='*60}")
    print(f"  COMMENT BANK — {today}")
    print(f"  {len(daily)} accounts, {count_per_account} comments each")
    print(f"  Pick the one that fits their latest post. Personalize if needed.")
    print(f"{'='*60}")

    all_comments = []

    for i, target in enumerate(daily):
        handle = target["handle"]
        category = target["category"]
        topics = CATEGORY_TOPICS.get(category, CATEGORY_TOPICS["gita"])

        # Pick topics for this account (rotate by account index + day)
        rng = random.Random(day_seed + i)
        selected_topics = rng.sample(topics, min(count_per_account, len(topics)))

        cultural_ctx = target.get("culturalContext", "")

        print(f"\n  ── {handle} [{category}] ──")
        if cultural_ctx and cultural_ctx in SENSITIVE_CONTEXTS:
            print(f"  ⚠ CULTURAL NOTE: {SENSITIVE_CONTEXTS[cultural_ctx]}")
        print()

        account_comments = []
        for j, topic in enumerate(selected_topics):
            comments = COMMENT_BANK.get(topic, COMMENT_BANK["general_wisdom"])
            # Pick a comment seeded by day + account + topic index
            comment_rng = random.Random(day_seed + i * 100 + j)
            comment = comment_rng.choice(comments)
            account_comments.append(comment)

            print(f"  [{j+1}] ({topic.replace('_', ' ')})")
            print(f"  {comment}")
            print()

        all_comments.append({"handle": handle, "comments": account_comments})

    # Save to a daily file for easy access
    comments_dir = OUTPUT_DIR / today
    comments_dir.mkdir(parents=True, exist_ok=True)
    comments_file = comments_dir / "engagement-comments.md"

    with open(comments_file, "w") as f:
        f.write(f"# Engagement Comments — {today}\n\n")
        f.write(f"Pick 1 comment per account. Personalize before posting.\n\n")
        for item in all_comments:
            f.write(f"## {item['handle']}\n\n")
            for j, c in enumerate(item["comments"], 1):
                f.write(f"**Option {j}:**\n```\n{c}\n```\n\n")
            f.write("---\n\n")

    print(f"  {'='*60}")
    print(f"  Saved to: {comments_file}")
    print(f"  Tip: personalize slightly before posting — change 1-2 words")
    print(f"       to make it feel yours. Never copy-paste identical comments")
    print(f"       to multiple accounts.")
    print(f"  {'='*60}\n")


# ── Add target ──────────────────────────────────────────────────────


def add_target(handle: str, category: str, followers: str) -> None:
    if category not in CATEGORIES:
        print(f"  Error: category must be one of {CATEGORIES}")
        sys.exit(1)

    if not handle.startswith("@"):
        handle = f"@{handle}"

    data = load_targets()
    targets = data.get("targets", [])

    # Check for duplicate
    for t in targets:
        if t["handle"].lower() == handle.lower():
            print(f"  {handle} already in target list.")
            return

    targets.append({
        "handle": handle,
        "category": category,
        "approxFollowers": followers,
        "notes": "",
        "culturalContext": "",
    })
    data["targets"] = targets
    save_targets(data)

    cat_count = sum(1 for t in targets if t["category"] == category)
    print(f"\n  Added {handle} to [{category}] ({cat_count} in category, {len(targets)} total)\n")


def remove_target(handle: str) -> None:
    if not handle.startswith("@"):
        handle = f"@{handle}"

    data = load_targets()
    targets = data.get("targets", [])
    original_len = len(targets)

    data["targets"] = [t for t in targets if t["handle"].lower() != handle.lower()]
    if len(data["targets"]) == original_len:
        print(f"  {handle} not found in target list.")
        return

    save_targets(data)
    print(f"\n  Removed {handle}. ({len(data['targets'])} targets remaining)\n")


def edit_target(handle: str, followers: str | None, notes: str | None) -> None:
    if not handle.startswith("@"):
        handle = f"@{handle}"

    data = load_targets()
    targets = data.get("targets", [])

    for t in targets:
        if t["handle"].lower() == handle.lower():
            if followers is not None:
                t["approxFollowers"] = followers
            if notes is not None:
                t["notes"] = notes
            save_targets(data)
            print(f"\n  Updated {handle}:")
            print(f"    Followers: {t['approxFollowers'] or '(not set)'}")
            print(f"    Notes: {t['notes'] or '(not set)'}\n")
            return

    print(f"  {handle} not found in target list.")


# ── Status ─────────────────────────────────────────────────────────


def show_status() -> None:
    """Quick one-liner: did I engage today?"""
    log = load_log()
    today = datetime.now().strftime("%Y-%m-%d")

    for e in log:
        if e["date"] == today:
            total_accounts = sum(len(s["accounts"]) for s in e.get("sessions", []))
            total_minutes = sum(s["minutes"] for s in e.get("sessions", []))
            sessions = len(e.get("sessions", []))
            visits = e.get("profileVisits")
            visits_str = f", {visits} profile visits" if visits is not None else ""
            print(f"  Today ({today}): {total_accounts} accounts, {total_minutes} min across {sessions} session(s){visits_str}")
            return

    print(f"  Today ({today}): No engagement logged yet")


# ── Main ────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Engagement tracker for @gitairl",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""workflow (in order):
  1. %(prog)s --targets                                    # see today's targets
  2. %(prog)s --comments                                   # generate comments
  3. %(prog)s --status                                     # quick check: did I engage?
  4. %(prog)s --log --accounts @a,@b --minutes 15          # log session
  5. %(prog)s --log --update-visits 42                     # end of day: profile visits
  6. %(prog)s --report                                     # weekly summary

  manage targets:
  %(prog)s --add @handle --category spiritual --followers 25K
  %(prog)s --edit @handle --followers 50K --notes "posts daily"
  %(prog)s --remove @handle""",
    )

    # Workflow commands (in order)
    parser.add_argument("--targets", action="store_true", help="Show today's engagement targets")
    parser.add_argument("--comments", action="store_true", help="Generate copy-paste comments for today's targets")
    parser.add_argument("--count", type=int, default=2, help="Comments per account (default: 2)")
    parser.add_argument("--status", action="store_true", help="Quick check: did I engage today?")
    parser.add_argument("--log", action="store_true", help="Log an engagement session")
    parser.add_argument("--accounts", type=str, help="Comma-separated accounts commented on")
    parser.add_argument("--minutes", type=int, help="Minutes spent engaging")
    parser.add_argument("--update-visits", type=int, metavar="N", help="Update today's profile visit count")
    parser.add_argument("--report", action="store_true", help="Show weekly engagement summary")

    # Target management
    parser.add_argument("--add", type=str, metavar="@HANDLE", help="Add a new target account")
    parser.add_argument("--remove", type=str, metavar="@HANDLE", help="Remove a target account")
    parser.add_argument("--edit", type=str, metavar="@HANDLE", help="Edit a target's metadata")
    parser.add_argument("--category", type=str, choices=CATEGORIES, help="Category for --add")
    parser.add_argument("--followers", type=str, default=None, help="Approx follower count for --add/--edit")
    parser.add_argument("--notes", type=str, default=None, help="Notes for --edit")

    args = parser.parse_args()

    # Dispatch — ordered by workflow sequence
    if args.targets:
        show_targets()

    elif args.comments:
        generate_comments(count_per_account=args.count)

    elif args.status:
        show_status()

    elif args.log and args.update_visits is not None:
        update_visits(args.update_visits)

    elif args.log:
        if not args.accounts or args.minutes is None:
            print("  Usage: --log --accounts @a,@b,@c --minutes 15")
            sys.exit(1)
        accounts = [a.strip() for a in args.accounts.split(",") if a.strip()]
        log_session(accounts, args.minutes)

    elif args.report:
        show_report()

    elif args.add:
        if not args.category:
            print("  Usage: --add @handle --category gita --followers 50K")
            sys.exit(1)
        add_target(args.add, args.category, args.followers or "")

    elif args.remove:
        remove_target(args.remove)

    elif args.edit:
        if args.followers is None and args.notes is None:
            print("  Usage: --edit @handle --followers 50K --notes \"posts daily\"")
            sys.exit(1)
        edit_target(args.edit, args.followers, args.notes)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
