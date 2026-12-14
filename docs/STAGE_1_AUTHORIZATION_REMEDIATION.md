# Stage 1 — Authorization remediation

**Status:** Source changes implemented; isolated synthetic route-function and FastAPI HTTP authorization tests passed. Browser/deployed-service verification remains pending.

## Scope

This change is limited to the Stage 1 authorization findings F-05, F-06, and the directly related owner-submission policy F-07/R-14. It does not begin Stage 2 or alter authentication design, database schema, ATS, frontend behavior, provider integration, or other security findings.

## Changes

- `backend/app/interview_api.py`: Candidate interview actions (`start`, `resume`, `question`, `answer`, `events`, `complete`, and recording upload) now require a student account and the candidate owner of the interview. Admin schedule/review endpoints remain available under their existing admin authorization.
- `backend/app/assessment_api.py`: Practice attempt reads and practice analytics return 404 to non-student roles; admin attempt lists already exclude practice exams and retain that policy. Student owners retain practice access. Admin review of assigned attempts remains available. Attempt submission now requires the owning student; admins cannot submit on a candidate's behalf. Manual grading/review routes are unchanged.
- `backend/tests/test_stage1_authorization.py`: Added synthetic route-function tests for authentication rejection, interview owner/other-student/admin policy, practice attempt ownership/privacy, assigned assessment review, and owner-only submission. Test data uses synthetic users and records only.
- `backend/tests/test_stage1_http_authorization.py`: Added FastAPI `TestClient` requests through the actual app/router/dependency/authentication stack for interview ownership and admin review, practice-attempt privacy, admin assessment management, missing authentication, and forged ownership data.

## Validation and safety

Tests were run with the project's existing backend virtual environment, from a temporary copy of `backend/`. The copy excluded the workspace database, uploads, secrets, and virtual environment. App import created its SQLite database and upload directories only inside that temporary copy; the copy was removed after testing. No workspace database or candidate record was opened or copied. No dependency was installed, and no external provider/email call was made.

Passed suites (all executed in the disposable backend copy):

- `tests.test_stage1_http_authorization`: 9 HTTP tests.
- `tests.test_stage1_authorization`: 10 tests.
- `tests.test_assessment_module`: 8 tests.
- `tests.test_account_admin_api`: 7 tests.

The HTTP suite sends requests through FastAPI's ASGI `TestClient`; its API database dependency is overridden with in-memory SQLite populated only with synthetic records. Coverage includes:

- Candidate can access and use their own interview; another student cannot read or answer it.
- Admin receives 403 for candidate-only start, resume, question, answer, event, completion and recording-upload actions, and can read and review interview details.
- Student can read their own practice attempt; another student's request is denied. Admin cannot read practice attempts or practice analytics, and the admin attempt list excludes practice.
- Admin can list assessments, create a question-bank subject and review an assigned attempt.
- Requests without bearer authentication receive 401. Forged `user_id` / `candidate_id` request fields do not grant another user's access.

The backend virtualenv does not include `httpx`. To avoid changing dependencies, a temporary bridge copied the host's already-installed `httpx` support packages into the disposable test directory; a standalone `TestClient` compatibility probe passed first. No package was installed or project dependency file changed. The test suite also runs the existing direct route-function tests and assessment/account suites against synthetic in-memory sessions.

This verifies HTTP routing, auth dependency resolution, and authorization behavior in the local app process, but is not browser, deployed-service, production-database, concurrency, or full workflow verification. Importing the copied app initializes a temporary SQLite database and temporary upload directories; the API test requests use the in-memory override. Workspace `backend/hirex.db`, workspace uploads, and secrets were excluded from the copy. The disposable directory was verified under the system temp root and removed after the run.

## Remaining acceptance evidence

- Verify the interview candidate workflow and assessment/admin review workflows through the browser against a disposable backend.
- Review and migrate existing deployment data only through the project's approved migration process; this change adds no schema migration.

Stage 1 now has isolated HTTP-level evidence in addition to direct route-function coverage. Do not describe the findings as production-closed until browser/deployment evidence and the remaining operational checks are collected.
