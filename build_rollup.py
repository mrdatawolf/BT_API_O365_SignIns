"""Build or refresh the daily rollup tables that serve /errors/summary.

The rollup holds one row per (day, source) in daily_stats and one row per
(day, source, field, label) in daily_error_breakdowns, so any date-range
aggregate the dashboard needs becomes a lookup over a few hundred small rows
instead of a scan over millions of sign-in records. The results are exact,
including COUNT(DISTINCT ...) over a range, because distinct labels across a
range are the union of the per-day label sets.

Usage:
    python3 build_rollup.py [DB_PATH]                 # full rebuild
    python3 build_rollup.py [DB_PATH] --start 2026-06-01 [--end 2026-06-30]

DB_PATH defaults to $O365_SQLITE_DB, then Examples/O365logins.sqlite3.
Run it after an ETL batch (the PowerShell ETL also refreshes the rollup
itself, so this script is mainly for first-time builds on existing data).
Avoid running it while the ETL is mid-batch: both hold write locks.
"""
import argparse
import os
import sqlite3
import sys
import time
from pathlib import Path

SOURCES = ("Interactive", "NonInteractive")
ERROR_PREDICATE = "IFNULL(status_errorCode, 0) <> 0"

# field name in the rollup -> (label expression, example expression)
BREAKDOWN_FIELDS = {
    "failureReason": ("status_failureReason", "NULL"),
    "errorCode": ("CAST(status_errorCode AS TEXT)", "MAX(status_failureReason)"),
    "app": ("appDisplayName", "NULL"),
    "user": ("userPrincipalName", "NULL"),
    "country": ("location_countryOrRegion", "NULL"),
    "clientApp": ("clientAppUsed", "NULL"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_stats (
    day TEXT NOT NULL,
    source TEXT NOT NULL,
    total INTEGER NOT NULL,
    errors INTEGER NOT NULL,
    PRIMARY KEY (day, source)
);
CREATE TABLE IF NOT EXISTS daily_error_breakdowns (
    day TEXT NOT NULL,
    source TEXT NOT NULL,
    field TEXT NOT NULL,
    label TEXT,
    count INTEGER NOT NULL,
    example TEXT,
    PRIMARY KEY (day, source, field, label)
);
"""


def day_window(start: str | None, end: str | None) -> tuple[str, dict]:
    clauses = []
    params: dict = {}
    if start:
        clauses.append("createdDateTimeIso >= :lo")
        params["lo"] = start
    if end:
        clauses.append("createdDateTimeIso <= :hi || ' 23:59:59'")
        params["hi"] = end
    return (" AND ".join(clauses) or "1=1"), params


def rebuild(conn: sqlite3.Connection, start: str | None, end: str | None) -> None:
    where, params = day_window(start, end)
    day_clauses = []
    if start:
        day_clauses.append("day >= :lo")
    if end:
        day_clauses.append("day <= :hi")
    day_where = " AND ".join(day_clauses) or "1=1"

    conn.executescript(SCHEMA)
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM daily_stats WHERE {day_where}", params)
    conn.execute(f"DELETE FROM daily_error_breakdowns WHERE {day_where}", params)

    for table in SOURCES:
        t0 = time.perf_counter()
        conn.execute(
            f"INSERT INTO daily_stats (day, source, total, errors) "
            f"SELECT substr(createdDateTimeIso, 1, 10), '{table}', COUNT(*), "
            f"SUM({ERROR_PREDICATE}) "
            f"FROM {table} WHERE {where} GROUP BY substr(createdDateTimeIso, 1, 10)",
            params,
        )
        # stage the (small) error subset once, then aggregate it per field,
        # so the big table is scanned twice instead of once per field
        conn.execute("DROP TABLE IF EXISTS temp.err_rows")
        conn.execute(
            f"CREATE TEMP TABLE err_rows AS "
            f"SELECT substr(createdDateTimeIso, 1, 10) AS day, "
            f"status_failureReason, status_errorCode, appDisplayName, "
            f"userPrincipalName, location_countryOrRegion, clientAppUsed "
            f"FROM {table} WHERE {where} AND {ERROR_PREDICATE}",
            params,
        )
        for field, (expr, example) in BREAKDOWN_FIELDS.items():
            conn.execute(
                f"INSERT INTO daily_error_breakdowns (day, source, field, label, count, example) "
                f"SELECT day, '{table}', '{field}', {expr}, COUNT(*), {example} "
                f"FROM err_rows GROUP BY day, {expr}"
            )
        conn.execute("DROP TABLE temp.err_rows")
        print(f"  {table}: {time.perf_counter() - t0:.1f}s")
    conn.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", nargs="?", default=None, help="path to the sqlite database")
    parser.add_argument("--start", default=None, help="first day to rebuild (YYYY-MM-DD); omit for full rebuild")
    parser.add_argument("--end", default=None, help="last day to rebuild (YYYY-MM-DD)")
    args = parser.parse_args()

    db_path = Path(
        args.db
        or os.environ.get("O365_SQLITE_DB")
        or Path(__file__).resolve().parent / "Examples/O365logins.sqlite3"
    )
    if not db_path.exists():
        print(f"database not found: {db_path}", file=sys.stderr)
        return 1

    scope = f"{args.start or 'beginning'} .. {args.end or 'end'}" if (args.start or args.end) else "full rebuild"
    print(f"Rolling up {db_path} ({scope})")
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        t0 = time.perf_counter()
        rebuild(conn, args.start, args.end)
        stats = conn.execute("SELECT COUNT(*) FROM daily_stats").fetchone()[0]
        bds = conn.execute("SELECT COUNT(*) FROM daily_error_breakdowns").fetchone()[0]
        print(f"done in {time.perf_counter() - t0:.1f}s — {stats} daily_stats rows, {bds} breakdown rows")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
