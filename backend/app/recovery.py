from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .database import engine

MANIFEST_NAME = 'hirex-backup-manifest.json'
FORMAT_VERSION = 1


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_integrity(path: Path) -> None:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f'Database file is missing or unsafe: {path}')
    uri = path.resolve().as_uri() + '?mode=ro'
    connection = sqlite3.connect(uri, uri=True)
    try:
        result = connection.execute('PRAGMA integrity_check').fetchone()
    finally:
        connection.close()
    if not result or result[0] != 'ok':
        raise ValueError('SQLite integrity check failed.')


def _upload_files(directory: Path) -> list[Path]:
    if directory.is_symlink():
        raise ValueError('Uploads path must not be a symbolic link.')
    if not directory.exists():
        return []
    if not directory.is_dir():
        raise ValueError('Uploads path must be a regular directory, not a symlink.')
    files = []
    for root, dirs, names in os.walk(directory, followlinks=False):
        root_path = Path(root)
        for name in list(dirs):
            if (root_path / name).is_symlink():
                raise ValueError('Uploads backup does not support symbolic links.')
        for name in names:
            path = root_path / name
            if path.is_symlink() or not path.is_file():
                raise ValueError('Uploads backup accepts regular files only.')
            files.append(path)
    return sorted(files, key=lambda item: item.relative_to(directory).as_posix())


def backup_database_and_uploads(database_path: Path, uploads_path: Path, destination: Path) -> Path:
    """Create a consistent SQLite snapshot and a hash-verified copy of uploads."""
    database_path = Path(database_path).absolute()
    uploads_path = Path(uploads_path).absolute()
    if database_path.is_symlink():
        raise ValueError('Database path must not be a symbolic link.')
    destination = Path(destination).absolute()
    if not database_path.is_file():
        raise FileNotFoundError('Configured SQLite database does not exist.')
    if destination.exists():
        raise FileExistsError('Backup destination already exists; backups are never overwritten.')
    try:
        destination.resolve().relative_to(uploads_path)
    except ValueError:
        pass
    else:
        raise ValueError('Backup destination cannot be inside the uploads directory.')

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.hirex-backup-', dir=destination.parent))
    try:
        database_copy = staging / 'hirex.db'
        source = sqlite3.connect(database_path.as_uri() + '?mode=ro', uri=True)
        target = sqlite3.connect(database_copy)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        _sqlite_integrity(database_copy)

        uploads_copy = staging / 'uploads'
        entries = []
        for source_file in _upload_files(uploads_path):
            relative = source_file.relative_to(uploads_path)
            copied = uploads_copy / relative
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, copied)
            entries.append({'path': relative.as_posix(), 'sha256': _sha256(copied), 'size': copied.stat().st_size})
        manifest = {
            'format_version': FORMAT_VERSION,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'database_file': 'hirex.db',
            'database_sha256': _sha256(database_copy),
            'uploads_present': uploads_path.exists(),
            'uploads': entries,
        }
        (staging / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        os.replace(staging, destination)
        return destination
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _verified_backup(backup_path: Path) -> tuple[Path, dict, list[tuple[PurePosixPath, Path]]]:
    backup_path = Path(backup_path).absolute()
    if backup_path.is_symlink() or not backup_path.is_dir():
        raise ValueError('Backup directory is missing or unsafe.')
    backup_path = backup_path.resolve()
    manifest_path = backup_path / MANIFEST_NAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError('Backup manifest is missing.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('format_version') != FORMAT_VERSION or manifest.get('database_file') != 'hirex.db':
        raise ValueError('Unsupported backup format.')
    database_copy = backup_path / 'hirex.db'
    if database_copy.is_symlink():
        raise ValueError('Backup database file must not be a symbolic link.')
    if _sha256(database_copy) != manifest.get('database_sha256'):
        raise ValueError('Backup database checksum mismatch.')
    _sqlite_integrity(database_copy)

    entries = manifest.get('uploads')
    if not isinstance(entries, list):
        raise ValueError('Backup upload manifest is invalid.')
    expected_paths = set()
    verified_uploads = []
    for entry in entries:
        relative = PurePosixPath(str(entry.get('path', '')))
        if relative.is_absolute() or not relative.parts or any(part in {'', '.', '..'} for part in relative.parts):
            raise ValueError('Backup contains an unsafe upload path.')
        if relative in expected_paths:
            raise ValueError('Backup contains duplicate upload paths.')
        expected_paths.add(relative)
        source_file = backup_path / 'uploads' / Path(*relative.parts)
        resolved = source_file.resolve()
        try:
            resolved.relative_to((backup_path / 'uploads').resolve())
        except ValueError as exc:
            raise ValueError('Backup upload path escapes its source directory.') from exc
        if source_file.is_symlink() or not source_file.is_file():
            raise ValueError('Backup upload file is missing or unsafe.')
        if source_file.stat().st_size != entry.get('size') or _sha256(source_file) != entry.get('sha256'):
            raise ValueError('Backup upload checksum mismatch.')
        verified_uploads.append((relative, source_file))

    actual_paths = {
        PurePosixPath(path.relative_to(backup_path / 'uploads').as_posix())
        for path in _upload_files(backup_path / 'uploads')
    } if manifest.get('uploads_present') else set()
    if actual_paths != expected_paths:
        raise ValueError('Backup upload contents do not match the manifest.')
    if not manifest.get('uploads_present') and (backup_path / 'uploads').exists():
        raise ValueError('Backup upload directory is inconsistent with its manifest.')
    return database_copy, manifest, verified_uploads


def restore_database_and_uploads(backup_path: Path, database_path: Path, uploads_path: Path, *, confirm: bool = False) -> Path | None:
    """Restore a verified backup; an explicit confirmation is required."""
    if not confirm:
        raise PermissionError('Restore requires explicit confirmation.')
    database_path = Path(database_path).absolute()
    uploads_path = Path(uploads_path).absolute()
    if database_path.is_symlink() or uploads_path.is_symlink():
        raise ValueError('Restore targets must not be symbolic links.')
    database_copy, manifest, uploads = _verified_backup(Path(backup_path))
    database_path.parent.mkdir(parents=True, exist_ok=True)
    uploads_path.parent.mkdir(parents=True, exist_ok=True)

    rollback_dir = None
    if database_path.exists() or uploads_path.exists():
        rollback_dir = database_path.parent / f'hirex-pre-restore-{uuid.uuid4().hex}'
        backup_database_and_uploads(database_path, uploads_path, rollback_dir)

    db_stage_dir = Path(tempfile.mkdtemp(prefix='.hirex-restore-db-', dir=database_path.parent))
    uploads_stage_dir = Path(tempfile.mkdtemp(prefix='.hirex-restore-uploads-', dir=uploads_path.parent))
    new_uploads = uploads_stage_dir / 'uploads'
    old_uploads = None
    try:
        staged_database = db_stage_dir / database_path.name
        shutil.copy2(database_copy, staged_database)
        _sqlite_integrity(staged_database)
        if manifest.get('uploads_present'):
            new_uploads.mkdir()
            for relative, source_file in uploads:
                destination = new_uploads / Path(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, destination)
        if uploads_path.exists():
            old_uploads = uploads_path.parent / f'.{uploads_path.name}.pre-restore-{uuid.uuid4().hex}'
            os.replace(uploads_path, old_uploads)
        if manifest.get('uploads_present'):
            os.replace(new_uploads, uploads_path)
        try:
            for suffix in ('-wal', '-shm'):
                sidecar = Path(str(database_path) + suffix)
                if sidecar.exists() and sidecar.stat().st_size:
                    raise RuntimeError('Non-empty SQLite WAL sidecars exist. Stop the API and checkpoint the database before restore.')
                sidecar.unlink(missing_ok=True)
            os.replace(staged_database, database_path)
        except Exception:
            if uploads_path.exists():
                shutil.rmtree(uploads_path)
            if old_uploads and old_uploads.exists():
                os.replace(old_uploads, uploads_path)
            raise
        if old_uploads and old_uploads.exists():
            shutil.rmtree(old_uploads)
        return rollback_dir
    finally:
        shutil.rmtree(db_stage_dir, ignore_errors=True)
        shutil.rmtree(uploads_stage_dir, ignore_errors=True)


def _configured_paths() -> tuple[Path, Path]:
    if engine.url.get_backend_name() != 'sqlite' or not engine.url.database or engine.url.database == ':memory:':
        raise RuntimeError('Backup and restore require a file-backed SQLite database.')
    return Path(engine.url.database).resolve(), Path(__file__).resolve().parents[1] / 'uploads'


def main() -> int:
    parser = argparse.ArgumentParser(description='HireX SQLite backup and recovery')
    commands = parser.add_subparsers(dest='command', required=True)
    backup = commands.add_parser('backup', help='create a non-overwriting database and uploads backup')
    backup.add_argument('destination', type=Path)
    restore = commands.add_parser('restore', help='restore a verified backup; stops the API first')
    restore.add_argument('backup_directory', type=Path)
    restore.add_argument('--confirm', action='store_true', help='required to replace current database and uploads')
    args = parser.parse_args()
    database_path, uploads_path = _configured_paths()
    if args.command == 'backup':
        created = backup_database_and_uploads(database_path, uploads_path, args.destination)
        print(f'Backup created and verified: {created}')
    else:
        rollback = restore_database_and_uploads(args.backup_directory, database_path, uploads_path, confirm=args.confirm)
        print(f'Restore completed. Previous state backup: {rollback or "none"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
