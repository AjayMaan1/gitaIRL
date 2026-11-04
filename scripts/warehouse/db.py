#!/usr/bin/env python3
"""
Warehouse connection + migrations (HLD §4.3, §5.2).

Single DuckDB file, one writer at a time. Jobs are run by the scheduler one at a time per resource
(HLD §10), so the lock below is a safety net against accidental overlap (e.g. a manual run while a
cron job is mid-write), not the primary concurrency control.

    from warehouse import connect
    with connect() as con:
        con.execute("select * from v_post_outcomes")

CLI:
    python3 scripts/warehouse/db.py migrate     # apply any pending migration
    python3 scripts/warehouse/db.py status
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = Path(os.environ.get("GITA_OUTPUT_DIR", PROJECT_ROOT / "output")).resolve()
WAREHOUSE_PATH = Path(os.environ.get("GITA_WAREHOUSE_PATH", PROJECT_ROOT / "scripts" / "data" / "warehouse.duckdb"))
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
LOCK_PATH = WAREHOUSE_PATH.with_suffix(".lock")


class WarehouseUnavailable(RuntimeError):
    """duckdb isn't installed, or the file is locked by another job. Callers (collectors) should
    treat this as "try again next tick", never as a reason to relax a fidelity or publish check."""


@contextlib.contextmanager
def _file_lock(timeout: float = 30.0):
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + timeout
    fd = None
    while time.time() < deadline:
        try:
            fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            break
        except FileExistsError:
            time.sleep(0.2)
    if fd is None:
        raise WarehouseUnavailable(f"could not acquire {LOCK_PATH} within {timeout}s")
    try:
        yield
    finally:
        os.close(fd)
        LOCK_PATH.unlink(missing_ok=True)


def _migrations() -> List[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def apply_migrations(con) -> List[str]:
    con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (filename TEXT PRIMARY KEY, applied_at TIMESTAMP DEFAULT current_timestamp)")
    applied = {r[0] for r in con.execute("SELECT filename FROM schema_migrations").fetchall()}
    newly = []
    for path in _migrations():
        if path.name in applied:
            continue
        con.execute(path.read_text())
        con.execute("INSERT INTO schema_migrations (filename) VALUES (?)", [path.name])
        newly.append(path.name)
    return newly


@contextlib.contextmanager
def connect(read_only: bool = False) -> Iterator[Any]:
    try:
        import duckdb
    except ImportError as e:
        raise WarehouseUnavailable("duckdb is not installed (pip install duckdb)") from e
    WAREHOUSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if read_only:
        con = duckdb.connect(str(WAREHOUSE_PATH), read_only=True)
        try:
            yield con
        finally:
            con.close()
        return
    with _file_lock():
        con = duckdb.connect(str(WAREHOUSE_PATH))
        try:
            apply_migrations(con)
            yield con
        finally:
            con.close()


def upsert(con, table: str, row: Dict[str, Any], key_cols: List[str]) -> None:
    """Generic append-or-replace by primary key, JSON-encoding dict/list values. DuckDB doesn't have
    a universal UPSERT across versions, so this does DELETE+INSERT inside the caller's transaction,
    which is correct (if slightly blunt) for our append-mostly tables."""
    cols = list(row.keys())
    vals = [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in row.values()]
    where = " AND ".join(f"{k} = ?" for k in key_cols)
    con.execute(f"DELETE FROM {table} WHERE {where}", [row[k] for k in key_cols])
    placeholders = ", ".join(["?"] * len(cols))
    con.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})", vals)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["migrate", "status"])
    args = ap.parse_args()
    if args.cmd == "migrate":
        with connect() as con:
            newly = apply_migrations(con)
        print(f"applied {len(newly)} migration(s): {', '.join(newly) or '(none pending)'}")
    elif args.cmd == "status":
        with connect() as con:
            tables = con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='main' ORDER BY 1").fetchall()
            print(f"warehouse: {WAREHOUSE_PATH}")
            for (t,) in tables:
                n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                print(f"  {t:<24} {n} row(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
