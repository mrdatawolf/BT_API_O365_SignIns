import os
import sqlite3
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DB_PATH = Path(os.environ.get("O365_SQLITE_DB", "Examples/O365logins.sqlite3"))
if not DB_PATH.is_absolute():
    DB_PATH = Path(__file__).resolve().parent / DB_PATH

CORS_ORIGINS = os.environ.get("API_CORS_ORIGINS", "*").split(",")

SOURCES = ("Interactive", "NonInteractive")

# Real table columns returned by the API. `createdDateTimeIso` is populated by
# the ETL (or deploy/migrate_add_createdDateTimeIso.sql) and indexed, so all
# date filtering and ordering goes through it; `source` is added per query arm.
SIGNIN_COLUMNS = [
    "id",
    "createdDateTime",
    "createdDateTimeIso",
    "userDisplayName",
    "userPrincipalName",
    "userId",
    "appDisplayName",
    "appId",
    "ipAddress",
    "clientAppUsed",
    "status_errorCode",
    "status_failureReason",
    "status_additionalDetails",
    "location_city",
    "location_state",
    "location_countryOrRegion",
    "isInteractive",
    "riskState",
    "userType",
    "servicePrincipalName",
    "resourceDisplayName",
    "sessionId",
]

app = FastAPI(title="O365 Sign-In Trend API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def get_db():
    if not DB_PATH.exists():
        raise HTTPException(status_code=503, detail=f"SQLite database not found at {DB_PATH}")

    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    # wait out brief ETL write locks instead of failing immediately
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
    finally:
        conn.close()


def source_tables(source: str) -> tuple[str, ...]:
    return SOURCES if source == "All" else (source,)


# errorCode 0 = successful sign-in; anything else is a failure
ERROR_PREDICATE = "IFNULL(status_errorCode, 0) <> 0"


def signin_union(select_fields: str, clauses: list[str], sources: tuple[str, ...], arm_tail: str = "") -> str:
    """Build a UNION ALL over the per-source tables with the WHERE applied
    inside each arm, so SQLite can use each table's indexes directly."""
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    arms = [
        f"SELECT {select_fields}, '{s}' AS source FROM {s}{where}{arm_tail}"
        for s in sources
    ]
    return " UNION ALL ".join(f"SELECT * FROM ({arm})" for arm in arms)


def build_filters(
    start: Optional[date] = None,
    end: Optional[date] = None,
    status_failure_reason: Optional[str] = None,
    app_display_name: Optional[str] = None,
    client_app_used: Optional[str] = None,
    user_display_name: Optional[str] = None,
    domain_name: Optional[str] = None,
    user_principal_name: Optional[str] = None,
    errors_only: bool = False,
    status_error_code: Optional[int] = None,
) -> tuple[list[str], dict]:
    clauses: list[str] = []
    params: dict = {}
    if start:
        clauses.append("createdDateTimeIso >= :start")
        params["start"] = start.isoformat()
    if end:
        clauses.append("createdDateTimeIso <= :end")
        params["end"] = end.isoformat() + " 23:59:59"
    if status_failure_reason:
        clauses.append("status_failureReason LIKE :failure_reason")
        params["failure_reason"] = f"%{status_failure_reason}%"
    if app_display_name:
        clauses.append("appDisplayName LIKE :app_display_name")
        params["app_display_name"] = f"%{app_display_name}%"
    if client_app_used:
        clauses.append("clientAppUsed LIKE :client_app_used")
        params["client_app_used"] = f"%{client_app_used}%"
    if user_display_name:
        clauses.append("userDisplayName LIKE :user_display_name")
        params["user_display_name"] = f"%{user_display_name}%"
    if domain_name:
        clauses.append("userPrincipalName LIKE :domain_name")
        params["domain_name"] = f"%@{domain_name}%"
    if user_principal_name:
        clauses.append("userPrincipalName LIKE :user_principal_name")
        params["user_principal_name"] = f"%{user_principal_name}%"
    if status_error_code is not None:
        clauses.append("status_errorCode = :status_error_code")
        params["status_error_code"] = status_error_code
    if errors_only:
        clauses.append(ERROR_PREDICATE)
    return clauses, params


class SigninOut(BaseModel):
    id: str
    createdDateTime: Optional[str]
    createdDateTimeIso: Optional[str]
    source: str
    userDisplayName: Optional[str]
    userPrincipalName: Optional[str]
    userId: Optional[str]
    appDisplayName: Optional[str]
    appId: Optional[str]
    ipAddress: Optional[str]
    clientAppUsed: Optional[str]
    status_errorCode: Optional[int]
    status_failureReason: Optional[str]
    status_additionalDetails: Optional[str]
    location_city: Optional[str]
    location_state: Optional[str]
    location_countryOrRegion: Optional[str]
    isInteractive: Optional[int]
    riskState: Optional[str]
    userType: Optional[str]
    servicePrincipalName: Optional[str]
    resourceDisplayName: Optional[str]
    sessionId: Optional[str]


class CountRow(BaseModel):
    label: Optional[str]
    count: int


class DailyCountRow(BaseModel):
    day: str
    count: int


class CodeCountRow(BaseModel):
    code: int
    count: int
    example_reason: Optional[str]


class DailyErrorRow(BaseModel):
    day: str
    total: int
    errors: int


class ErrorSummaryOut(BaseModel):
    total_signins: int
    total_errors: int
    error_rate: float
    distinct_users_affected: int
    distinct_error_codes: int
    distinct_failure_reasons: int
    daily: list[DailyErrorRow]
    top_failure_reasons: list[CountRow]
    top_error_codes: list[CodeCountRow]
    top_apps: list[CountRow]
    top_users: list[CountRow]
    top_countries: list[CountRow]
    top_client_apps: list[CountRow]


class MetaOut(BaseModel):
    min_day: Optional[str]
    max_day: Optional[str]
    interactive_records: int
    noninteractive_records: int


class SummaryOut(BaseModel):
    total_records: int
    interactive_records: int
    noninteractive_records: int
    distinct_failure_reasons: int
    distinct_ip_addresses: int
    distinct_users: int
    distinct_apps: int
    daily_counts: list[DailyCountRow]
    top_failure_reasons: list[CountRow]
    top_apps: list[CountRow]
    top_countries: list[CountRow]
    top_client_apps: list[CountRow]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/signins", response_model=list[SigninOut])
def list_signins(
    response: Response,
    start: Optional[date] = None,
    end: Optional[date] = None,
    source: str = Query("All", pattern="^(All|Interactive|NonInteractive)$"),
    status_failure_reason: Optional[str] = None,
    app_display_name: Optional[str] = None,
    client_app_used: Optional[str] = None,
    user_display_name: Optional[str] = None,
    domain_name: Optional[str] = None,
    user_principal_name: Optional[str] = None,
    errors_only: bool = False,
    status_error_code: Optional[int] = None,
    order: str = Query("asc", pattern="^(asc|desc)$"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: sqlite3.Connection = Depends(get_db),
):
    clauses, params = build_filters(
        start,
        end,
        status_failure_reason,
        app_display_name,
        client_app_used,
        user_display_name,
        domain_name,
        user_principal_name,
        errors_only,
        status_error_code,
    )
    sources = source_tables(source)

    total_union = signin_union("COUNT(*) AS n", clauses, sources)
    total = db.execute(f"SELECT SUM(n) FROM ({total_union})", params).fetchone()[0]
    response.headers["X-Total-Count"] = str(total)

    # Each arm pre-sorts on the indexed createdDateTimeIso and stops at
    # limit + offset rows, so the outer sort only sees a page-sized slice
    # per table instead of the full dataset.
    direction = "DESC" if order == "desc" else "ASC"
    select_fields = ", ".join(SIGNIN_COLUMNS)
    union = signin_union(
        select_fields, clauses, sources, f" ORDER BY createdDateTimeIso {direction} LIMIT :inner_n"
    )
    query = f"SELECT * FROM ({union}) ORDER BY createdDateTimeIso {direction} LIMIT :limit OFFSET :offset"
    rows = db.execute(
        query, {**params, "inner_n": limit + offset, "limit": limit, "offset": offset}
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/signins/{signin_id}", response_model=SigninOut)
def get_signin(signin_id: str, db: sqlite3.Connection = Depends(get_db)) -> dict:
    select_fields = ", ".join(SIGNIN_COLUMNS)
    union = signin_union(select_fields, ["id = :id"], SOURCES, " LIMIT 1")
    row = db.execute(f"SELECT * FROM ({union}) LIMIT 1", {"id": signin_id}).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="signin record not found")
    return dict(row)


@app.get("/meta", response_model=MetaOut)
def meta(db: sqlite3.Connection = Depends(get_db)) -> MetaOut:
    """Date range and row counts, so clients can anchor default filters to the data."""
    lo = hi = None
    counts = {}
    for table in SOURCES:
        row = db.execute(
            f"SELECT MIN(createdDateTimeIso), MAX(createdDateTimeIso), COUNT(*) FROM {table}"
        ).fetchone()
        counts[table] = row[2]
        if row[0] and (lo is None or row[0] < lo):
            lo = row[0]
        if row[1] and (hi is None or row[1] > hi):
            hi = row[1]
    return MetaOut(
        min_day=lo[:10] if lo else None,
        max_day=hi[:10] if hi else None,
        interactive_records=counts["Interactive"],
        noninteractive_records=counts["NonInteractive"],
    )


def rollup_available(db: sqlite3.Connection) -> bool:
    row = db.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' "
        "AND name IN ('daily_stats', 'daily_error_breakdowns')"
    ).fetchone()
    return row[0] == 2


def errors_summary_from_rollup(
    db: sqlite3.Connection, start: Optional[date], end: Optional[date], source: str
) -> ErrorSummaryOut:
    """Serve /errors/summary from the pre-aggregated daily rollup tables
    (built by build_rollup.py / maintained by the ETL) — exact results in
    milliseconds instead of a scan over the raw sign-in rows."""
    clauses: list[str] = []
    params: dict = {}
    if start:
        clauses.append("day >= :lo")
        params["lo"] = start.isoformat()
    if end:
        clauses.append("day <= :hi")
        params["hi"] = end.isoformat()
    if source != "All":
        clauses.append("source = :src")
        params["src"] = source
    where = " AND ".join(clauses) or "1=1"

    totals = db.execute(
        f"SELECT IFNULL(SUM(total), 0), IFNULL(SUM(errors), 0) FROM daily_stats WHERE {where}",
        params,
    ).fetchone()
    total_signins, total_errors = int(totals[0]), int(totals[1])

    daily_rows = db.execute(
        f"SELECT day, SUM(total), SUM(errors) FROM daily_stats WHERE {where} "
        f"GROUP BY day ORDER BY day DESC LIMIT 400", params
    ).fetchall()
    daily = [DailyErrorRow(day=r[0], total=r[1], errors=r[2]) for r in daily_rows][::-1]

    def distinct(field: str) -> int:
        return db.execute(
            f"SELECT COUNT(DISTINCT label) FROM daily_error_breakdowns "
            f"WHERE {where} AND field = :field", {**params, "field": field}
        ).fetchone()[0]

    def top(field: str, limit: int = 10) -> list:
        return db.execute(
            f"SELECT label, SUM(count) AS n, MAX(example) FROM daily_error_breakdowns "
            f"WHERE {where} AND field = :field GROUP BY label ORDER BY n DESC LIMIT :top_n",
            {**params, "field": field, "top_n": limit},
        ).fetchall()

    return ErrorSummaryOut(
        total_signins=total_signins,
        total_errors=total_errors,
        error_rate=(total_errors / total_signins) if total_signins else 0.0,
        distinct_users_affected=distinct("user"),
        distinct_error_codes=distinct("errorCode"),
        distinct_failure_reasons=distinct("failureReason"),
        daily=daily,
        top_failure_reasons=[CountRow(label=r[0], count=r[1]) for r in top("failureReason")],
        top_error_codes=[
            CodeCountRow(code=int(r[0]), count=r[1], example_reason=r[2]) for r in top("errorCode")
        ],
        top_apps=[CountRow(label=r[0], count=r[1]) for r in top("app")],
        top_users=[CountRow(label=r[0], count=r[1]) for r in top("user")],
        top_countries=[CountRow(label=r[0], count=r[1]) for r in top("country")],
        top_client_apps=[CountRow(label=r[0], count=r[1]) for r in top("clientApp")],
    )


@app.get("/errors/summary", response_model=ErrorSummaryOut)
def errors_summary(
    start: Optional[date] = None,
    end: Optional[date] = None,
    source: str = Query("All", pattern="^(All|Interactive|NonInteractive)$"),
    db: sqlite3.Connection = Depends(get_db),
) -> ErrorSummaryOut:
    if rollup_available(db):
        return errors_summary_from_rollup(db, start, end, source)

    clauses, params = build_filters(start, end)
    sources = source_tables(source)
    error_clauses = clauses + [ERROR_PREDICATE]

    totals_union = signin_union(
        f"userPrincipalName, status_errorCode, status_failureReason, ({ERROR_PREDICATE}) AS is_err",
        clauses,
        sources,
    )
    totals = db.execute(
        f"SELECT COUNT(*) AS total, "
        f"SUM(is_err) AS errors, "
        f"COUNT(DISTINCT CASE WHEN is_err THEN userPrincipalName END) AS users_affected, "
        f"COUNT(DISTINCT CASE WHEN is_err THEN status_errorCode END) AS distinct_codes, "
        f"COUNT(DISTINCT CASE WHEN is_err THEN status_failureReason END) AS distinct_reasons "
        f"FROM ({totals_union})",
        params,
    ).fetchone()
    total_signins = int(totals[0])
    total_errors = int(totals[1] or 0)

    daily_union = signin_union(
        f"substr(createdDateTimeIso, 1, 10) AS day, ({ERROR_PREDICATE}) AS is_err", clauses, sources
    )
    daily_rows = db.execute(
        f"SELECT day, COUNT(*) AS total, SUM(is_err) AS errors FROM ({daily_union}) "
        f"GROUP BY day ORDER BY day DESC LIMIT :daily_n",
        {**params, "daily_n": 400},
    ).fetchall()
    daily = [DailyErrorRow(day=r[0], total=r[1], errors=r[2] or 0) for r in daily_rows][::-1]

    def breakdown(field: str, limit: int = 10) -> list[CountRow]:
        union = signin_union(field, error_clauses, sources)
        rows = db.execute(
            f"SELECT {field} AS label, COUNT(*) AS count FROM ({union}) "
            f"GROUP BY {field} ORDER BY count DESC LIMIT :top_n",
            {**params, "top_n": limit},
        ).fetchall()
        return [CountRow(label=row[0], count=row[1]) for row in rows]

    codes_union = signin_union("status_errorCode, status_failureReason", error_clauses, sources)
    code_rows = db.execute(
        f"SELECT status_errorCode, COUNT(*) AS count, MAX(status_failureReason) AS example "
        f"FROM ({codes_union}) GROUP BY status_errorCode ORDER BY count DESC LIMIT :top_n",
        {**params, "top_n": 10},
    ).fetchall()

    return ErrorSummaryOut(
        total_signins=total_signins,
        total_errors=total_errors,
        error_rate=(total_errors / total_signins) if total_signins else 0.0,
        distinct_users_affected=int(totals[2]),
        distinct_error_codes=int(totals[3]),
        distinct_failure_reasons=int(totals[4]),
        daily=daily,
        top_failure_reasons=breakdown("status_failureReason"),
        top_error_codes=[
            CodeCountRow(code=r[0], count=r[1], example_reason=r[2]) for r in code_rows
        ],
        top_apps=breakdown("appDisplayName"),
        top_users=breakdown("userPrincipalName"),
        top_countries=breakdown("location_countryOrRegion"),
        top_client_apps=breakdown("clientAppUsed"),
    )


@app.get("/summary", response_model=SummaryOut)
def summary(
    start: Optional[date] = None,
    end: Optional[date] = None,
    source: str = Query("All", pattern="^(All|Interactive|NonInteractive)$"),
    db: sqlite3.Connection = Depends(get_db),
) -> SummaryOut:
    clauses, params = build_filters(start, end)
    sources = source_tables(source)

    # Arms select only the columns each aggregate needs, keeping the
    # materialized union as narrow as possible.
    count_union = signin_union(
        "status_failureReason, ipAddress, userPrincipalName, appDisplayName", clauses, sources
    )
    count_query = (
        f"SELECT COUNT(*) AS total, "
        f"SUM(source = 'Interactive') AS interactive_records, "
        f"SUM(source = 'NonInteractive') AS noninteractive_records, "
        f"COUNT(DISTINCT status_failureReason) AS distinct_failure_reasons, "
        f"COUNT(DISTINCT ipAddress) AS distinct_ip_addresses, "
        f"COUNT(DISTINCT userPrincipalName) AS distinct_users, "
        f"COUNT(DISTINCT appDisplayName) AS distinct_apps "
        f"FROM ({count_union})"
    )
    counts = db.execute(count_query, params).fetchone()

    def breakdown(field: str, limit: int = 10) -> list[CountRow]:
        union = signin_union(field, clauses, sources)
        query = (
            f"SELECT {field} AS label, COUNT(*) AS count FROM ({union}) "
            f"GROUP BY {field} ORDER BY count DESC LIMIT :top_n"
        )
        rows = db.execute(query, {**params, "top_n": limit}).fetchall()
        return [CountRow(label=row[0], count=row[1]) for row in rows]

    def daily_counts(limit: int = 31) -> list[DailyCountRow]:
        union = signin_union("substr(createdDateTimeIso, 1, 10) AS day", clauses, sources)
        query = (
            f"SELECT day, COUNT(*) AS count FROM ({union}) "
            f"GROUP BY day ORDER BY day DESC LIMIT :daily_n"
        )
        rows = db.execute(query, {**params, "daily_n": limit}).fetchall()
        return [DailyCountRow(day=row[0], count=row[1]) for row in rows][::-1]

    return SummaryOut(
        total_records=int(counts[0]),
        interactive_records=int(counts[1] or 0),
        noninteractive_records=int(counts[2] or 0),
        distinct_failure_reasons=int(counts[3]),
        distinct_ip_addresses=int(counts[4]),
        distinct_users=int(counts[5]),
        distinct_apps=int(counts[6]),
        daily_counts=daily_counts(),
        top_failure_reasons=breakdown("status_failureReason"),
        top_apps=breakdown("appDisplayName"),
        top_countries=breakdown("location_countryOrRegion"),
        top_client_apps=breakdown("clientAppUsed"),
    )


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/dashboard/")


app.mount(
    "/dashboard",
    StaticFiles(directory=Path(__file__).resolve().parent / "web", html=True),
    name="dashboard",
)
