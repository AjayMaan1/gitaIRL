-- HLD §5.2. Single DuckDB file. Migrations are numbered and applied once (tracked in
-- schema_migrations). Nothing here is ever UPDATEd by a collector except metric_snapshots
-- status bookkeeping and post_manifests (which is re-written by publish when mediaId/postedAt
-- are filled in) — everything else is append-only by construction.

CREATE TABLE IF NOT EXISTS schema_migrations (
    filename TEXT PRIMARY KEY,
    applied_at TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    verse_id TEXT,
    chapter INTEGER,
    verse INTEGER,
    started_at TIMESTAMP,
    node_timings JSON,
    llm_by_role JSON,
    playbook_version TEXT
);

CREATE TABLE IF NOT EXISTS posts (
    media_id TEXT PRIMARY KEY,
    platform TEXT,
    verse_id TEXT,
    chapter INTEGER,
    variant_id TEXT,
    run_id TEXT,
    posted_at TIMESTAMP,
    slot TEXT,
    permalink TEXT,
    pair_id TEXT,
    pair_order INTEGER
);

CREATE TABLE IF NOT EXISTS post_manifests (
    media_id TEXT PRIMARY KEY,
    chapter INTEGER,
    verse INTEGER,
    variant_id TEXT,
    manifest JSON,          -- the full post-manifest/1 document
    certificate_hash TEXT,
    text_hash TEXT,
    updated_at TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS metric_snapshots (
    media_id TEXT,
    horizon TEXT,
    collected_at TIMESTAMP,
    views BIGINT,
    reach BIGINT,
    shares BIGINT,
    saved BIGINT,
    likes BIGINT,
    comments BIGINT,
    total_interactions BIGINT,
    avg_watch_time DOUBLE,
    total_watch_time DOUBLE,
    raw JSON,
    PRIMARY KEY (media_id, horizon)
);

CREATE TABLE IF NOT EXISTS comments (
    comment_id TEXT PRIMARY KEY,
    media_id TEXT,
    text TEXT,
    label TEXT,
    ts TIMESTAMP,
    collected_at TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS pairs (
    pair_id TEXT PRIMARY KEY,
    verse_id TEXT,
    media_a TEXT,
    media_b TEXT,
    winner TEXT,
    reward_delta DOUBLE,
    computed_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS experiments (
    exp_id TEXT PRIMARY KEY,
    factor TEXT,
    arms JSON,
    status TEXT,
    started_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS experiment_assignments (
    media_id TEXT,
    exp_id TEXT,
    arm TEXT,
    propensity DOUBLE,
    PRIMARY KEY (media_id, exp_id)
);

CREATE TABLE IF NOT EXISTS qa_events (
    run_id TEXT,
    variant_id TEXT,
    stage TEXT,
    outcome TEXT,
    criterion TEXT,
    quote TEXT,
    features JSON,
    seq INTEGER,
    PRIMARY KEY (run_id, variant_id, stage, seq)
);

CREATE TABLE IF NOT EXISTS account_daily (
    date DATE PRIMARY KEY,
    followers BIGINT,
    reach BIGINT,
    raw JSON
);

CREATE TABLE IF NOT EXISTS peer_accounts (
    username TEXT PRIMARY KEY,
    followers BIGINT,
    niche TEXT
);

CREATE TABLE IF NOT EXISTS peer_posts (
    peer_media_id TEXT PRIMARY KEY,
    username TEXT,
    caption TEXT,
    media_type TEXT,
    like_count BIGINT,
    comments_count BIGINT,
    ts TIMESTAMP,
    outlier BOOLEAN,
    extracted_patterns JSON,
    collected_at TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS playbook_versions (
    version TEXT PRIMARY KEY,
    hash TEXT,
    state TEXT,
    parent_version TEXT,
    diff JSON,
    evidence_ref TEXT,
    promoted_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS insights (
    insight_id TEXT PRIMARY KEY,
    week TEXT,
    claim TEXT,
    evidence_query_id TEXT,
    effect DOUBLE,
    ci_low DOUBLE,
    ci_high DOUBLE,
    change_class INTEGER
);

CREATE TABLE IF NOT EXISTS proposals (
    proposal_id TEXT PRIMARY KEY,
    insight_id TEXT,
    change_class INTEGER,
    playbook_patch JSON,
    status TEXT
);

-- Convenience views (HLD §4.3)

CREATE OR REPLACE VIEW v_post_latest_metrics AS
SELECT m.*
FROM metric_snapshots m
JOIN (
    SELECT media_id, MAX(CASE horizon
        WHEN '28d' THEN 5 WHEN '7d' THEN 4 WHEN '72h' THEN 3 WHEN '24h' THEN 2 WHEN '1h' THEN 1 ELSE 0 END) AS rank
    FROM metric_snapshots GROUP BY media_id
) best ON best.media_id = m.media_id
   AND (CASE m.horizon WHEN '28d' THEN 5 WHEN '7d' THEN 4 WHEN '72h' THEN 3 WHEN '24h' THEN 2 WHEN '1h' THEN 1 ELSE 0 END) = best.rank;

CREATE OR REPLACE VIEW v_post_outcomes AS
SELECT
    p.media_id, p.verse_id, p.chapter, p.variant_id, p.posted_at, p.slot, p.pair_id, p.pair_order,
    pm.manifest, s72.views AS views_72h, s72.reach AS reach_72h, s72.shares AS shares_72h,
    s72.saved AS saved_72h, s72.likes AS likes_72h, s72.comments AS comments_72h,
    s72.avg_watch_time AS avg_watch_time_72h,
    s24.views AS views_24h, s24.reach AS reach_24h, s24.shares AS shares_24h, s24.saved AS saved_24h
FROM posts p
LEFT JOIN post_manifests pm ON pm.media_id = p.media_id
LEFT JOIN metric_snapshots s72 ON s72.media_id = p.media_id AND s72.horizon = '72h'
LEFT JOIN metric_snapshots s24 ON s24.media_id = p.media_id AND s24.horizon = '24h';

CREATE OR REPLACE VIEW v_qa_rates AS
SELECT stage, outcome, json_extract_string(features, '$.angle') AS angle,
       json_extract_string(features, '$.tone') AS tone,
       json_extract_string(features, '$.hookType') AS hook_type,
       COUNT(*) AS n
FROM qa_events
GROUP BY 1, 2, 3, 4, 5;
