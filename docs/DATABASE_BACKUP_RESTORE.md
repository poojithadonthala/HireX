# HireX database backup and restore

HireX uses a versioned SQLite migration history. Back up the database and local upload directory together. The recovery command makes a SQLite online-backup snapshot, checks its integrity, copies regular upload files, and writes a SHA-256 manifest. It refuses to overwrite an existing backup.

## Before operating

- Use a restricted backup destination outside the repository and outside `backend/uploads`.
- Protect the destination with filesystem permissions and encryption at rest. The tool does not encrypt its output.
- Stop the API for restore. For a backup that must pair uploads and DB state at one moment, stop the API during backup too.
- Use the same configured `HIREX_DATABASE_URL` when invoking migration and recovery commands. If unset, the default is `backend/hirex.db`.

## Upgrade schema

From `backend` with the project environment active:

```powershell
python -m app.migrate current
python -m app.migrate upgrade
python -m app.migrate current
```

The upgrade runs ordered additive SQLite migrations and records their source checksums in `schema_migrations`. Each migration and its history row commit together. Re-running upgrade is safe. A changed applied migration, version gap, future schema version, or failed DDL stops the upgrade. There is no automatic downgrade; restore a verified pre-upgrade backup if recovery is required. Existing accounts get `email_verified = 0` when the Stage 4 field is added; they must complete the existing verification flow before login.

## Create and verify a backup

```powershell
python -m app.recovery backup 'D:\ProtectedBackups\HireX\snapshot-YYYY-MM-DD'
```

The destination contains `hirex.db`, `uploads/` (when the source directory exists), and `hirex-backup-manifest.json`. Backup files include sensitive account data and candidate uploads. The manifest detects accidental corruption or mismatch; it is not a digital signature against a party able to rewrite both backup and manifest. Retention, off-site replication, encryption, and scheduled backups must be provided by the deployment environment.

## Restore

Stop the API and ensure no other process has the SQLite database open. Then:

```powershell
python -m app.recovery restore 'D:\ProtectedBackups\HireX\snapshot-YYYY-MM-DD' --confirm
python -m app.migrate upgrade
python -m app.migrate current
```

Restore validates the manifest, file hashes, and SQLite integrity before replacing data. `--confirm` is required. If a current database or upload directory exists, the command first creates a non-overwriting `hirex-pre-restore-<id>` backup beside the configured database. Restore refuses symbolic links and active non-empty WAL/SHM sidecars; stop the API and resolve the SQLite state before retrying. Start the API only after checking the resulting version and application health.

## Limits

- Tests exercise synthetic local SQLite databases and synthetic files; they do not establish a production recovery time or recovery point objective.
- Database snapshotting is SQLite-consistent. Upload copying is not transactional with database writes, so quiesce the API for a point-in-time paired backup.
- The utility supports local file-backed SQLite and regular upload files only. It rejects symbolic links; it does not migrate between database engines.
- Existing databases created outside this migration history are upgraded by inspecting available columns and adding missing fields/tables. The runner does not infer the provenance or validate every historical record relationship. Resolve duplicate student register numbers before upgrading because the uniqueness index intentionally fails safely when duplicates exist.
