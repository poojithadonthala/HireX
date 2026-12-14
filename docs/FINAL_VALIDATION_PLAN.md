# Final validation plan — after Phase 8 approval

This plan is ordered to protect workspace data and prevent unsafe claims. Stage 8 executed a focused subset in disposable environments; the dated execution record at the end distinguishes completed evidence from unrun checks. Do not use the workspace database or candidate uploads for validation.

## Stage 0 — establish safe test environment

**Dependencies:** disposable checkout or isolated copy; test-only database and upload roots; no copied candidate records/secrets; approved Python/Node versions; outbound network disabled except controlled mocks.

**Steps/evidence:** document the isolated paths and verify them before app import; create synthetic users/jobs/attempts/files; use temporary DB. Add a preflight guard that aborts if URL/path points to workspace. Capture a pre/post checksum or sentinel proving workspace DB/uploads are untouched. Establish test cleanup boundaries.

**Accept:** app/tests cannot touch the valuable workspace; no real secrets or candidate data in fixtures/logs.

## Stage 1 — static/unit regression

**Requires:** Stage 0; no external credentials.

Run isolated unit tests for auth validation, role policy, upload naming/cleanup, scoring thresholds/evidence/education, report normalization, AI schema parsing and assessment answer validation. Include boundaries, empty values, duplicates, prompt injection strings, malformed outputs, range/type coercion and non-ASCII text.

**Accept:** deterministic results match approved fixtures; invalid model outputs never persist; exact/related skill policy is correct; threshold 0 is respected; tests report actual pass/fail.

## Stage 2 — database and migration integrity

**Requires:** disposable legacy/new DB snapshots with synthetic records; backup tool selected.

Exercise migration up/rollback, schema constraints, FK enforcement/cascade, concurrent unique writes, session close/rollback, query counts, and backup/restore of DB plus referenced files. Simulate disk/commit failures only in disposable storage.

**Accept:** upgrade preserves fixture records; invalid references are rejected/handled; restore reproduces expected synthetic state and files; no import-time schema mutation outside explicit migration operation.

## Stage 3 — API authorization and security

**Requires:** Stage 0 and synthetic student A/student B/admin identities; mock email/provider.

Test no token/invalid/expired token; student vs admin endpoint matrix; candidate A/B object IDs; interview four turn mutations; practice attempt reads; admin assessment submission policy; CSV formula injection; upload size/malformed file; rate limiting; logout/password revocation; provider error redaction.

**Accept:** unauthorized access/mutations return documented denial with no state/provider side effect; owner operations work; CSV fields are literal; abuse limits and token policy hold.

## Stage 4 — email verification and OAuth

**Requires:** test SMTP sink (no real recipients); mocked Google JWKS/claims or approved OAuth sandbox credentials and callback domain.

Test email token/OTP expiry, replay, brute force, resend abuse, neutral errors, unverified protected route; OIDC signature/issuer/audience/expiry/state/nonce/verified email, redirect allowlist, duplicate account linking, account recovery and admin role protection.

**Accept:** invalid identity never authenticates or links accounts; only verified student identity can register/login through public flow; admin provisioning remains separate.

## Stage 5 — AI mocks, assessment, interview and reports

**Requires:** mocked HTTP transport; synthetic prompts/resume/answers; renderer dependencies already installed; no provider credentials.

Exercise successful and malformed JSON, missing fields, wrong type/range, injections in resume/JD/answer/topic, duplicate questions, timeout/429/quota/outage, retries/idempotency, saved answer preservation, coverage limits, interval/grace completion, admin denial, PDF/DOCX pagination/Unicode and same-version result agreement.

**Accept:** provider failure is truthful/sanitized; candidate answer remains saved; no duplicate persisted turns; AI never sets applicant disposition; exports match versioned stored score and contain required content within specified page contract; no forbidden trait inference.

## Stage 6 — browser/E2E/accessibility

**Requires:** isolated backend/frontend, synthetic fixtures, browser automation installed/approved, camera/mic mock or browser permission controls; no real candidate accounts.

Run student/admin signup/login/profile/jobs/resume/ATS, assessments, interviews, reports, filters/pagination, expired auth and provider-offline paths. Validate responsive sizes, keyboard-only, focus order/restoration, labels/live status, contrast, reduced motion and screen-reader semantics.

**Accept:** no console/network errors for intended flows; controls work; ownership failures are surfaced; no horizontal overflow at approved viewports/zoom; accessibility findings triaged to agreed standard.

## Stage 7 — reliability and controlled performance

**Requires:** staging-like isolated infra; agreed peak concurrency, dataset/file sizes, SLOs, load duration; synthetic data; provider mock/load simulator; monitoring enabled.

Measure API p50/p95/p99, error rate, throughput, CPU/memory, DB locks/query counts, upload/report memory, dashboard payloads and frontend transfer/paint. Test restart, DB unavailable, disk full, provider timeout, process termination, backup/restore. Never load test production or valuable workspace.

**Accept:** agreed thresholds met with repeatable test metadata and logs; health/readiness reports dependencies accurately; backup restore and file reconciliation meet agreed recovery objectives.

## Evidence package

For each run retain commit/revision identifier, environment/runtime versions, isolation paths, synthetic dataset generator/size, exact commands, iterations/concurrency, expected/actual results, logs stripped of secrets/PII, screenshots or report artifacts where useful, and reviewer/date. Mark unrun scenarios NOT EXECUTED. Any browser/provider/DB result must state whether it was mock or real controlled test environment.


## Stage 8 execution record — 2026-12-14

**Result:** Focused automated regression and build checks passed. This is not a complete release acceptance run. See [Stage 8 final validation report](STAGE_8_FINAL_VALIDATION_REPORT.md) for exact commands and limitations.

- Backend: 79/79 tests passed in a disposable backend copy. The copy omitted databases, uploads, `.env*` and `.venv`; synthetic HIREX secret, in-memory/test SQLite, mocked SMTP/Google/AI, and an existing HTTPX dependency bridge were used. Covered auth/OAuth, selected API authorization/ownership, CSV, assessment, ATS and stale result contracts, migration/recovery and AI failures.
- Frontend: `npm test` passed 5/5; `npm run build -- --outDir <unique temporary path>` passed (1,571 modules). Existing dependencies were used; temporary build output was removed.
- `git diff --check` passed; Git emitted only existing LF/CRLF notices.
- Not run: browser/E2E/accessibility/viewport checks; live SMTP, Google, or AI services; supported spreadsheet import; production DB migration/restore; FK/cascade validation; security/dependency scan; load/performance, monitoring, recovery objective or deployment checks.
- Workspace database and candidate files were not read/copied. No credentials or candidate content were added. Disposable backend copies/dependency bridge/build output were removed; no test artifacts were left in the workspace.
- Overall release decision: **NOT READY** due to unresolved high-severity security/privacy and operational requirements and absent browser/live/deployment verification.
