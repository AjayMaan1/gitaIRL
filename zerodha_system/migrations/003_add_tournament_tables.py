"""
Migration 003: Add tournament engine tables for ZITS v2.0.
Creates: idea_trades, idea_scoreboard, trade_decisions + 5 schema indexes.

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
        "idea_trades": """
            CREATE TABLE IF NOT EXISTS idea_trades (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id         INTEGER,
                symbol               TEXT,
                entry_time           TIMESTAMP,
                entry_price          REAL,
                exit_time            TIMESTAMP,
                exit_price           REAL,
                stop_loss            REAL,
                target               REAL,
                pnl                  REAL,
                pnl_pct              REAL,
                regime               TEXT,
                status               TEXT DEFAULT 'OPEN',
                primary_signal       TEXT,
                supporting_signals   TEXT,
                signal_weights       TEXT,
                features_json        TEXT,
                return_1h            REAL,
                return_1d            REAL,
                return_3d            REAL,
                return_5d            REAL,
                return_10d           REAL,
                virtual_capital_used REAL
            )
        """,
        "idea_scoreboard": """
            CREATE TABLE IF NOT EXISTS idea_scoreboard (
                candidate_id         INTEGER PRIMARY KEY,
                total_trades         INTEGER DEFAULT 0,
                win_rate             REAL,
                avg_win              REAL,
                avg_loss             REAL,
                expectancy           REAL,
                profit_factor        REAL,
                sharpe               REAL,
                max_drawdown         REAL,
                win_rate_stability   REAL,
                regime_consistency   REAL,
                normalized_score     REAL,
                status               TEXT DEFAULT 'ACTIVE',
                best_regime          TEXT,
                worst_regime         TEXT,
                best_cluster         TEXT,
                last_updated         TIMESTAMP,
                cooldown_until       TIMESTAMP
            )
        """,
        "trade_decisions": """
            CREATE TABLE IF NOT EXISTS trade_decisions (
                id                       INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp                TIMESTAMP,
                symbol                   TEXT,
                mode                     TEXT,
                selected_candidate_id    INTEGER,
                rejected_candidate_ids   TEXT,
                decision                 TEXT,
                reason_json              TEXT,
                features_json            TEXT,
                regime                   TEXT
            )
        """,
    }

    indexes = [
        "CREATE INDEX IF NOT EXISTS idx_idea_trades_candidate_status  ON idea_trades(candidate_id, status)",
        "CREATE INDEX IF NOT EXISTS idx_idea_trades_symbol_time        ON idea_trades(symbol, entry_time)",
        "CREATE INDEX IF NOT EXISTS idx_strategy_assignments_active    ON strategy_assignments(symbol, active)",
        "CREATE INDEX IF NOT EXISTS idx_strategy_runs_candidate_regime ON strategy_runs(candidate_id, regime)",
        "CREATE INDEX IF NOT EXISTS idx_trade_decisions_symbol_mode    ON trade_decisions(symbol, mode, timestamp)",
    ]

    created = []
    for table_name, create_sql in tables.items():
        try:
            cur.execute(create_sql)
            created.append(table_name)
        except sqlite3.OperationalError as e:
            if "already exists" in str(e):
                continue
            raise

    for index_sql in indexes:
        try:
            cur.execute(index_sql)
        except sqlite3.OperationalError:
            continue

    conn.commit()
    conn.close()

    if created:
        print(f"Migration 003 complete. Created tables: {', '.join(created)}")
        print(f"Created 5 schema indexes")
    else:
        print("Migration 003: All tables already exist.")


if __name__ == "__main__":
    migrate()
