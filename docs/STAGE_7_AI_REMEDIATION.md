# Stage 7 — AI reliability and security remediation

Date: 2026-12-14
Project: HireX
Scope: F-23–F-27 and roadmap R-13/R-19 only.

## Changes

- Added a shared AI HTTP boundary with explicit provider timeouts, at most one retry for transient transport/HTTP 408, 429 and 5xx failures, and bounded 150 ms delay and a 2 MB response-body cap. It classifies timeout, throttling/quota, rejected credentials/configuration, unavailable provider and malformed JSON without returning provider response bodies or transport exception strings.
- Interview chat output now requires the expected response envelope and JSON object. Generated questions require exact keys and bounded text; coverage must match configured targets. Evaluations require exact keys/types, integer 0–100 scores or a consistent null/low-confidence/human-review result, and evidence quotations found in the stored answer. Boolean coercion and extra fields are rejected.
- Interview prompts label resume, role, job description, history and answers as untrusted data and prohibit changing system rules, recruiter settings, authorization or privacy boundaries. Context/history and output lengths are bounded. Existing safety rules against inferring emotion, honesty, personality, disability, gaze, posture or cheating remain explicit.
- Assessment generation now bounds input context, applies the shared provider boundary, requires an exact root and question schema, and rejects generated question type/difficulty changes. Server-side configured type, difficulty, category and marks remain authoritative. Generated questions remain previews subject to existing validation and recruiter review.
- A non-empty interview answer is committed before evaluation. A provider error leaves that answer saved and evaluation unset; no fabricated low score or empty valid result is returned.
- Added focused mocked provider tests. No external AI calls were made.

## Verification evidence

Tests ran from a disposable copy of `backend` under the system temporary directory. The copy excluded `.venv`, `uploads`, `.env*`, and database files; assertions confirmed there was no copied `hirex.db` or uploads directory. The interview persistence case used an in-memory SQLite database and synthetic users, job, application, interview and answer. A synthetic `HIREX_SECRET` was set for imports. Provider calls were mocked; API keys in the tests are synthetic only.

Command: `python -m unittest tests.test_stage7_ai_reliability tests.test_assessment_module -v`

Result: **20 tests passed, 0 failed** (12 Stage 7 tests and 8 existing assessment module tests). Coverage includes bounded retry, 429/quota and timeout errors, transient provider failure, malformed JSON, explicit provider timeouts, sanitized error details, strict interview/assessment schemas, score/type/range/evidence/coverage rejection, prompt injection as data, API-key payload boundary, configured question settings, and saved-answer behavior after provider failure. Python emitted deprecation/resource warnings; there were no test failures.

`git diff --check`: passed. Git reported only existing LF-to-CRLF working-copy notices; no whitespace errors.

## Remaining risks and unverified behavior

- Prompt instructions are probabilistic. Tests verify payload boundaries and local validation, not that an external model will always resist injection.
- No live provider request, provider-specific quota response, deployed API route, provider logs, egress policy, credentials, retention terms or production configuration were exercised.
- No per-user/provider usage budget, cost telemetry, external-call idempotency key, or protection against repeat paid evaluation after a client retry was added. The one retry is bounded but could repeat a request that the provider processed before a connection failure.
- Assessment answer-key correctness, semantic relevance, paraphrase duplication and end-to-end recruiter acceptance were not verified; explicit human review remains required.
- Interview evidence substring checks establish that evidence text appears in the answer, not that the model's interpretation or score is substantively correct. Recruiter review remains necessary.
- Candidate data sent to configured providers still requires an approved privacy/retention policy. Existing interview context redacts email and phone patterns but this stage did not implement full PII minimization or deletion.
- Existing Python deprecation warnings (`datetime.utcnow`, FastAPI coroutine detection) and test-fixture `HTTPError` resource warnings are unrelated to this stage.

## Files changed for Stage 7

- `backend/app/services/ai_provider.py`
- `backend/app/services/interview_service.py`
- `backend/app/services/assessment_service.py`
- `backend/app/interview_api.py`
- `backend/tests/test_stage7_ai_reliability.py`
- `docs/STAGE_7_AI_REMEDIATION.md`
- `docs/AI_TEST_MATRIX.md`
- `docs/MASTER_FINDINGS_REGISTER.md`
- `docs/REMEDIATION_ROADMAP.md`
- `docs/RELEASE_READINESS_ASSESSMENT.md`
- `docs/AUDIT_READINESS.md`

Overall release readiness remains **NOT READY / CONDITIONAL BLOCK**. This Stage 7 work does not close unrelated findings or establish production readiness.
