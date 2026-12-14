# Phase 2 — Backend Architecture Audit

**Classification:** `VERIFIED`, `PARTIALLY VERIFIED`, `NOT IMPLEMENTED`, `UNKNOWN / BLOCKED`, `SECURITY RISK`, `BUG`. This is a static source audit; no app import, DB access, test execution, provider call or runtime request was made. Paths and line numbers refer to the current working tree inspected on 2026-12-13.

## Executive findings

| ID | Priority / classification | Finding and source |
|---|---|---|
| BE-01 | HIGH · SECURITY RISK | Importing `backend/app/main.py` immediately creates tables, migrates and seeds the configured database (`main.py:21–24`). Importing package `app` imports `main` (`app/__init__.py:1`). This makes a common import/test action mutate persistent state. |
| BE-02 | HIGH · SECURITY RISK | Registration accepts `EmailStr` and activates a student immediately; there is no verified-email state or verification endpoint (`main.py:32–36, 59–81`; `database.py:17–42`). Email syntax is not mailbox ownership. |
| BE-03 | HIGH · SECURITY RISK | Login and OTP-reset request have no IP/account-independent rate limiter or lockout middleware (`main.py:83–87, 131–149`). Reset has a per-email 60-second cooldown and five code attempts, but no general abuse-control layer. |
| BE-04 | MEDIUM · BUG | Interview `question`, `answer`, `events`, and `complete` use `_session`, which permits any admin, but do not reject admin callers; `start`, `resume`, and recording upload do explicitly reject admin. An admin bearer can invoke candidate-turn actions if they know a session id (`interview_api.py:53–62, 259–368`). |
| BE-05 | MEDIUM · BUG | Resume upload local filename uses whole-second timestamp (`main.py:249–250`). A same-user, same-application upload within the same second can reuse a destination path; replacement then unlinks the old row's path, which may be the newly written file. Concurrent requests also have a DB check/write race. Runtime reproducibility not tested. |
| BE-06 | MEDIUM · SECURITY RISK | Assessment and interview prompts rely on code-level role/owner checks, but production media/files remain on local disk with no retention/quota/backup policy. Interview allows one 300 MB upload per active session (`interview_api.py:370–398`). |
| BE-07 | MEDIUM · BUG | Interview upload accepts `video/mp4` but recording download always serves `video/webm` (`interview_api.py:375–376, 400–409`), a media-type mismatch that may prevent some MP4 playback. |
| BE-08 | MEDIUM · SECURITY RISK | Admin is not explicitly blocked from interview turn/event/completion endpoints, as noted above; intended recruiter/candidate separation is incomplete. No HTTP authorization integration tests cover this. |
| BE-09 | MEDIUM · MAINTAINABILITY | `main.py` combines Pydantic classes, route handlers, business rules, DB queries, SMTP, upload parsing, analytics and PDF/DOCX generation. There is no repository/service layer for these core workflows (`main.py` throughout). |
| BE-10 | MEDIUM · MAINTAINABILITY | API request schemas are local to the route files; none of the routes declares a typed response model. Core routes use compact one-line handlers and return ad hoc dictionaries; contract drift is not caught by compile-time client types. |
| BE-11 | MEDIUM · BUG / DATA INTEGRITY RISK | No SQLite `PRAGMA foreign_keys=ON` setup was found (`database.py:7–8`). SQLAlchemy model `ondelete` declarations therefore are not guaranteed to be enforced by SQLite. Assessment draft deletion relies on DB cascade semantics (`assessment_api.py:923–933`); runtime DB behavior not probed to keep the audit read-only. |
| BE-12 | LOW · MAINTAINABILITY | `backend/app/services/scoring_backup.py` is not imported/referenced elsewhere and uses different scoring weights from active `scoring.py`; it is stale-looking but its intended purpose is UNKNOWN. |

No finding is labeled CRITICAL: deployment context and active exposure were not tested. Priorities identify what should be resolved before broader real-user use, not a claim of active exploitation.

## Application initialization and router organization

- `backend/app/main.py:14–24` imports core models/services, creates the DB schema, runs migration statements, seeds assessment catalog, constructs `FastAPI`, sets CORS and includes assessment/interview routers. These side effects occur at import time, not behind a lifespan/startup hook.
- Core routes, schemas and helper serializers reside in the same `main.py`. Assessment routes/helpers are in `assessment_api.py`; interview routes/context/serialization in `interview_api.py`; assessment service helpers/generation/seeding in `services/assessment_service.py`; ATS scoring in `services/scoring.py`; interview provider HTTP and prompts in `services/interview_service.py`.
- No repository/DAO abstraction or separately layered application service is present for core features. Routes directly query SQLAlchemy sessions and often commit inline.
- `app/__init__.py:1` imports `.main`, so importing any `app.*` submodule first executes package initialization and then main initialization. This makes pure service imports trigger database setup/seed and is the main test safety issue.
- No circular import failure is statically proven, but the package import pattern and `main.py` importing routers/services that import model modules tightly couple module startup. Actual cycle behavior is **UNKNOWN / BLOCKED** because importing the app is explicitly avoided.
- Routers use explicit prefixes `/api/assessments` and `/api/interviews`; core routes are directly registered on `app`.

## Pydantic and response contracts

- Core request classes (`Registration`, `Login`, `ProfileInput`, `PasswordInput`, reset request/confirm, `JobInput`) are declared in `main.py:32–48`. Assessment and interview request classes live with their routes (`assessment_api.py:50–113`, `interview_api.py:28–51`).
- Email values use Pydantic `EmailStr`; this checks syntax, not delivery or ownership. There are inline handler checks beyond Pydantic for academic year, study level, phone, DOB and domain-specific workflow state.
- There are no `response_model=` declarations or dedicated response schemas found. Serializers (`user_json`, `job_json`, `app_json`, `_exam_json`, `_attempt_json`, interview `_json`) are hand-built dictionaries. Their exact fields are described in `API_SPEC.md`; response drift is not centrally validated.
- Some incoming data remains a generic dictionary (`/assessments/practice`, AI generation and preview validation). Runtime helpers validate selected keys; there is no complete request schema for those operations.
- `JobInput` lacks title/description length constraints and required-skill item constraints at the schema boundary. Create and update then apply different validation: create only checks truthiness of the list and stripped description; update strips values and requires a non-empty normalized skill. A whitespace-only required skill can pass create's list check.
- Registration optional profile fields have max lengths but no semantic validation beyond specified academic-year format, UG/PG and phone pattern. Some are marked required by the UI while optional in API schema (Phase 1 discrepancy).

## Database sessions and transactions

- `database.py:7–14` creates global engine/session factory. `get_db()` yields a session and closes it in `finally`; this is a positive cleanup pattern. No context-managed transaction helper exists.
- Most route mutations call `db.commit()` inline; registration and topic creation catch `IntegrityError` and rollback, while many other mutations do not locally catch/translate commit failures. Session close will release an uncommitted transaction, but consistent rollback/HTTP translation is **PARTIALLY VERIFIED** and depends on SQLAlchemy/FastAPI behavior.
- File writes/deletes occur separately from DB commits. A DB failure after a file write can leave an orphan, and deleting the old file before successful DB commit can leave a stale DB path. Profile-photo and interview recording replacement follow this pattern; actual disk-full/commit failure handling was not exercised.
- There are no background task or queue integrations. SMTP and provider HTTP calls run in synchronous route/service code. Interview provider `urlopen` timeout is 35 seconds and assessment generation 60 seconds; the routes are synchronous `def` handlers, so FastAPI will dispatch them through its worker threadpool, but request latency remains provider-bound.
- No logging configuration, structured audit log, request ID middleware, or sensitive-data redaction logger was found. This means no source evidence of credential/token logging; it also means operational errors/audit events lack an explicit centralized logging policy. **NOT IMPLEMENTED**.
- No shared exception handler is defined. `HTTPException` is used, validation errors use FastAPI defaults, and uncaught exceptions become framework 500 responses. No custom consistent API error envelope is present.

## Configuration and integrations

| Setting | Source behavior |
|---|---|
| `HIREX_SECRET` | Required by `auth.py:10–12` at import. Used for HS256 JWT and reset-code HMAC. No minimum entropy, rotation or key version handling in code. |
| `HIREX_CORS_ORIGINS` | Exact comma-separated origins; defaults development localhost/127.0.0.1 5173/5174 (`main.py:26–28`). Methods/headers are wildcard; credentials disabled. |
| `HIREX_SMTP_HOST/PORT/USER/PASSWORD/FROM`, SSL/STARTTLS | Standard-library `smtplib`; default port 587 and STARTTLS on unless SSL selected (`main.py:118–129`). No provider SDK, retry queue or delivery event persistence. |
| `OPENAI_API_KEY`, `HIREX_OPENAI_MODEL` | Assessment generation via `urllib`; model has source default (`assessment_service.py:240–299`). |
| `HIREX_LLM_API_KEY`/`OPENAI_API_KEY`, model, base URL | Interview chat-completions via `urllib` (`interview_service.py:9–47`). |
| `DB_URL` | Not read; SQLite path is hard-coded in `database.py:6–8`. |

No Google OAuth/OIDC client, email-verification provider, Redis/rate limiter, external file storage, migrations package, deployment descriptor, or background worker was found in `requirements.txt` or source.

## File upload and storage logic

- Profile photos: extension + claimed MIME + 3-byte JPG/PNG signature check; 3 MB bound; UUID storage path; get route owner-authenticated and validates parent directory (`main.py:167–190`). Signature checks do not decode the complete image. Local path is under `backend/uploads/profile`; `.gitignore` does not ignore the whole uploads tree.
- Resumes: extension and a small MIME allowlist (including `application/octet-stream`), 8 MB bounded read, parse with pypdf/python-docx, require 30 non-whitespace characters, generated destination path, replace prior application resume (`main.py:240–263`). No content-signature check or malware scan is present. Parsing errors are caught broadly and returned as 400, which avoids leaking parser detail but hides operational causes. No API endpoint to download original resume was found.
- Interview recording: accepts a MIME string and streams to disk in chunks with a 300 MB bound, UUID filename and ownership check; no content sniffing, per-user quota, retention cleanup or free-space management found (`interview_api.py:370–420`). Deletion exists for admins. MP4 is served with a WebM media type.
- Assessment question document extraction: max 15 MB source read (`assessment_api.py:759–809`); verify accepted formats and malformed archive/resource behavior in isolated tests before production. No test was executed.
- Filenames used for stored profile/video/resume paths are generated, which mitigates path traversal in storage destination. Resume display filename uses `Path(...).name`. Actual behavior for Windows-style path separators uploaded on a Linux host is runtime/platform-dependent and untested.
- No retention/deletion lifecycle for resumes, candidate accounts, OTP records or recordings is present in audited source. Old expired OTP rows are normally removed on next request/confirm for that email, not by a cleanup task.

## Maintainability and scale notes

- Potential N+1: `app_json()` dereferences student/job/result/resume relationships (`main.py:56`), then `/api/applications/my` iterates rows without eager loading (`main.py:232–235`). Candidate list also performs per-student queries for latest screening/application counts (`main.py:298–330`). These are source-level query-count risks; no DB query profiling performed.
- Pagination is present for `/api/admin/candidates` (limit 1–100) and interview list (250); many other collection endpoints are unbounded: jobs, applications, question bank (capped 500), exams, students, subject catalog, and some CSV/analytics reads. Assessment mine is capped 100; attempts 200; admin attempts 1000; interview analytics uses up to 1000 sessions.
- Filtering uses SQLAlchemy expression APIs (no user text interpolated into raw SQL in the inspected API filters). Search `LIKE` treats `%` and `_` as patterns, which can broaden search but does not itself create SQL injection.
- `main.py` core application and report generation are large; assessment/interview modules are more separated but still contain route logic, serialization and query logic together.
- Active scoring implementation is `services/scoring.py`. `scoring_backup.py` is unreferenced and carries a different older weight map; do not use it as the spec without investigating intent.

## Unknown / blocked

- Runtime OpenAPI construction and route import health: not checked because import side effects could touch the valuable SQLite DB.
- Actual SQLite foreign-key pragma state, schema versions/data constraints, migration outcome on the existing DB: not inspected.
- Query plan and real-scale N+1/performance impact: not tested.
- File parser resource behavior, provider resilience, SMTP delivery, disk permissions and deployed reverse-proxy/TLS setup: not tested.
- Whether the existing workspace has a backup/recovery process or contains intended test fixtures: unknown; no database/upload contents were opened.
