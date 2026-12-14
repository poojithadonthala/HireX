# HireX consolidated QA audit — Phases 1–7

## Scope and evidence standard

This report consolidates the Phase 1–7 source audits, current source paths reviewed therein, two safe synthetic scorer probes from Phase 5, and Phase 7 static asset file sizes. No runtime application startup, database access, HTTP/API/browser workflow, build, email, OAuth flow, provider call, candidate data/file access, automated security scan, or load test was performed. The workspace contains extensive pre-existing uncommitted changes; these were preserved.

Evidence labels used here:

- **Source-inspected:** code/document presence or absence is visible in source; runtime behavior is not thereby established.
- **Experimentally verified:** executed only against synthetic data without app/database initialization.
- **Measured:** direct static file metadata only.
- **Runtime-verified:** none in Phases 1–7.
- **Unverified:** depends on runtime, deployment, provider, browser, existing DB/files, or external policy.

All Phase 2–7 deliverables named by the Phase 8 brief are present. No Phase 1 summary document was requested; Phase 1 findings are in `AUDIT_READINESS.md`, project specs and discovery documentation. No listed audit deliverable was missing.

## Overall quality assessment

HireX has a substantial local recruitment workflow: student registration/login, separately provisioned admin accounts, jobs/applications, PDF/DOCX resume extraction, deterministic ATS analysis, assessment authoring/attempts, scheduled video interviews, recruiter analysis, and report exports. The source includes meaningful controls such as password hashing, signed short-lived bearer tokens, core ownership checks, bounded upload sizes, answer persistence before AI evaluation, assessment preview/review, and prompts prohibiting protected-trait and affect inference.

The project is **not release-ready on available evidence**. Several stated release requirements are absent (email ownership verification and Google OAuth); source-reviewed authorization defects permit admin mutation of interview candidate actions and direct access to practice attempts; assessment CSV does not neutralize spreadsheet formulas; ATS evidence and threshold rules contain verified mismatches; database setup, migration, backup and operational recovery are not production demonstrated. No runtime/browser/API regression suite was run. These findings are not a runtime certification and do not establish whether a deployed system is exposed.

## Domain assessment

| Area | Status | Consolidated conclusion |
|---|---|---|
| Authentication/account ownership | PARTIAL | bcrypt/JWT and core owner checks exist; no email verification, login throttle, server logout/token revocation; test/runtime evidence absent. |
| Email verification | NOT IMPLEMENTED | Signup checks address syntax only and activates account immediately. Fails explicit requirement. |
| Google OAuth/OIDC | NOT IMPLEMENTED | No server-side identity flow, state/nonce/JWKS/claim validation, or safe account linking found. |
| Student/admin role separation | PARTIAL | Public registration hardcodes student and admin provisioning is out of band; interview candidate actions admit admin, and some assessment routes allow broad admin actions. |
| API authorization | FAIL (source defect) | Interview question/answer/event/complete routes admit admins; admin can retrieve practice attempts by ID. Runtime tests not run. |
| Student data privacy/isolation | PARTIAL | Core student ownership checks exist. Local PII/resume/video storage lacks evidenced retention/backup controls; no cross-account runtime tests. |
| ATS correctness | FAIL (source-level mismatches) | Related skill may pass mandatory gate; threshold zero becomes 60; stage/status can disagree; job edits leave stale result. One behavior experimentally verified. |
| Education eligibility | PARTIAL | Separate fixed-60 eligibility exists, missing levels are ignored, but extraction/scale assumptions and job-specific restrictions are limited. |
| Assessment/interview integrity | PARTIAL | Objective scoring and manual grading exist; AI question generation is previewed; CSV formula risk, broad admin attempt actions, and interview admin path remain. |
| AI provider/output safety | PARTIAL | Source-backed integrations, prompt restrictions and some bounds exist; config unknown, shallow schema validation, no adversarial tests, quota/retry/cost controls absent. |
| Dashboard/report consistency | PARTIAL | Stored score/detail are reused, but stale results/live labels can mix versions; PDF/DOCX can truncate or paginate differently. |
| Frontend interaction/accessibility | PARTIAL | Functional flows exist; applications search defect and API-client inconsistencies are source-observed; visual/browser/accessibility behavior unverified. |
| Database integrity/migrations | FAIL for production readiness | Hard-coded SQLite, import-time schema/seed writes, no formal migration/recovery process; FK behavior not runtime tested. |
| Performance/reliability/operations | NOT VERIFIED for target deployment | Source risks are clear; no latency/capacity profile, monitoring, backups, restore evidence, or deployment topology. |
| Automated test/regression coverage | NOT VERIFIED | Tests exist but not executed; frontend browser/test harness absent in inventory; app import can initialize DB. |

## Release blockers

The following are blockers against the explicit Phase 8 requirements or safe production release. “Blocker” means release should wait for the listed correction and proof; it does not assert a live exploit or runtime outage.

1. **Authorization and privacy:** fix interview admin access to candidate-turn endpoints and practice-attempt direct lookup policy; prove student/admin and cross-student isolation by HTTP tests.
2. **CSV export safety:** neutralize formula-like user fields before spreadsheet export; prove values open as literal text using synthetic exports.
3. **Email identity and OAuth:** implement verified-email gating and the required server-validated Google OAuth/account-link lifecycle, or formally defer/remove those product requirements before release. Do not label either implemented now.
4. **Authentication abuse controls:** add bounded login/signup/reset abuse protections and defined token/session revocation behavior; verify throttling and token invalidation in isolated API tests.
5. **ATS decision correctness:** separate related from exact evidence in the mandatory gate, honor threshold boundary 0, align stage/status, and version/invalidate stale results on job edits; add synthetic golden cases.
6. **Data integrity and operations:** establish isolated, versioned migrations and tested backup/restore for database plus files; test SQLite concurrency/constraints without workspace data.
7. **Release verification:** run backend/API/browser/assessment/interview/report/accessibility and deployment tests in a disposable environment; all current runtime verification is absent.

## Confirmed defects, risks, missing functionality and unknowns

- **Source-confirmed defects:** four interview candidate actions allow admin; admin direct attempt lookup includes practice attempts despite list exclusion; assessment CSV emits candidate-controlled cells without formula neutralization; configured ATS threshold 0 falls through to 60; stage uses score-only while status also requires skills; stale analysis is not invalidated on job edits; frontend application search does not reliably use React state.
- **Potential/source-level risks:** second-resolution resume file-name collision and non-atomic filesystem/database replacement; SQLite writer contention; N+1 reads and unbounded collections; in-process parser resource exposure; stale/mixed-version exports; provider error details; no explicit provider quota/cost controls. Do not call these reproduced runtime incidents.
- **Missing product capabilities:** email ownership verification; Google OAuth/OIDC; OCR; trained/embedding ATS model; AI code/aptitude grading; real proctoring/emotion/cheating detector (these must remain absent per policy); retention/backup/monitoring and production deployment evidence.
- **Unverified assumptions:** current secrets/provider readiness, valid model IDs, runtime route behavior, database schema/content, cascade/FK state, media playback, rendered report page count, browser zoom/responsive behavior, accessibility, performance, restore capability, deployment protections.
- **External decisions/dependencies:** verified email delivery provider/sender/domain; Google OAuth project/client/callback/redirect policy; AI provider/model/retention terms and credentials; production DB/storage/backup/monitoring/TLS topology; policy for admin attempt submission and practice attempt visibility.

## Priority overview

See [MASTER_FINDINGS_REGISTER.md](MASTER_FINDINGS_REGISTER.md), [REMEDIATION_ROADMAP.md](REMEDIATION_ROADMAP.md), [REQUIREMENT_TRACEABILITY_MATRIX.md](REQUIREMENT_TRACEABILITY_MATRIX.md), [RELEASE_READINESS_ASSESSMENT.md](RELEASE_READINESS_ASSESSMENT.md), and [FINAL_VALIDATION_PLAN.md](FINAL_VALIDATION_PLAN.md). No remediation was performed in Phase 8.
