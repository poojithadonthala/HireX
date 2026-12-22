"""Synthetic migration and backup/restore regression tests."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

from app.database import Base
from app.migrations.runner import LATEST_VERSION, MigrationError, current_version, run_migrations
from app.recovery import (
    backup_database_and_uploads,
    restore_database_and_uploads,
)


def read_value(database, query, params=()):
    connection=sqlite3.connect(database)
    try: return connection.execute(query,params).fetchone()[0]
    finally: connection.close()


class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')

    def tearDown(self):
        self.engine.dispose()

    def test_fresh_upgrade_creates_ordered_schema_and_is_repeatable(self):
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        first_rows = self._migration_rows()
        self.assertEqual([row[0] for row in first_rows], list(range(1, LATEST_VERSION + 1)))
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        self.assertEqual(self._migration_rows(), first_rows)
        tables = set(inspect(self.engine).get_table_names())
        self.assertIn('email_verification_codes', tables)
        self.assertIn('oauth_login_states', tables)
        self.assertIn('assessment_exams', tables)
        self.assertIn('interview_sessions', tables)
        self.assertIn('auth_rate_limits', tables)
        self.assertIn('hr_interviews', tables)
        self.assertIn('notifications', tables)

    def test_existing_user_data_is_preserved_and_email_verification_defaults_false(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role,register_number) VALUES (91,'Synthetic Legacy','legacy@example.com','hash-placeholder','admin','LEGACY-91')")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        with self.engine.connect() as conn:
            row = conn.execute(text('SELECT id,name,email,role,register_number,email_verified,google_sub,token_version FROM users WHERE id=91')).one()
        self.assertEqual(tuple(row), (91, 'Synthetic Legacy', 'legacy@example.com', 'admin', 'LEGACY-91', 0, None, 0))

    def test_hiring_pipeline_migration_keeps_existing_applications(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql('CREATE TABLE jobs (id INTEGER PRIMARY KEY, title VARCHAR(160), description TEXT, minimum_score INTEGER, required_skills TEXT, optional_skills TEXT, active BOOLEAN, created_by INTEGER, created_at DATETIME)')
            conn.exec_driver_sql("CREATE TABLE applications (id INTEGER PRIMARY KEY, student_id INTEGER, job_id INTEGER, status VARCHAR(40), current_stage VARCHAR(40), created_at DATETIME)")
            conn.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role) VALUES (5,'Synthetic Student','s@example.com','hash','student')")
            conn.exec_driver_sql("INSERT INTO jobs (id,title,description,minimum_score,required_skills,optional_skills,active,created_by) VALUES (7,'Role','d',60,'Python','',1,5)")
            conn.exec_driver_sql("INSERT INTO applications (id,student_id,job_id,status,current_stage) VALUES (11,5,7,'Qualified','Aptitude Assessment')")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        columns = {column['name'] for column in inspect(self.engine).get_columns('applications')}
        self.assertTrue({'decision', 'decision_at', 'decided_by', 'phone', 'experience_summary', 'cover_letter', 'portfolio_url', 'availability'} <= columns)
        self.assertTrue({'hr_interviews', 'notifications'} <= set(inspect(self.engine).get_table_names()))
        with self.engine.connect() as conn:
            row = conn.execute(text('SELECT status,current_stage,decision,phone FROM applications WHERE id=11')).one()
        self.assertEqual(tuple(row), ('Qualified', 'Aptitude Assessment', None, None))

    def test_assessment_upgrade_migration_keeps_existing_questions(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql('CREATE TABLE assessment_questions (id INTEGER PRIMARY KEY, prompt TEXT, category VARCHAR(80), subject_id INTEGER, topic_id INTEGER, difficulty VARCHAR(16), question_type VARCHAR(24), options_json TEXT, correct_answer_json TEXT, explanation TEXT, concept TEXT, rubric_json TEXT, marks FLOAT, negative_marks FLOAT, tolerance FLOAT, source VARCHAR(20), fingerprint VARCHAR(64), version INTEGER, active BOOLEAN, created_by INTEGER, created_at DATETIME, updated_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO assessment_questions (id,prompt,difficulty,question_type,options_json,correct_answer_json,marks,fingerprint,active) VALUES (4,'Synthetic legacy question','easy','single_choice','[]','\"A\"',1,'fp',1)")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        self.assertIn('coding_json', {column['name'] for column in inspect(self.engine).get_columns('assessment_questions')})
        self.assertIn('evaluation_json', {column['name'] for column in inspect(self.engine).get_columns('assessment_responses')})
        self.assertIn('assessment_attempt_events', set(inspect(self.engine).get_table_names()))
        with self.engine.connect() as conn:
            row = conn.execute(text('SELECT prompt,question_type,coding_json FROM assessment_questions WHERE id=4')).one()
        self.assertEqual(tuple(row), ('Synthetic legacy question', 'single_choice', '{}'))

    def test_practice_interview_migration_adds_tables_and_keeps_users(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role) VALUES (9,'Synthetic Student','practice.migration@example.test','x','student')")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        self.assertTrue({'practice_interviews', 'practice_interview_turns'} <= set(inspect(self.engine).get_table_names()))
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text('SELECT name FROM users WHERE id=9')).scalar_one(), 'Synthetic Student')

    def test_suspension_and_pause_migration_keeps_existing_rows(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role) VALUES (12,'Synthetic Student','suspend.migration@example.test','x','student')")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        self.assertTrue({'suspended_at', 'suspended_reason', 'suspended_by'} <= {column['name'] for column in inspect(self.engine).get_columns('users')})
        self.assertTrue({'paused_at', 'paused_seconds', 'pause_count'} <= {column['name'] for column in inspect(self.engine).get_columns('interview_sessions')})
        with self.engine.connect() as conn:
            self.assertEqual(tuple(conn.execute(text('SELECT name,suspended_at FROM users WHERE id=12')).one()), ('Synthetic Student', None))

    def test_event_length_is_added_to_existing_interview_events(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql('CREATE TABLE interview_events (id VARCHAR(36) PRIMARY KEY, session_id VARCHAR(36), event_type VARCHAR(40), occurred_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO interview_events (id,session_id,event_type,occurred_at) VALUES ('e-1','s-1','page_hidden','2026-01-01 10:00:00')")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT event_type,duration_seconds FROM interview_events WHERE id='e-1'")).one()
        self.assertEqual(tuple(row), ('page_hidden', None))

    def test_pause_columns_are_added_to_an_existing_interview_table(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql('CREATE TABLE interview_sessions (id VARCHAR(36) PRIMARY KEY, application_id INTEGER, candidate_id INTEGER, created_by INTEGER, interview_type VARCHAR(20), scheduled_at DATETIME, duration_minutes INTEGER, grace_minutes INTEGER, status VARCHAR(20), context_json TEXT, created_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO interview_sessions (id,application_id,candidate_id,created_by,interview_type,scheduled_at,duration_minutes,grace_minutes,status,context_json) VALUES ('s-1',1,1,1,'technical','2026-01-01 10:00:00',30,2,'completed','{}')")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT status,paused_at,paused_seconds,pause_count FROM interview_sessions WHERE id='s-1'")).one()
        self.assertEqual(tuple(row), ('completed', None, 0, 0))

    def test_failed_unique_index_migration_does_not_record_partial_version_and_can_retry(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), register_number VARCHAR(80), created_at DATETIME)')
            conn.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role,register_number) VALUES (1,'Synthetic One','one@example.com','hash','student','DUP-1')")
            conn.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role,register_number) VALUES (2,'Synthetic Two','two@example.com','hash','student','DUP-1')")
        with self.assertRaises(Exception):
            run_migrations(self.engine)
        self.assertEqual(current_version(self.engine), 1)
        with self.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE users SET register_number='DUP-2' WHERE id=2")
        self.assertEqual(run_migrations(self.engine), LATEST_VERSION)
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text('SELECT COUNT(*) FROM users')).scalar_one(), 2)

    def test_migration_checksum_mismatch_refuses_to_continue(self):
        run_migrations(self.engine)
        with self.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE schema_migrations SET checksum='tampered' WHERE version=1")
        with self.assertRaises(MigrationError):
            run_migrations(self.engine)

    def _migration_rows(self):
        with self.engine.connect() as conn:
            return conn.execute(text('SELECT version,name,checksum,applied_at FROM schema_migrations ORDER BY version')).all()


class DatabaseRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='hirex-recovery-test-')
        self.root = Path(self.temp.name)
        self.database = self.root / 'app' / 'hirex.db'
        self.uploads = self.root / 'app' / 'uploads'
        self.database.parent.mkdir(parents=True)
        conn=sqlite3.connect(self.database)
        try:
            conn.execute('CREATE TABLE synthetic_records (id INTEGER PRIMARY KEY, value TEXT NOT NULL)')
            conn.execute("INSERT INTO synthetic_records VALUES (1,'before-backup')")
            conn.commit()
        finally: conn.close()
        (self.uploads / 'synthetic').mkdir(parents=True)
        (self.uploads / 'synthetic' / 'resume.txt').write_text('synthetic upload snapshot', encoding='utf-8')
        self.backup = self.root / 'backups' / 'snapshot-001'

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_and_restore_recover_db_and_upload_snapshot(self):
        backup_database_and_uploads(self.database, self.uploads, self.backup)
        conn=sqlite3.connect(self.database)
        try:
            conn.execute("UPDATE synthetic_records SET value='after-backup' WHERE id=1")
            conn.commit()
        finally: conn.close()
        (self.uploads / 'synthetic' / 'resume.txt').write_text('changed after backup', encoding='utf-8')
        (self.uploads / 'extra.txt').write_text('not in snapshot', encoding='utf-8')

        rollback = restore_database_and_uploads(self.backup, self.database, self.uploads, confirm=True)

        self.assertEqual(read_value(self.database,'SELECT value FROM synthetic_records WHERE id=1'),'before-backup')
        self.assertEqual((self.uploads / 'synthetic' / 'resume.txt').read_text(encoding='utf-8'), 'synthetic upload snapshot')
        self.assertFalse((self.uploads / 'extra.txt').exists())
        self.assertTrue(rollback.is_dir())
        self.assertTrue((rollback / 'hirex.db').is_file())

    def test_unconfirmed_or_corrupt_restore_leaves_live_files_untouched(self):
        backup_database_and_uploads(self.database, self.uploads, self.backup)
        with self.assertRaises(PermissionError):
            restore_database_and_uploads(self.backup, self.database, self.uploads)
        (self.backup / 'uploads' / 'synthetic' / 'resume.txt').write_text('corrupt snapshot', encoding='utf-8')
        with self.assertRaises(ValueError):
            restore_database_and_uploads(self.backup, self.database, self.uploads, confirm=True)
        self.assertEqual(read_value(self.database,'SELECT value FROM synthetic_records WHERE id=1'),'before-backup')
        self.assertEqual((self.uploads / 'synthetic' / 'resume.txt').read_text(encoding='utf-8'), 'synthetic upload snapshot')

    def test_backup_never_overwrites_an_existing_destination(self):
        backup_database_and_uploads(self.database, self.uploads, self.backup)
        with self.assertRaises(FileExistsError):
            backup_database_and_uploads(self.database, self.uploads, self.backup)
        manifest = json.loads((self.backup / 'hirex-backup-manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['format_version'], 1)
        self.assertEqual(len(manifest['uploads']), 1)


if __name__ == '__main__':
    unittest.main()
