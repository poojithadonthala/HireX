# Phase 2 — Backend Test Gaps and Safe Test Plan

## Execution status

**Tests executed: none.** No backend import, DB connection, migration, seed, SMTP/LLM call or file upload was run. This is deliberate: `app/__init__.py` imports `main.py`, and `main.py` runs `Base.metadata.create_all`, `migrate_schema()` and assessment seeding at import time (`main.py:21–24`). The DB path is hard-coded to the workspace `backend/hirex.db` (`database.py:6–8`); there is no environment override. Running tests in place can initialize/change that persistent DB. The Phase 2 instruction says not to run tests against it; safety isolation was not established, so execution is **UNKNOWN / BLOCKED**.

No pass/fail result is claimed.

## Existing test inventory (source review only)

| Test module | Current focus | Isolation characteristics and gaps |
|---|---|---|
| `backend/tests/test_account_admin_api.py` | Registration forces student role; profile/password updates; duplicate register number; profile photo validation; admin filters/analytics; no-application candidate; ownership/admin authorization | Tests create in-memory SQLite sessions for direct function tests. However module imports `from app import main`; package import runs global app initialization/seed against hard-coded workspace DB before those test engines are used. Tests are not isolated from startup side effects. No HTTP client/middleware/token expiry/OTP/mail tests. |
| `backend/tests/test_assessment_module.py` | Exam publish/start/save/submit, negative marks, answer release, ownership, question snapshot, attempt limit/analytics, practice separation, missing AI-key response | Uses in-memory SQLite fixture after imports. Import still initializes workspace DB. No full API/auth middleware, document import, AI provider success, scheduling-edge/browser or DB concurrency coverage. |
| `backend/tests/test_project_aware_scoring.py` | Exact vs related/project-derived skill evidence and serialized analysis fields | Imports `app.services.scoring`, but Python imports package `app` first, triggering `app/__init__.py` → `main.py` startup DB effects. Scoring test logic itself is in-memory/local after that import. No broader scoring calibration/fairness dataset. |

No interview-specific test module, frontend test suite, checked-in CI workflow, or API contract snapshot was found. `unittest` tests invoke functions directly; they do not fully exercise FastAPI dependency injection, HTTP status serialization, headers, CORS, body limits or browser integration.

## Missing high-value coverage

### Authentication and account security

- valid/invalid syntax, duplicate email and register number, concurrent duplicate signup; DB uniqueness behavior;
- bcrypt hash/verify and boundary passwords; verify no plaintext/password hash in every response;
- JWT missing, malformed, wrong signature, expired, altered subject, deleted user, role changed, role claim mismatch;
- failed-login throttle/lockout expectation (currently no implementation); account-enumeration response/timing review;
- registration email verification lifecycle, because feature is absent: delivery, activation gate, token expiry, single-use, replay, resend limits, abuse and provider failure;
- password change/reset wrong current password, mismatch, same password, correct/incorrect/expired OTP, five-attempt boundary, resend cooldown, generic responses, delivery failure and password-reset session revocation expectations;
- reset request races creating duplicate codes; reset confirm race/attempt count;
- role assignment and OAuth identity linking protections.

### Database and transactions

- verify SQLite FK pragma and assessment cascade/delete behavior on a disposable DB;
- migration from each supported old schema version, partial startup failure and duplicate legacy register-number handling;
- duplicate application and attempt-limit race behavior;
- rollback on commit failure for profile photo/resume/recording writes and cleanup of orphan files;
- schema constraints/nullability versus API and UI validation.

### API and upload

- all route auth/role/ownership cases through HTTP client, including interview admin calls to candidate turn/event/completion endpoints;
- response shape/content-type/cache headers and 400/401/403/404/409/413/415/422/provider failures; no 429 path exists today;
- pagination boundaries, unbounded endpoints, search wildcard behavior, N+1 counts at representative synthetic volume;
- malformed/truncated PDF/DOCX, extension/MIME mismatch, octet-stream, oversize and decompression/resource limits;
- resume filename collision/replacement race, profile/photo signature mismatch, recording MP4 content-type download mismatch;
- provider and SMTP timeout/failure/retry behavior without exposing secrets or candidate content.

## Safe isolation strategy for a later approved verification phase

1. Do not run in the existing workspace. Create a disposable working copy in an isolated temp directory that contains source and dependencies but no `backend/hirex.db`, no candidate uploads, no `.env` or provider credentials.
2. Because DB path is hard-coded and app import writes immediately, first use an approved isolated code copy or test harness that monkeypatches database path/engine before importing `app.main`; current app import order makes this nontrivial. Do not edit the valuable worktree to achieve this.
3. Before any test, assert from the isolated process that SQLAlchemy engine URL resolves inside the disposable directory and that upload/profile/video paths also resolve inside that directory. If this cannot be proven without importing main, execution remains blocked.
4. Use synthetic accounts/data and a mock SMTP/provider. No real candidate documents, email delivery, external LLM calls or live DB.
5. Run existing unit suites first, then API/authorization, boundary, concurrency and failure cases; record command, environment, exact results and cleanup. Keep original worktree and user files unchanged.

The above is a proposal only. It has not been executed or used to create a copy in this audit.
