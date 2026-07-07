# O365 Sign-In Trend API

A read-only SQLite-backed API for Office 365 sign-in data, built for internal trend analysis.

## What it exposes

- `/` redirects to the built-in dashboard
- `/dashboard/` — error-trend dashboard (see below)
- `/dashboard/reports.html` — filterable sign-in report with CSV export
- `/health`
- `/meta` — data date range and per-table row counts
- `/signins` with date-range filtering, paging (`order=asc|desc`), and optional
  filters including `errors_only` and `status_error_code`
- `/signins/{id}` for a single record
- `/summary` for aggregated trend metrics and top categories
- `/errors/summary` — failure-focused aggregates: daily failed/total counts plus
  top failure reasons, error codes, apps, users, countries, and client apps

## Dashboard & reports

`web/` contains a dependency-free HTML/JS dashboard served by the API itself.
The **Dashboard** page defaults to the last 3 months (anchored to the newest
data, via `/meta`) and shows KPI tiles, a failed-sign-ins-per-day trend, and
top-10 breakdowns; clicking a bar deep-links into the **Reports** page with
that filter applied. Reports supports date range, source, errors-only,
failure-reason/app/user/domain/error-code filters, row expansion for full
record details, and CSV export (first 1,000 matching rows). Both pages follow
the system light/dark theme.

### Daily rollup tables

`/errors/summary` is served from two pre-aggregated tables — `daily_stats`
(per day/source totals and error counts) and `daily_error_breakdowns` (per
day/source error counts by failure reason, error code, app, user, country,
and client app). Results are exact and answer in milliseconds regardless of
date range; without the rollup a 3-month query scans millions of rows and
takes ~20 seconds. If the rollup tables are missing the endpoint transparently
falls back to scanning the raw tables, so the API works either way.

- **First-time build on an existing database** (run when the ETL is idle —
  both need the write lock):

```bash
python3 build_rollup.py /path/to/O365logins.sqlite3
```

- **Kept fresh automatically**: `Examples/InsertJsonData.ps1` re-aggregates
  exactly the days each ETL batch touched, after inserting.
- `build_rollup.py --start YYYY-MM-DD [--end YYYY-MM-DD]` rebuilds a specific
  window if you ever backfill data outside the ETL.

## Run locally

1. Install dependencies

```bash
python3 -m pip install -r requirements.txt
```

2. Start it with a helper script

- `./start_api.sh` (Linux) / `start_api.bat` (Windows) — run the API +
  dashboard server in the foreground, using `.env` for the database path and
  the `DASHBOARD_IP` / `DASHBOARD_PORT` bind address.
- `./start_dashboard.sh` / `start_dashboard.bat` — start the server if it
  isn't already running (in the background on Linux, in its own window on
  Windows), then open the dashboard in your default browser.

Or start uvicorn by hand:

```bash
# Recommended on Debian: run the uvicorn module via python
python3 -m uvicorn api:app --host 0.0.0.0 --port 8000

# Alternative: use gunicorn with the Uvicorn worker (production-ready)
# (requires `gunicorn` and `uvicorn` to be installed)
gunicorn -k uvicorn.workers.UvicornWorker -w 4 api:app -b 0.0.0.0:8000
```

3. Open the docs

- http://127.0.0.1:8000/docs
- http://127.0.0.1:8000/redoc

## Configuration

The default SQLite database path is `Examples/O365logins.sqlite3`.

You can override it with an environment variable:

```bash
export O365_SQLITE_DB=Examples/O365logins.sqlite3
```

## Notes

- The API is intentionally read-only.
- `summary` returns daily counts and top failure/app/country/client app breakdowns.

## Database schema requirement

The API filters and sorts on a `createdDateTimeIso` column (ISO 8601 text,
`YYYY-MM-DD HH:MM:SS`) that must exist and be indexed in both the
`Interactive` and `NonInteractive` tables. Without it, date-filtered queries
would have to parse the legacy `MM/DD/YYYY HH:MM:SS` `createdDateTime` text on
every row, which takes minutes per request at production data volumes.

- New databases: `Examples/InsertJsonData.ps1` creates and populates the
  column (and its index) automatically.
- Existing databases built by the old ETL: upgrade once with

```bash
sqlite3 /path/to/O365logins.sqlite3 < deploy/migrate_add_createdDateTimeIso.sql
```

The migration backfills the column from `createdDateTime`, indexes it, and
drops the redundant duplicate indexes on `id`. Expect several minutes on a
multi-gigabyte database; run it off-hours and keep a backup.

## Debian 13 notes

- On Debian 13 the `uvicorn` console script may not be available on PATH for your Python environment. Use the module form instead:

```bash
python3 -m uvicorn api:app --host 0.0.0.0 --port 8000
```

- For production on Debian we recommend running behind `gunicorn` using the Uvicorn worker:

```bash
gunicorn -k uvicorn.workers.UvicornWorker -w 4 api:app -b 0.0.0.0:8000
```

- To run as a service, copy the provided systemd unit file and enable it (example below).

### Systemd unit (example)

Copy `deploy/o365-signin-api.service` to `/etc/systemd/system/` then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now o365-signin-api.service
sudo journalctl -u o365-signin-api.service -f
```

Edit the `User`, `Group`, and `WorkingDirectory` fields in the unit file to match your environment.
