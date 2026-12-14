# Database performance audit — Phase 7

## Database and session setup

`backend/app/database.py` creates one global SQLite engine against hard-coded `backend/hirex.db`, `check_same_thread=False`, and a global SQLAlchemy session factory. `get_db()` closes each session in `finally`. No pool sizing/tuning or database URL configuration is present. SQLite has a single-writer model; concurrent writes from uploads, assessment answer autosaves, interviews and admin operations may contend. No journal mode, busy timeout, WAL setting, or retry policy was found in this source.

`main.py` runs `Base.metadata.create_all`, schema migration, and assessment catalog seeding at import time. Startup therefore performs database work and may contend with another process; no safe parallel-worker migration lock was found. Existing database was not opened.

## Index coverage

Indexes are present for common IDs/relations and some schedules/statuses: application student/job; resume/result unique application; question subject/topic/fingerprint; exam status/dates; attempts exam/status and user/date; response attempt/question; interview candidate/application/created_by/scheduled/status; interview turns/events session. `users.email` and some catalog names are indexed. There are no compound indexes for every dynamic admin filter combination (department, register, job, status, score, date); several filters wrap fields in `lower()`/`coalesce()` or `LIKE`, which can limit ordinary index use. Date-range/score filters and sort-plus-page query plans were not measured.

## Query-volume risks

1. `/api/admin/candidates` is paginated but performs per-candidate screening lookup, application count and selected-application retrieval while constructing each row. For page size N this adds several queries beyond the page query (source-level N+1 pattern).
2. `app_json()` lazily accesses student, job, result and resume relationships when `/api/applications/my` maps all rows; no eager loading or pagination is used there.
3. `/api/admin/analytics` materializes all matching applications then aggregates scores/departments/jobs in Python. It has no pagination and repeated filter-option queries. Cost grows with screened applications.
4. Assessment exam analytics loads every attempt for an exam and queries responses separately for each exam-question mapping. Admin attempt serialization can also query related response data per row. Question count × response rows increases database work.
5. Interview `_json` queries turns per session and, for detail, events per session. Interview option listing performs a resume-existence query per application. Analytics loads the latest 1000 sessions and all turns belonging to them, then aggregates in Python.
6. Several collection routes and CSV exports are unbounded (applications/my, active jobs, exam list, students, jobs, subjects; CSV attempts). Other routes have fixed caps (candidate 25/100, interviews 250, question bank 500, admin attempts/analytics up to 1000). Caps reduce but do not eliminate response-size risk.

## Transactions and consistency

Writes commit inline in handlers. Assessment autosave writes occur per answer change plus periodic timer; repeated updates increase write load. File writes/deletes and DB commits are separate operations, so failures may orphan files or leave stale references. Score/report analytics read snapshot JSON; expensive reads can overlap with writes on SQLite. No query profiler, EXPLAIN plan or load test was run.

## Scalability boundary

At small local use, SQLite/session-per-request is straightforward. As concurrent writers and data size grow, writer serialization, Python aggregation, N+1 queries and unbounded collections become likely constraints. No numeric throughput threshold is supportable without an isolated representative benchmark.

References: `backend/app/database.py`, `backend/app/main.py:232–236, 297–390`, `backend/app/assessment_api.py:1113–1168`, `backend/app/interview_api.py:107–220` and model indexes. No database contents were inspected.
