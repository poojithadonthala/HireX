# Phase 5 summary — ATS intelligence, scoring and report integrity

## Executive result
Phase 5 was completed as an audit-only review. The active ATS is a deterministic lexical/rule-based scorer, not a trained ML or embedding-based model. The declared weights sum to 100%, but several correctness and integrity issues affect interpretation of eligibility, skill evidence, stale analyses, stage labels, and exports. No remediation was performed.

## Critical findings
No confirmed critical-severity defect was established by this source-only audit. Runtime exploitability and production impact were not tested.

## High-priority findings
1. Related capabilities can satisfy required-skill gate. Synthetic CNN/deep-learning wording marks required TensorFlow as matched while exact match is false.
2. Editing job criteria does not invalidate stored analysis. Results and analytics can be stale; report may combine current job title with old score/details/threshold.
3. Candidate application stage is assigned from score alone, while qualification also requires all required skills, creating contradictory status/stage.

## Medium-priority findings
1. Configured minimum ATS score 0 is converted to 60 by `or 60` logic; confirmed by safe synthetic probe.
2. Projects contribute to experience score and the separate project score, overlapping evidence.
3. Education eligibility has a fixed 60 cutoff, ignores missing levels, assumes CGPA scale if denominator absent, and is separate from ATS qualification; no stream restrictions.
4. PDF may silently truncate page content and replaces unsupported Unicode; DOCX's four logical sections do not enforce four physical pages.
5. Export summaries truncate evidence and lists; certification scoring is count-based, experience dates/duration are not extracted.
6. Scanned PDFs are unsupported without OCR; extraction is parser-dependent and no content hash deduplication was found.

## Low-priority findings
- PDF/DOCX report deduplication across sections may remove repeated text with distinct meanings.
- A short explicit skill bullet can be missed by minimum sentence-length logic.
- Fixed lexical alias/concept dictionaries limit coverage and can cause both false positives and false negatives.

## Verified capabilities
- PDF and DOCX extraction paths; size/type checks; owner/admin access checks at upload and result routes.
- Rules-based section, skill, project, education, experience, certification, expression, and job relevance details.
- Persisted component scores and weights; separate education eligibility.
- One stored ATS result per application with API/display/analytics/report read paths.
- Four-section export generation with PDF page labels and DOCX page breaks.

## Missing or unverified capabilities
- No trained scorer, embedding model, calibration dataset, accuracy/precision/recall, bias audit, or verified skill claims.
- No OCR for scanned documents; no robust layout-aware multi-column extraction.
- No reliable employment duration/date, certification issuer/validity, branch restriction, or conflict resolution.
- No job-version snapshot/reanalysis invalidation.
- No runtime/browser report comparison, export rendering/page-count verification, database test, or cross-account API probe.

## Scoring discrepancies and evidence issues
The implemented formula is documented in [ATS_SCORING_AUDIT.md](ATS_SCORING_AUDIT.md). Weight total is 100%; output is clamped and rounded to integer. Key mismatches: threshold zero defaulting, related-as-matched gate, overlapping project contribution, status/stage divergence. Evidence is lexical/inferred and does not handle negation or verify authorship, proficiency, recency, or outcomes.

## Report consistency
Stored score/detail are generally reused by student/admin views and aggregate charts. Job changes can make these stale. Exports use stored score/detail alongside live candidate/job identity, compact data, and have pagination/encoding limitations. No real reports were generated.

## Test coverage and blocked verification
Existing project-aware scoring tests cover several exact/related cases and output consistency, but not broad calibration, boundary behavior, education, extraction robustness, stale-job invalidation, report contract/pagination, or student/admin isolation. Two synthetic probes were safely run by loading only `scoring.py` directly: threshold 0 becomes 60; related CNN evidence marks TensorFlow matched though non-exact. Existing unittest modules, app startup, browser/API tests, PDF/DOCX generation, and real-data validation were not run because importing the app can initialize the workspace database. No accuracy metrics are claimed.

## Recommended remediation order (proposal only)
1. Define evidence semantics and ensure specific required technologies require appropriate explicit evidence.
2. Version or invalidate scores when role criteria change; align candidate status and application stage.
3. Correct zero-threshold handling and review overlap between experience/project components.
4. Add synthetic isolated scorer regression tests for boundaries, negation, duplicates, education and parser edge cases.
5. Validate export contracts and physical pagination with synthetic records in an isolated DB/filesystem.
6. Evaluate parser quality and OCR needs; establish a labeled, consented validation set before making accuracy claims.

## Safety / scope
Only documentation was written. No source, configuration, tests, database/schema/data, uploads, build output, candidate record, or external provider was changed or used. Existing uncommitted application changes were preserved. Phase 6 and remediation were not started.
