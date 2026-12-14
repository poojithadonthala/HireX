# Release readiness assessment — Stage 8 final decision

## Decision

**Final decision: NOT READY.** Focused automated regressions passed in isolated environments, but high-severity privacy, abuse-control and operational findings remain, and browser/live-service/production checks were not run. This assessment applies to available source and test evidence; it does not assert exposure or outage in a deployed instance.

## Readiness by area

| # | Area | Status | Evidence / remaining release implication |
|---:|---|---|---|
| 1 | Authentication and account ownership | PARTIAL | Email verification and session checks have synthetic HTTP coverage. Global abuse throttling, account-enumeration hardening and JWT revocation remain open. |
| 2 | Email verification and Google OAuth | IMPLEMENTED; mocks only | Stage 4: 11 mocked TestClient/cryptographic tests passed. SMTP and Google credentials, delivery, callback cookies/TLS and live provider behavior remain unverified. |
| 3 | Student/admin role separation | PARTIAL | Public registration and tested Google linking preserve student/admin role rules; production admin provisioning and full route matrix were not exercised. |
| 4 | API authorization and interview access | PARTIAL; selected HTTP matrix passed | Stage 1 HTTP tests cover student ownership, other-student denial, candidate-only admin denial, admin review, practice-attempt separation, authentication and body ownership manipulation. Other routes/deployment remain unverified. |
| 5 | Resume privacy and student-data isolation | PARTIAL | Several ownership paths and private photo storage are tested. Retention/deletion, provider terms, upload parser isolation and full cross-resource isolation remain open. |
| 6 | ATS scoring correctness and evidence matching | PARTIAL; key regressions passed | Synthetic tests cover exact-vs-related required skills, configured thresholds including zero, missing/separate education and stale analysis API/report contracts. Broader evidence quality, ambiguous education rules and rendered report parity remain. |
| 7 | Education eligibility and missing data | PARTIAL | Missing data is not automatic failure and education remains separate from ATS score. Fixed cutoff/scale assumptions and job-specific policy remain unresolved. |
| 8 | Assessment and interview integrity | PARTIAL; focused tests passed | Assessment workflows, selected authorization and CSV formula handling passed synthetic tests. Excel/LibreOffice import, complete browser lifecycle and generated answer-key correctness are unverified. |
| 9 | AI provider validation, errors and resilience | PARTIAL; mocked tests passed | Strict schemas, bounded timeouts/retries/context and sanitized errors tested. Semantic correctness, cost/idempotency, provider privacy and real quota behavior remain open. |
| 10 | Dashboard, analytics and report consistency | PARTIAL | API summary/detail/report-contract stale markers passed tests; browser dashboard parity and physical PDF/DOCX page/content validation were not run. |
| 11 | Frontend interactions and accessibility | PARTIAL | Frontend helper tests and Vite build passed. No browser, viewport, keyboard/screen-reader, contrast or dialog focus audit was performed. |
| 12 | Database integrity and migration readiness | PARTIAL; synthetic migration/recovery passed | Additive repeat migration and synthetic backup/restore tests passed. Production restore drill, foreign-key/cascade validation, encryption and RPO/RTO are absent. |
| 13 | Performance, reliability and operational readiness | NOT VERIFIED | No production topology, load/SLO evidence, dependency health/monitoring, storage limits or recovery exercise. |
| 14 | Automated testing and regression coverage | PARTIAL | 79 backend tests, 5 frontend tests and production build passed. No CI run, browser E2E, security/dependency scan or full acceptance matrix. |

## Remaining High findings and release blockers

- **F-03 — authentication abuse controls:** global/IP/account rate limits for login, signup and reset are not implemented. OTP resend/attempt caps do not cover these routes.
- **F-08 — CSV spreadsheet compatibility:** formula neutralization passed CSV endpoint tests; import into supported Excel/LibreOffice versions was not verified.
- **F-10 — candidate-data lifecycle:** retention, purge, backup expiry, provider retention and deletion policy are not approved or demonstrated. Candidate data is sent to configured AI services in normal operation.
- **F-11 — upload/parser hardening (Medium in the register):** in-process document parsing, malware scanning/sandboxing, collision and atomic replace behavior remain open.
- **F-12/F-13 — operational database readiness:** source migration and backup/restore tools pass synthetic tests, but production backup/restore, FK/cascade behavior and defined recovery targets remain unverified.
- **F-32 — release assurance:** focused suite results do not replace browser/E2E, CI and complete cross-module acceptance evidence.
- **F-33 — production operations:** deployment topology, monitoring, health/readiness, capacity, storage and recovery objectives are not established.

Fixed source findings F-01/F-02, F-05/F-06, F-16/F-17/F-18/F-19 and tested CSV/AI changes have focused synthetic evidence recorded in the master register; their live/deployment conditions are not certified here.

## Remaining Medium findings

- **F-04, F-09:** prior JWTs are not revoked on logout/password change; account-existence response/timing behavior needs hardening.
- **F-11, F-14, F-15:** upload/parser risks, N+1 query paths and unbounded/capped lists remain.
- **F-20, F-21, F-22:** education scale/job-specific policy, project/certification attribution, and PDF/DOCX truncation/physical pagination/Unicode behavior remain.
- **F-23, F-25, F-27:** prompt instructions remain probabilistic; external calls lack usage/cost budgets and idempotency; generated assessment correctness/paraphrase quality needs human review.
- **F-26:** application provider errors are sanitized in tests, but deployment proxy/monitoring logs and provider-side retention were not reviewed.
- **F-30, F-31, F-34:** API data caps/partial data, browser accessibility/responsive behavior, and floating frontend dependency versions/security review remain.

F-24/F-29 and the core fixes listed above have focused synthetic regression evidence; this does not close associated broader product or deployment risks. F-28 remains an informational prohibition: there is no emotion/personality/dishonesty/cheating/tab-switching inference model, and the interview prompts continue to prohibit those inferences.

## Deployment prerequisites

Set secrets outside source control and use TLS in deployed environments. Required/configurable variables documented by the project include:

- `HIREX_SECRET` — strong random JWT/OTP HMAC secret (required).
- `HIREX_DATABASE_URL` — optional SQLite URL; only SQLite is supported. If unset, migrations target `backend/hirex.db`.
- SMTP: `HIREX_SMTP_HOST`, `HIREX_SMTP_PORT`, `HIREX_SMTP_USER`, `HIREX_SMTP_PASSWORD`, `HIREX_SMTP_FROM`; configure `HIREX_SMTP_SSL`/`HIREX_SMTP_STARTTLS` as appropriate.
- Google OAuth: `HIREX_GOOGLE_CLIENT_ID`, `HIREX_GOOGLE_CLIENT_SECRET`, exact `HIREX_GOOGLE_REDIRECT_URI`, and `HIREX_FRONTEND_URL`.
- Assessment AI: `OPENAI_API_KEY`, optional `HIREX_OPENAI_MODEL`. Interview AI: `HIREX_LLM_API_KEY` (or the documented key fallback), `HIREX_LLM_MODEL`, optional `HIREX_LLM_BASE_URL`. Provider compatibility, privacy terms and quotas must be confirmed.
- `HIREX_CORS_ORIGINS` and frontend `VITE_API_URL` must match the deployed origins.

Before upgrading, stop writes and create a protected, verified database-plus-uploads backup. From `backend`, run `python -m app.migrate current`, `python -m app.migrate upgrade`, then `python -m app.migrate current`. Re-running additive upgrade is safe; no automatic downgrade exists. For restore, stop the API and run `python -m app.recovery restore <backup-path> --confirm`, then run migration `upgrade` and `current` and verify application health. Follow [Database backup and restore](DATABASE_BACKUP_RESTORE.md); its synthetic tests are not a production restore drill.

## Verification boundary

Stage 8 ran synthetic unit, direct-route, TestClient HTTP, migration/recovery and frontend helper/build checks. It did not use the workspace database or candidate uploads and did not call real SMTP, Google, or AI providers. No browser session, full frontend/backend E2E, supported spreadsheet application, production database, penetration/dependency scan or load test was performed. Exact commands and per-check statuses are in [Stage 8 final validation report](STAGE_8_FINAL_VALIDATION_REPORT.md).
