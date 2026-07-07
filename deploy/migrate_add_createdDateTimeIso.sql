-- One-time migration for an existing O365logins.sqlite3 database.
-- Adds a stored createdDateTimeIso column (ISO 8601, sortable/indexable),
-- backfills it from the legacy MM/DD/YYYY HH:MM:SS createdDateTime text,
-- indexes it, and drops the redundant id indexes (id is already the PRIMARY KEY).
--
-- New databases created by Examples/InsertJsonData.ps1 already have this
-- column and index; this script is only for upgrading a database that was
-- populated by the old ETL.
--
-- Usage (run off-hours; the UPDATE rewrites every row, so expect several
-- minutes and temporary disk usage roughly the size of the database):
--   sqlite3 /path/to/O365logins.sqlite3 < migrate_add_createdDateTimeIso.sql

PRAGMA journal_mode = OFF;   -- speed over crash-safety; if interrupted, restore from backup or re-run ETL
PRAGMA synchronous = OFF;

ALTER TABLE Interactive ADD COLUMN createdDateTimeIso TEXT;
UPDATE Interactive SET createdDateTimeIso =
    substr(createdDateTime, 7, 4) || '-' || substr(createdDateTime, 1, 2) || '-' ||
    substr(createdDateTime, 4, 2) || ' ' || substr(createdDateTime, 12, 8);
CREATE INDEX IF NOT EXISTS idx_Interactive_createdDateTimeIso ON Interactive (createdDateTimeIso);

ALTER TABLE NonInteractive ADD COLUMN createdDateTimeIso TEXT;
UPDATE NonInteractive SET createdDateTimeIso =
    substr(createdDateTime, 7, 4) || '-' || substr(createdDateTime, 1, 2) || '-' ||
    substr(createdDateTime, 4, 2) || ' ' || substr(createdDateTime, 12, 8);
CREATE INDEX IF NOT EXISTS idx_NonInteractive_createdDateTimeIso ON NonInteractive (createdDateTimeIso);

-- id is the PRIMARY KEY (sqlite_autoindex covers it); these duplicates only waste space and write time.
DROP INDEX IF EXISTS idx_id;
DROP INDEX IF EXISTS idx_int_id;
DROP INDEX IF EXISTS idx_id_Interactive;
DROP INDEX IF EXISTS idx_nonint_id;
DROP INDEX IF EXISTS idx_id_NonInteractive;

VACUUM;  -- reclaim space from the dropped indexes
