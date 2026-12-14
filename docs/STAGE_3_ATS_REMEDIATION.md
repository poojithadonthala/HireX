# Stage 3 — ATS scoring correctness remediation

**Date:** 2026-12-13
**Scope:** Findings F-16 through F-20 and roadmap items R-10/R-11 only.

## Changes

- Preserve a configured minimum score of `0`; a missing or null value still uses the existing default of 60. No score weights or thresholds were introduced.
- Require exact evidence for a required-skill qualification gate. Related capability evidence remains available to reviewers, but cannot by itself satisfy the exact required technology.
- Keep education eligibility separate from ATS score and qualification. Missing education remains `Not Available` with an unknown eligibility value; it does not automatically fail ATS qualification. Existing education threshold behavior was not changed.
- Align the application stage with the scorer's full qualification result, including required-skill checks.
- Store the job criteria snapshot/hash and extracted-resume fingerprint alongside each new analysis. Compare them on reads; report stale status after job or resume changes, keep the historical stored result intact, and require reanalysis before treating it as current. Application summaries, result/detail APIs, admin analytics and exports use the same stale determination. Stale results are excluded from current score analytics. Reports identify the analyzed role snapshot.
- Updated the existing admin analytics synthetic fixture to include a current criteria snapshot and resume fingerprint, matching a fresh persisted analysis.

No schema migration or dependency change was made. Existing stored results lacking the new fingerprint/snapshot are conservatively treated as stale.

## Verification and isolation

Tests ran from a disposable copy of `backend`. The copy excluded the workspace database, all database files, uploads, environment files, virtual environment and bytecode. TestClient routes used an in-memory SQLite database with synthetic users, job, application and resume text. A temporary test-only dependency path supplied the already-installed HTTPX packages; nothing was installed. The temporary copy was removed after the run.

- `tests.test_ats_correctness`: **6 passed** (scoring boundaries, exact-vs-related evidence, education missing/separation, API stale consistency, PDF/DOCX contract, resume change).
- `tests.test_project_aware_scoring`: **6 passed**.
- `tests.test_account_admin_api`: **7 passed**.
- **Total: 19 passed, 0 failed** on the final run.
- `git diff --check`: passed; Git emitted only existing LF/CRLF working-copy notices.

An initial isolated TestClient attempt could not import HTTPX from the project venv; it stopped safely before app tests. The final run used the separate temporary dependency path described above. During development, the PDF text extractor did not reliably recover the generated report's text; the final PDF test verifies successful generation and checks the report page model for the analyzed role and stale label. DOCX content is parsed and checked directly.

## Remaining limitations

- No production database, real candidate file, real candidate record, or provider was accessed. No deployed API, browser, or frontend display was tested.
- Legacy analysis rows without snapshots are stale until reanalysis. This is intentional to avoid presenting unverifiable old scores as current.
- The broader synonym/negation corpus, conflicting education scales, and product-specific education/stream policy remain outside this stage. Existing education eligibility heuristics and their fixed threshold remain as specified.
- Candidate list filters can still evaluate persisted historical fields before response serialization; stale data is labeled in the returned record, while analytics excludes stale analyses from current score totals. Filter semantics for stale records remain a follow-up limitation.
- PDF physical page count, Unicode rendering and complete content parity were not validated; those concerns remain tracked separately under F-22/R-15.
- Criteria freshness is computed by comparing the current criteria hash and resume fingerprint at read time; no migration/version column or durable stale flag was added.

No unrelated module was changed intentionally. Existing uncommitted workspace changes were preserved. No commit or push was made. Work stopped after Stage 3.
