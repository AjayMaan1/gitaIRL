"""
Migration: Add Phase 0 columns to paper_trades table

Adds:
- trade_type: Intraday vs Swing (allows force-close at EOD)
- shadow_data: JSON of shadow model decisions
- learning_metadata: JSON of entry params, VIX, window

Run: python migrate_db.py
"""

from sqlalchemy import Column, String
from core.database import engine, Base
from core.models import PaperTrade


def migrate():
    """Apply migration: add missing columns to paper_trades."""
    with engine.connect() as conn:
        # Check if columns already exist
        inspector = conn.inspect(conn)
        table_name = 'paper_trades'
        existing_columns = [col['name'] for col in inspector.get_columns(table_name)]

        print(f"Current columns in {table_name}: {existing_columns}")

        # Add trade_type if missing
        if 'trade_type' not in existing_columns:
            print("Adding trade_type column...")
            conn.execute('ALTER TABLE paper_trades ADD COLUMN trade_type VARCHAR;')
            print("✓ trade_type added")

        # Add shadow_data if missing
        if 'shadow_data' not in existing_columns:
            print("Adding shadow_data column...")
            conn.execute('ALTER TABLE paper_trades ADD COLUMN shadow_data TEXT;')
            print("✓ shadow_data added")

        # Add learning_metadata if missing
        if 'learning_metadata' not in existing_columns:
            print("Adding learning_metadata column...")
            conn.execute('ALTER TABLE paper_trades ADD COLUMN learning_metadata TEXT;')
            print("✓ learning_metadata added")

        conn.commit()
        print("\n✓ Migration complete!")


if __name__ == "__main__":
    # Ensure tables exist first
    Base.metadata.create_all(bind=engine)
    print("Base tables created/verified.\n")
    migrate()
