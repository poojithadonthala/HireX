# Phase 2 — Database Audit

**Classification:** source-only. No database file was opened, queried, copied, migrated, backed up, or modified. No test/app import was run. Findings describe schema/configuration code, not the contents or exact schema of the valuable workspace DB.

## Configuration and safety

| Finding | Classification | Evidence |
|---|---|---|
| Database path is derived from module path and fixed to SQLite `backend/hirex.db`; `DB_URL` is a constant, not environment input. | VERIFIED · HIGH | `backend/app/database.py:6–8` |
| Engine sets `check_same_thread=False`; no explicit pool, timeout, busy-timeout, WAL or `PRAGMA foreign_keys=ON` configuration is present. | VERIFIED | `database.py:7–8` |
| `SessionLocal` disables autoflush/autocommit; `get_db` yields and closes sessions. | VERIFIED | `database.py:9–14` |
| `main.py` import calls `Base.metadata.create_all`, `migrate_schema`, then assessment seed. | VERIFIED · HIGH | `main.py:21–24` |
| Existing schema upgrade is manual SQLite `PRAGMA table_info(users)` plus additive `ALTER TABLE users` and index creation; no Alembic/version table/history. | VERIFIED · HIGH | `database.py:43–53` |
| Existing-table changes outside listed `users` columns/indexes are not migrated by `create_all`; a fresh install may create tables, but that is not a general migration strategy. | VERIFIED · HIGH | `database.py:43–53`, `main.py:21–22` |
| No database backup/export/restore tool, scheduled backup or retention procedure was found. | NOT IMPLEMENTED in repo | Source/file inventory; deployment process UNKNOWN |

Running even an ordinary import of `app.main` is a write-capable operation. Do not use the workspace database for tests. Existing user data state is not known and was not inspected.

## Tables and relationships

`Base.metadata` covers core, assessment and interview model classes. Types below summarize source definitions; database-level enforcement remains dependent on DB dialect/configuration.

| Table / model | Keys, relationships and notable constraints/indexes |
|---|---|
| `users` (`User`) | Integer PK; unique/indexed email; password hash; role, department, registration number, photo path, student profile fields, `admin_type`, created time. Most fields nullable according to model. Startup migration creates case-insensitive partial unique register-number indexes for students plus department index. Email uniqueness is DB unique but case-insensitive behavior is application normalization, not a lower(email) unique index. |
| `password_reset_codes` | Integer PK; indexed email; code HMAC hash, expiry, attempts, created time. No user FK, email uniqueness, or expiry index. Concurrent issue requests can create multiple rows because no unique email constraint or atomic cooldown claim is declared. |
| `jobs` | Integer PK; title, description, threshold, newline skills, active, `created_by` FK to user, created time; startup index on title. No uniqueness constraint for title. |
| `applications` | Integer PK; indexed `student_id` FK and `job_id` FK; status/stage/timestamp; relationships to User/Job and one-to-one ORM Resume/ATSResult. No DB unique constraint `(student_id,job_id)`; route's prior lookup prevents normal duplicates but concurrent submissions can race. |
| `resumes` | Integer PK; student FK; unique application FK; filename, local path, extracted text, timestamp. No explicit index on `student_id`; application uniqueness protects one current resume per application. |
| `ats_results` | Integer PK; unique application FK; score, JSON text details, qualification status, timestamp. One stored analysis row per application. |
| `assessment_subjects` | PK; unique/indexed name; category/description/active/timestamp. |
| `assessment_topics` | PK; subject FK `ON DELETE CASCADE`, nullable parent self-FK `ON DELETE SET NULL`; unique subject/name. |
| `assessment_questions` | PK; optional subject/topic FKs `ON DELETE SET NULL`; prompt/category/difficulty/type, JSON-text answers/options/rubric, marks/tolerance, source, fingerprint index, version/active/creator/timestamps. Fingerprint index is not unique; duplicate prevention relies on service validation. |
| `assessment_exams` | PK; configuration/status/scheduling/audience fields; optional job FK `ON DELETE SET NULL`; creator FK; index `(status, starts_at, ends_at)`. |
| `assessment_exam_questions` | PK; exam FK `ON DELETE CASCADE`, optional question FK `ON DELETE SET NULL`; unique exam/position; question snapshot stored as text JSON. |
| `assessment_assignments` | PK; exam/user FKs `ON DELETE CASCADE`, assigned-by FK; unique exam/user. |
| `assessment_attempts` | PK; exam/user FKs; indexes `(exam,status)` and `(user,started_at)`; scores/status/times/result JSON. No unique exam/user constraint because multiple attempts are permitted by business limit. |
| `assessment_responses` | PK; attempt FK `ON DELETE CASCADE`, exam-question FK; unique attempt/question; answer/result/grade/time data. |
| `interview_sessions` | String UUID PK; application/candidate/creator FKs; schedule/type/status/duration/grace/context JSON/local video path/consent/start/completion/review notes; indexes on application, candidate, creator, scheduled time and status. No explicit delete policy on core FKs. |
| `interview_turns` | String UUID PK; session FK `ON DELETE CASCADE`; unique session/sequence; nullable unique response id; question, competency, coverage/answer/evaluation JSON text and timestamps. |
| `interview_events` | String UUID PK; session FK `ON DELETE CASCADE`; event type/timestamp. |

Fields and exact mapped SQL types are authoritative in `backend/app/database.py`, `assessment_models.py`, and `interview_models.py`.

## Referential integrity and delete behavior

- Several assessment/interview FKs declare `ondelete`, but the SQLite engine setup does not issue `PRAGMA foreign_keys=ON`. SQLite normally leaves FK enforcement disabled per connection unless enabled. Thus declared cascade/set-null semantics cannot be assumed to run. This is a **SECURITY/DATA-INTEGRITY RISK**, not runtime-confirmed against this DB.
- SQLAlchemy model relationships are limited: core `Application` relates to User/Job/Resume/ATSResult; there are no ORM `cascade=` settings. Assessment/interview tables use FKs but no ORM relationships were declared in these model files.
- Deleting a draft exam with no attempts uses ORM `db.delete(exam)` and depends on exam-question/assignment cascade semantics (`assessment_api.py:923–933`). If foreign keys are off and no explicit cleanup is performed, associated rows may be orphaned. Verify only on disposable isolated DB before changing behavior.
- Job removal deactivates rather than deletes, and assessment question deletion deactivates; these avoid some FK cascade needs.
- No account deletion endpoint exists in inspected route list. Retention/deletion of a person's related resume, attempts, interviews and media has no implemented lifecycle.

## Constraints, uniqueness and race windows

**Strengths verified:** DB uniqueness for email and one resume/ATS result per application; partial lower(register_number) uniqueness for students; assessment subject/topic/question-position/assignment/response uniqueness; attempt and interview query indexes; request-level duplicate checks.

**Gaps / risks:**

1. `Application(student_id, job_id)` has no unique index. `/api/applications` checks for an existing row then inserts; parallel requests can both pass and create duplicates. `BUG · MEDIUM` (`main.py:223–230`, `database.py:76–88`).
2. Password-reset email code records have only a non-unique index. Two requests can pass a 60-second query simultaneously; there is no atomic unique-row claim. Reset can then have ambiguous `.first()` behavior. `SECURITY RISK · MEDIUM` (`main.py:135–149`, `database.py:55–62`).
3. Student registration email values are casefolded before insert, so ordinary calls are normalized; DB unique email itself is case-sensitive on SQLite and not a lower(email) unique index. Direct DB writes or future alternate writer can bypass normalization. `PARTIALLY VERIFIED`.
4. Signup duplicate checking is query-then-insert. DB unique email catches same normalized value and is translated to 409; register-number case-insensitive partial index catches concurrent duplicates if SQLite FK/unique index creation succeeded. A preexisting duplicate set can cause startup migration/index creation to fail; actual DB contents unknown.
5. Question `fingerprint` index is non-unique, so service duplicate checks are raceable; an identical prompt can be inserted concurrently unless deeper validation/database transaction behavior prevents it.

## Nullability/defaults and data consistency

- Most identifiers are integer or string primary keys. `created_at` uses Python `datetime.utcnow` defaults, and SQLAlchemy `DateTime` is generally naive. Interview times are normalized to UTC-naive on schedule and serialized with `Z`; consistency with other stored datetimes should be validated in tests.
- Many mapped columns lack DB `nullable=False` even where request/UI makes values required. Constraints such as account completeness are mainly API-layer rules, so direct writes can store incomplete records.
- Role/admin_type are unconstrained strings; no DB enum/check constraint limits them. `require_admin` only checks exact role string `admin`; public signup hardcodes `student`, CLI sets admin.
- Question/exam statuses, categories and types are strings with most valid values enforced in helper logic, not DB CHECK constraints.
- JSON payloads are stored as `Text`; DB cannot validate JSON structure.
- Resume local path and interview video path are DB strings; filesystem and DB updates are separate transactions.

## Query performance and result sizes

- Candidate listing is paginated at 25 default / 100 max. Interview list caps 250; assessment mine caps 100; attempts 200; admin attempts and interview analytics cap at 1000; question bank caps 500.
- `/api/jobs`, `/api/applications/my`, subject list, admin exam list, student list and question CSV / assessment CSV have unbounded or only report-level reads; large deployments can return/load large result sets.
- `app_json` lazy-loads student/job/result/resume relationships while iterating collections. Candidate directory additionally runs per-student application count/latest-analysis queries. This is a likely N+1/query-volume risk; no query profiling executed.
- `admin/analytics` materializes all matching application records and Python-aggregates; no pagination/SQL aggregation. Assessment analytics and interview analytics load up to all attempts per exam / latest 1000 sessions and turns.
- Search filters use SQLAlchemy expressions and are not raw SQL; `%`/`_` in a `LIKE` search behave as wildcards. Date range order is not explicitly checked.

## Transactions and session cleanup

- Generator dependency closes each DB session in `finally`. This is a verified positive.
- Commits are explicit in route methods; only some IntegrityErrors are converted to controlled errors. There is no common transaction helper. Most uncaught commit exceptions will become a 500 response; verify on an isolated test DB.
- Assessment helper `_submit_attempt` commits itself, while caller routes also sometimes commit later; nested service/handler transaction boundaries are not uniform.
- No explicit `rollback()` in a common exception handler; session close should roll back uncommitted SQLAlchemy work, but the app does not ensure coordinated rollback of filesystem changes.
- Startup migration runs in `engine.begin()` transaction, but create_all and seeding happen in separate steps. A failure after partial setup can leave tables/indexes/catalog partially initialized.

## Migration and operational safety

- No Alembic or equivalent migration files/dependency discovered. `migrate_schema()` is hardcoded to SQLite PRAGMA and only adds listed `users` columns/indexes. It is non-portable and not versioned/reversible.
- `create_all()` does not alter existing tables. Adding/changing fields in assessment/interview/core models is not automatically migrated on an existing installation.
- No DB URL override makes it difficult to safely run migrations/tests on a copy without import manipulation. Do not claim PostgreSQL support from the old README: the current code imports SQLite-specific PRAGMA migration and `check_same_thread` connection argument.
- Backup/recovery, integrity-check routine, restore process and migration rollback strategy are **NOT IMPLEMENTED / UNKNOWN**.
- Startup seed operation can insert catalog rows and commit (`assessment_service.py:149–197`) on import. It is not a destructive reset, but it is a write side effect and must not run against a valuable DB casually.

## Safe next verification

Do not inspect or test `backend/hirex.db`. To validate FK enforcement, cascade behavior, race windows and migration outcome later, first create a disposable isolated checkout/database path through an approved code/config isolation method; current code has no environment DB override. Use synthetic data only, assert exact test engine URL before application initialization, and preserve the original worktree/uploads. This phase did not execute those checks.
