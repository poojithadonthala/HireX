from __future__ import annotations

import hashlib
import inspect as pyinspect
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import Engine, inspect, text
from sqlalchemy.engine import Connection

from ..database import Base, engine
from .. import assessment_models as _assessment_models  # register assessment tables
from .. import interview_models as _interview_models  # register interview tables
from .. import practice_models as _practice_models  # register practice interview tables


class MigrationError(RuntimeError):
    """Raised when the schema history is missing, inconsistent, or unsafe to apply."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Connection], None]


def _create_selected_tables(conn: Connection, names: set[str]) -> None:
    selected = [table for table in Base.metadata.sorted_tables if table.name in names]
    missing = names.difference(Base.metadata.tables)
    if missing:
        raise MigrationError(f"Migration references undefined tables: {', '.join(sorted(missing))}")
    Base.metadata.create_all(bind=conn, tables=selected, checkfirst=True)


def _add_user_columns(conn: Connection, columns: list[tuple[str, str]]) -> None:
    present = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info('users')").fetchall()}
    for name, sql_type in columns:
        if name not in present:
            conn.exec_driver_sql(f'ALTER TABLE users ADD COLUMN "{name}" {sql_type}')


def _add_table_columns(conn: Connection, table: str, columns: list[tuple[str, str]]) -> None:
    present = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info('{table}')").fetchall()}
    for name, sql_type in columns:
        if name not in present:
            conn.exec_driver_sql(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {sql_type}')


def _v1_core_tables(conn: Connection) -> None:
    _create_selected_tables(conn, {
        'users', 'jobs', 'applications', 'resumes', 'ats_results', 'password_reset_codes',
    })


def _v2_profile_fields_and_indexes(conn: Connection) -> None:
    _add_user_columns(conn, [
        ('department', 'VARCHAR(120)'), ('register_number', 'VARCHAR(80)'),
        ('profile_photo', 'VARCHAR(500)'), ('date_of_birth', 'DATE'),
        ('academic_year', 'VARCHAR(40)'), ('study_level', 'VARCHAR(20)'),
        ('branch', 'VARCHAR(120)'), ('department_description', 'TEXT'),
        ('about', 'TEXT'), ('address', 'TEXT'), ('section', 'VARCHAR(40)'),
        ('institution', 'VARCHAR(180)'), ('additional_email', 'VARCHAR(255)'),
        ('phone_number', 'VARCHAR(40)'), ('gender', 'VARCHAR(40)'),
        ('guardian_name', 'VARCHAR(160)'), ('admin_type', 'VARCHAR(30)'),
    ])
    conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_student_register_number ON users(register_number) WHERE role = 'student' AND register_number IS NOT NULL")
    conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_student_register_number_ci ON users(lower(register_number)) WHERE role = 'student' AND register_number IS NOT NULL")
    conn.exec_driver_sql('CREATE INDEX IF NOT EXISTS ix_users_department ON users(department)')
    conn.exec_driver_sql('CREATE INDEX IF NOT EXISTS ix_jobs_title ON jobs(title)')


def _v3_email_verification_and_google_identity(conn: Connection) -> None:
    _add_user_columns(conn, [
        ('email_verified', 'BOOLEAN NOT NULL DEFAULT 0'),
        ('google_sub', 'VARCHAR(255)'),
    ])
    conn.exec_driver_sql('CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL')
    _create_selected_tables(conn, {'email_verification_codes', 'oauth_login_states'})


def _v4_assessment_tables(conn: Connection) -> None:
    names = {name for name in Base.metadata.tables if name.startswith('assessment_')}
    _create_selected_tables(conn, names)


def _v5_interview_tables(conn: Connection) -> None:
    names = {name for name in Base.metadata.tables if name.startswith('interview_')}
    _create_selected_tables(conn, names)


def _v6_auth_abuse_and_session_revocation(conn: Connection) -> None:
    _add_user_columns(conn, [('token_version', 'INTEGER NOT NULL DEFAULT 0')])
    _create_selected_tables(conn, {'auth_rate_limits'})


def _v7_hiring_pipeline(conn: Connection) -> None:
    _add_table_columns(conn, 'applications', [
        ('decision', 'VARCHAR(20)'), ('decision_at', 'DATETIME'), ('decided_by', 'INTEGER REFERENCES users(id)'),
        ('phone', 'VARCHAR(40)'), ('experience_summary', 'TEXT'), ('cover_letter', 'TEXT'),
        ('portfolio_url', 'VARCHAR(500)'), ('availability', 'VARCHAR(120)'),
    ])
    _create_selected_tables(conn, {'hr_interviews', 'notifications'})



def _v8_assessment_coding_adaptive_monitoring(conn: Connection) -> None:
    _add_table_columns(conn, 'assessment_questions', [('coding_json', "TEXT DEFAULT '{}'")])
    _add_table_columns(conn, 'assessment_responses', [('evaluation_json', "TEXT DEFAULT '{}'")])
    _create_selected_tables(conn, {'assessment_attempt_events'})


def _v9_student_practice_interviews(conn: Connection) -> None:
    _create_selected_tables(conn, {'practice_interviews', 'practice_interview_turns'})


def _v10_account_suspension_and_interview_pause(conn: Connection) -> None:
    _add_user_columns(conn, [
        ('suspended_at', 'DATETIME'), ('suspended_reason', 'VARCHAR(500)'),
        ('suspended_by', 'INTEGER REFERENCES users(id)'),
    ])
    _add_table_columns(conn, 'interview_sessions', [
        ('paused_at', 'DATETIME'), ('paused_seconds', 'INTEGER NOT NULL DEFAULT 0'),
        ('pause_count', 'INTEGER NOT NULL DEFAULT 0'),
    ])


def _v11_interview_event_duration(conn: Connection) -> None:
    _add_table_columns(conn, 'interview_events', [('duration_seconds', 'INTEGER')])


MIGRATIONS = (
    Migration(1, 'core_tables', _v1_core_tables),
    Migration(2, 'profile_fields_and_indexes', _v2_profile_fields_and_indexes),
    Migration(3, 'email_verification_and_google_identity', _v3_email_verification_and_google_identity),
    Migration(4, 'assessment_tables', _v4_assessment_tables),
    Migration(5, 'interview_tables', _v5_interview_tables),
    Migration(6, 'auth_abuse_and_session_revocation', _v6_auth_abuse_and_session_revocation),
    Migration(7, 'hiring_pipeline', _v7_hiring_pipeline),
    Migration(8, 'assessment_coding_adaptive_monitoring', _v8_assessment_coding_adaptive_monitoring),
    Migration(9, 'student_practice_interviews', _v9_student_practice_interviews),
    Migration(10, 'account_suspension_and_interview_pause', _v10_account_suspension_and_interview_pause),
    Migration(11, 'interview_event_duration', _v11_interview_event_duration),
)
LATEST_VERSION = MIGRATIONS[-1].version


def _checksum(migration: Migration) -> str:
    return hashlib.sha256(pyinspect.getsource(migration.apply).encode('utf-8')).hexdigest()


def _ensure_version_table(conn: Connection) -> None:
    conn.exec_driver_sql(
        'CREATE TABLE IF NOT EXISTS schema_migrations ('
        'version INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, '
        'checksum VARCHAR(64) NOT NULL, applied_at VARCHAR(32) NOT NULL)'
    )


def current_version(target_engine: Engine = engine) -> int:
    inspector = inspect(target_engine)
    if 'schema_migrations' not in inspector.get_table_names():
        return 0
    with target_engine.connect() as conn:
        row = conn.execute(text('SELECT MAX(version) FROM schema_migrations')).scalar_one()
    return int(row or 0)


def run_migrations(target_engine: Engine = engine) -> int:
    """Apply every pending migration once, committing each version atomically."""
    with target_engine.begin() as conn:
        _ensure_version_table(conn)
        applied_rows = conn.execute(
            text('SELECT version, name, checksum FROM schema_migrations ORDER BY version')
        ).all()

    applied = {int(row.version): row for row in applied_rows}
    expected_versions = list(range(1, max(applied, default=0) + 1))
    if sorted(applied) != expected_versions:
        raise MigrationError('Schema migration history has a version gap; refusing to continue.')
    known = {migration.version: migration for migration in MIGRATIONS}
    if any(version not in known for version in applied):
        raise MigrationError('Database schema is newer than this application; refusing to continue.')
    for version, row in applied.items():
        migration = known[version]
        if row.name != migration.name or row.checksum != _checksum(migration):
            raise MigrationError(f'Migration history mismatch at version {version}; restore or repair the migration files.')

    for migration in MIGRATIONS:
        if migration.version in applied:
            continue
        with target_engine.begin() as conn:
            migration.apply(conn)
            conn.execute(
                text('INSERT INTO schema_migrations (version,name,checksum,applied_at) VALUES (:version,:name,:checksum,:applied_at)'),
                {
                    'version': migration.version,
                    'name': migration.name,
                    'checksum': _checksum(migration),
                    'applied_at': datetime.now(timezone.utc).isoformat(),
                },
            )
    return LATEST_VERSION
