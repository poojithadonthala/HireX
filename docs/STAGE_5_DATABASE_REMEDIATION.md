# Stage 5 — Database migration, backup and recovery

Date: 2026-12-13

## Scope

Implemented repeatable additive SQLite migrations and a verified database-plus-uploads backup/restore utility. Existing user and candidate records are preserved by additive schema changes. No database behavior for authentication, ATS scoring, or frontend was intentionally changed. All runtime verification used disposable backend copies and synthetic databases/files; `backend/hirex.db`, workspace uploads, and environment files were excluded.

## Changes

- `backend/app/migrations/runner.py` introduces ordered schema versions 1–5: core tables; profile columns/indexes; email verification and Google identity; assessment tables; interview tables. It stores migration name/checksum/time, rejects gaps, checksum drift and unknown future versions, and commits each migration with its history record.
- Legacy user rows are retained. Added profile values are nullable; Stage 4 `email_verified` is `NOT NULL DEFAULT 0`, so existing accounts safely require verification instead of being silently trusted. A synthetic legacy-user migration confirmed the email and role remain and the new field is false.
- `backend/app/migrate.py` provides explicit `upgrade`, `current`, and `seed-catalog` commands. API import no longer creates/upgrades schema or seeds question catalog. Fresh database initialization is an explicit command.
- `HIREX_DATABASE_URL` selects a file-backed SQLite URL for isolated or deployment use. Other database engines are explicitly rejected.
- `backend/app/recovery.py` uses SQLite's online backup API, integrity checks, upload-file hashes and a manifest; it refuses overwrite, symlinks, corrupt/mismatched backups, and unconfirmed restore. A restore of existing state first creates a recovery backup.
- The operator procedure and limits are in [Database backup and restore](DATABASE_BACKUP_RESTORE.md); setup instructions are in [README](../README.md).

## Verification evidence

- Migration/recovery suite: **7/7 passed** on an isolated disposable backend copy with synthetic legacy/current SQLite schemas and synthetic upload files.
- Covered fresh migration, repeat upgrade with unchanged history, legacy row preservation and unverified default, failed migration retry after resolving duplicate data, checksum mismatch refusal, backup/restore content recovery and pre-restore snapshot, corrupt/unconfirmed restore rejection, and backup overwrite refusal.
- Legacy migration failure was verified to leave v2 unrecorded; after synthetic duplicate register data was corrected, rerunning completed without losing either user row.
- The backup/restore test confirmed restored synthetic DB values and file bytes and verified the automatically created pre-restore backup.
- Final cross-stage regression run: **67/67 passed** (Stage 5 7, Stage 4 11, Stage 1 HTTP 9, Stage 1 route 10, CSV security 3, assessment 8, ATS correctness 6, project-aware scoring 6, account/admin 7). Tests ran in an isolated copy with copied test-only HTTP client dependencies; the copy and synthetic DB/files were removed afterward.
- CLI smoke checks passed against a disposable file-backed SQLite path: importing `app.main` created no database; upgrade twice and current returned version 5; backup and confirmed restore recovered the synthetic database and upload file.
- `git diff --check` passed. Existing Git line-ending notices are informational.
- No real SMTP/provider, candidate file, workspace database, or configured production path was used. No dependency was installed.

## Limitations and remaining risks

- No migration downgrade is provided. Recovery is the rollback path.
- Current migration history is introduced at version 1 even for a pre-existing schema; migration logic checks/adds the known columns and tables, but does not comprehensively certify all legacy constraints or foreign-key integrity.
- Unique register-number index creation intentionally stops if legacy students contain duplicate register numbers; resolve records under an approved data policy and retry. The failing transaction does not record the migration as applied.
- SQLite online backup is database-consistent, but upload copying can race with writes. Stop the API to capture a paired snapshot. Restore also requires a stopped API and refuses non-empty WAL/SHM sidecars.
- The manifest checksum is for accidental corruption detection, not authenticity. Encryption, access control, off-site copies, retention, scheduling and recovery objectives remain deployment responsibilities.
- No production database or uploads were inspected; no production restore drill or RPO/RTO claim is made.
