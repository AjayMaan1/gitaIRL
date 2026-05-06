"""
Migration 002: Add harvester pipeline tables for ZITS (Zerodha Intelligent Trading System).
Creates: strategy_candidates, strategy_runs, strategy_assignments, strategy_configs

Safe to run multiple times — uses CREATE TABLE IF NOT EXISTS.
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "trading.db")


def migrate():
    if not os.path.exists(DB_PATH):
        print(f"Database not found at {DB_PATH} — nothing to migrate.")
        return

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    tables = {
        "strategy_candidates": """
            CREATE TABLE IF NOT EXISTS strategy_candidates (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                strategy_name       TEXT NOT NULL,
                strategy_json       TEXT,
                archetype_cluster   TEXT,
                allowed_regimes     TEXT,
                blocked_regimes     TEXT,
                created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status              TEXT DEFAULT 'PENDING',
                in_sample_sharpe    REAL,
                oos_sharpe          REAL,
                robustness_score    REAL,
                max_drawdown        REAL,
                trade_count         INTEGER,
                profit_factor       REAL,
                promoted            INTEGER DEFAULT 0
            )
        """,
        "strategy_runs": """
            CREATE TABLE IF NOT EXISTS strategy_runs (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id    INTEGER,
                symbol          TEXT,
                start_date      TEXT,
                end_date        TEXT,
                sharpe          REAL,
                drawdown        REAL,
                pnl             REAL,
                trade_count     INTEGER,
                regime          TEXT
            )
        """,
        "strategy_assignments": """
            CREATE TABLE IF NOT EXISTS strategy_assignments (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol              TEXT NOT NULL,
                strategy_id         INTEGER,
                archetype_cluster   TEXT,
                active              INTEGER DEFAULT 1,
                promoted_at         TIMESTAMP,
                version             TEXT,
                previous_strategy_id INTEGER,
                rollback_reason     TEXT
            )
        """,
        "strategy_configs": """
            CREATE TABLE IF NOT EXISTS strategy_configs (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                strategy_id     INTEGER,
                config_json     TEXT,
                version         TEXT,
                created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """
    }

    created = []
    for table_name, create_sql in tables.items():
        try:
            cur.execute(create_sql)
            created.append(table_name)
        except sqlite3.OperationalError as e:
            if "already exists" in str(e):
                continue
            raise

    conn.commit()
    conn.close()

    if created:
        print(f"Migration 002 complete. Created tables: {', '.join(created)}")
    else:
        print("Migration 002: All tables already exist.")


if __name__ == "__main__":
    migrate()
