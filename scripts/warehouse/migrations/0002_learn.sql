-- Phase 1 learners (HLD §4.4, §4.5): derived reward per post, kept as a table (not only a view) so
-- every posterior update is reproducible from the exact numbers it saw.

CREATE TABLE IF NOT EXISTS post_rewards (
    media_id TEXT PRIMARY KEY,
    horizon TEXT,
    reward DOUBLE,
    admissible BOOLEAN,
    z_shares DOUBLE,
    z_saved DOUBLE,
    z_watch DOUBLE,
    z_follows DOUBLE,
    baseline_n INTEGER,          -- how many earlier posts formed the rolling baseline
    features JSON,               -- tone, hook_family, cta_intent, visual_style, slot, angle, verse_mode
    computed_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS arm_admissibility (
    factor TEXT,
    arm TEXT,
    verse_mode TEXT,
    uses INTEGER,
    failures INTEGER,
    admissibility DOUBLE,
    computed_at TIMESTAMP,
    PRIMARY KEY (factor, arm, verse_mode)
);
