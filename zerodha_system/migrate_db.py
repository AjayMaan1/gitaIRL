"""
One-time migration: adds new columns introduced in the v2.1 architecture fix.
Safe to run multiple times — skips columns that already exist.
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "trading.db")

NEW_COLUMNS = [
    ("sector",             "TEXT"),
    ("target_2_price",     "REAL"),
    ("invalidation_price", "REAL"),
    ("entry_expires_at",   "TIMESTAMP"),
    ("t1_quantity",        "INTEGER"),
    ("catalyst_type",      "TEXT"),
    ("t1_hit",             "INTEGER DEFAULT 0"),  # SQLite uses INTEGER for bool
    ("r_multiple",         "REAL"),
    ("regime",             "TEXT"),
    # Phase 0 fixes (v2.2)
    ("trade_type",         "TEXT"),
    ("shadow_data",        "TEXT"),
    ("learning_metadata",  "TEXT"),
    # Phase 1A enhancements (v2.3)
    ("market_window_at_entry", "TEXT"),
]


def migrate():
    if not os.path.exists(DB_PATH):
        print(f"Database not found at {DB_PATH} — nothing to migrate.")
        return

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("PRAGMA table_info(paper_trades)")
    existing = {row[1] for row in cur.fetchall()}

    added = []
    for col_name, col_type in NEW_COLUMNS:
        if col_name not in existing:
            cur.execute(f"ALTER TABLE paper_trades ADD COLUMN {col_name} {col_type}")
            added.append(col_name)

    conn.commit()
    conn.close()

    if added:
        print(f"Migration complete. Added columns: {', '.join(added)}")
    else:
        print("No migration needed — all columns already present.")


NEW_TABLES = {
    "symbol_parameters": """
        CREATE TABLE IF NOT EXISTS symbol_parameters (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol           TEXT NOT NULL UNIQUE,
            wma_fast         INTEGER NOT NULL,
            wma_slow         INTEGER NOT NULL,
            rsi_entry        INTEGER NOT NULL,
            sharpe           REAL NOT NULL,
            robustness_score REAL NOT NULL,
            validated_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """,
    "trade_analytics": """
        CREATE TABLE IF NOT EXISTS trade_analytics (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            date           TEXT NOT NULL,
            segment_type   TEXT NOT NULL,
            segment_value  TEXT NOT NULL,
            trade_count    INTEGER NOT NULL,
            win_count      INTEGER NOT NULL,
            total_r        REAL NOT NULL,
            win_rate_pct   REAL NOT NULL,
            avg_r_multiple REAL NOT NULL,
            generated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """,
}


def migrate_new_tables():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    created = []
    for table_name, ddl in NEW_TABLES.items():
        cur.execute(ddl)
        created.append(table_name)
    conn.commit()
    conn.close()
    print(f"New tables ensured: {', '.join(created)}")


if __name__ == "__main__":
    migrate()
    migrate_new_tables()
