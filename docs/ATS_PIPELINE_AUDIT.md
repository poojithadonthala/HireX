# ATS pipeline audit — Phase 5

## Scope and method

Static trace of resume upload, extraction, scoring, persistence, display, analytics and export paths. Two synthetic scorer probes were loaded directly from `scoring.py`, without importing the app package. No database, candidate records/files, or providers were accessed.

## End-to-end pipeline

| Stage | Implementation | Input → output | Handling and limitations |
|---|---|---|---|
| Upload | `backend/app/main.py`, `upload`, approx. lines 229–264 | Application ID and PDF/DOCX → local file and resume record | Owner/admin check; extension/MIME allowlist; 8 MiB bounded read. File is written before parsing. Whole-second generated filename can collide. |
| Extraction | Same `upload` function | PDF text via pypdf page iteration; DOCX paragraphs and tables via python-docx → extracted text | Parse exceptions and too-short text trigger error/cleanup. No OCR, so scanned PDFs are unsupported. No explicit page/complexity bound; multi-column order depends on parser. |
| Text/section processing | `backend/app/services/scoring.py`: `normalize`, `detect_sections` | Extracted text → normalized text and heuristic sections | Lowercase, aliases, whitespace and heading rules. Unrecognized text may end in general bucket. No layout-aware parsing. |
| Candidate/education/skills | Scoring service: evidence helpers and education parsers | Resume sections → skill records and education eligibility | Lexical/rule based. No contact/identity extraction in the scorer. No credential verification. |
| Experience/projects/certifications | `experience_score`, `extract_projects`, `projects_score`, `certifications_score` | Sections → heuristic component scores and evidence | Fixed lexicons, line/sentence heuristics; no reliable date duration, issuer, project provenance, or claim verification. Project content also feeds experience score. |
| Job match/scoring | `job_description_relevance`, `skill_match`, `analyze` | Job title/description/skills + resume text → integer score and detail JSON | Token/term overlap and manually curated related concepts; no embeddings or trained model. |
| Persistence/stage | `main.py`, `/api/ats/analyze/{aid}`, approx. 265–273 | Score/detail → one result per application and application status/stage | Persists scorer result. Status requires score and required skills; stage uses score threshold alone, so they may disagree. |
| Read/aggregate | `main.py` ATS result, candidate and analytics routes; `app_json` | Stored result → student/admin views and charts | Views generally use persisted analysis. Job fields may be live while result is old. |
| Export | `report_data`, `_ats_export_pages`, PDF/DOCX routes, approx. 385–580 | Stored detail → four report sections | Compacts/truncates fields and lists; PDF can silently omit overflow and replaces unsupported Unicode; DOCX page breaks do not enforce a physical four-page maximum. |

## Failure cases

- Unsupported file types and files beyond 8 MiB are rejected. Corrupt parser input is caught; short extracted text is rejected. These paths were not runtime-tested.
- Scanned/image-only PDFs have no OCR path. Very long content is byte-capped, but there is no explicit page-count or parser-complexity limit.
- Repeated headings, multi-column order, and project boundaries depend on heuristics.
- Missing sections are handled as score inputs, not necessarily upload errors.
- No content-hash duplicate-upload detection was found; generated upload names use whole-second timestamps.
- Invalid/deleted references have route guards, but runtime behavior was not exercised.

## Conclusions and evidence

The active scorer is `services/scoring.py`; source search found no active reference to `scoring_backup.py`. The system is a local parser → deterministic rule scorer → persisted JSON → API/UI/export path. This audit does not establish extraction accuracy, deployed configuration, or real-world score validity.

References: `backend/app/main.py:229–278, 332–380, 385–580`; `backend/app/services/scoring.py:56–110, 913–944, 1141–1202, 1665–1747, 1793–1864, 1870–2075, 2096–2418, 2725–3140`; `frontend/src/App.jsx` ATS result components.
