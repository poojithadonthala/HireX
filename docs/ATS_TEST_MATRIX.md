# ATS synthetic test matrix — Phase 5

Status meanings: **PASS** means source behavior matches stated expected behavior; **FAIL** means a verified mismatch; **NOT TESTED** means static inference only or no execution; **BLOCKED** means unsafe to execute under the required isolation constraints. Two scorer probes were executed by direct file loading with synthetic strings only. Existing app test modules were not run because their `app.*` imports initialize the workspace DB.

| ID | Scenario | Expected behavior | Actual finding | Status | Evidence |
|---|---|---|---|---|---|
| ATS-01 | Exact required skill in project | Identify exact skill and associated evidence | Exact matching path exists; existing test covers a TensorFlow project mention, not calibration | NOT TESTED | `skill_match`; `test_project_aware_scoring.py` |
| ATS-02 | Case-insensitive skill | Case-only variation should match | Normalization lowercases | NOT TESTED | `normalize` |
| ATS-03 | Configured synonym/alias | Alias should normalize to same skill | Selected aliases are implemented; coverage is not exhaustive | NOT TESTED | `normalize`, alias maps |
| ATS-04 | Related capability vs explicit technology | Related capability must not prove specific tool | CNN/deep learning produced TensorFlow `matched=True`, `exact_match=False`, related score 60 | FAIL | Isolated synthetic probe; `skill_match`, qualification gate |
| ATS-05 | Broad frontend description vs React | Do not infer React without evidence | Source maps web/frontend capability to related React evidence; existing test checks related result only | NOT TESTED | capability map; existing test |
| ATS-06 | Negated or aspirational claim | Must not count as current skill | No robust negation/tense handling found | NOT TESTED | `contains_term`, evidence extraction |
| ATS-07 | Repeated same skill mentions | Repetition should not multiply single configured skill | Per skill score is not mention-count-based; cross required/preferred overlap is possible | NOT TESTED | `unique`, scoring aggregators |
| ATS-08 | Missing sections | Missing section should be represented and score effect clear | Section-presence quality heuristic; score impact is not separately regression-tested | NOT TESTED | `resume_quality_score` |
| ATS-09 | Education threshold boundary 59/60 | 59 below and 60 at fixed eligibility threshold | Source says fixed 60 comparison; no isolated boundary probe run | NOT TESTED | `education_eligibility` |
| ATS-10 | Missing education values | Missing should be distinguishable from failure | Missing levels ignored; all missing => Not Available/null | NOT TESTED | `education_eligibility` |
| ATS-11 | Ambiguous CGPA scale / conflicting values | Explicit scale and conflict should be handled transparently | Missing denominator assumes 4 or 10 based on magnitude; first-match regex; no conflict resolution | NOT TESTED | `extract_degree_result` |
| ATS-12 | Employment dates and overlaps | Parse duration/current job/overlap accurately | No date-range/duration extraction found | NOT TESTED | `experience_score` |
| ATS-13 | Project boundary/name/duplicate attribution | Keep tools and outcomes linked to correct project | Heuristic line/heading extraction; no robust duplicate or provenance check | NOT TESTED | `extract_projects` |
| ATS-14 | Unsupported project outcome metric | Do not assert an outcome without evidence | Regex detects numeric outcome signal; no verification | NOT TESTED | `projects_score` |
| ATS-15 | Certification issuer/date/duplicate/relevance | Extract and validate fields | Line count score only; these fields/validation are absent | NOT TESTED | `certifications_score` |
| ATS-16 | Score boundaries | Returned total must remain within 0–100 | Source clamps final aggregate; only one synthetic score observed | NOT TESTED | `analyze` |
| ATS-17 | Minimum threshold 0 | Honor configured threshold zero | Probe returned reported threshold 60 for configured 0 | FAIL | Isolated synthetic probe; `minimum_score` expression |
| ATS-18 | Empty resume/short extracted content | Gracefully reject or return documented score | Upload path rejects very short extracted text; scorer direct behavior not covered here | NOT TESTED | upload validation |
| ATS-19 | Corrupt, scanned, oversized document | Safe error, OCR capability where expected | Parser exception/size error paths exist; no OCR; not executed | NOT TESTED | `upload` |
| ATS-20 | Malformed document upload | No partial/orphan file after parser failure | Catch path attempts file cleanup; no runtime verification | NOT TESTED | `upload` |
| ATS-21 | Reanalysis after job requirement edit | Old result should be versioned or invalidated | No invalidation found; mixed live-label/stored-result risk | FAIL (static) | job update and report path |
| ATS-22 | Status and stage agreement | Stage should reflect all qualification conditions | Stage uses score only while status also checks required evidence | FAIL (static) | `/api/ats/analyze/{aid}` |
| ATS-23 | Stored result vs API/dashboard/chart score | Same persisted score should be used | Static trace indicates stored result source; runtime contract not exercised | NOT TESTED | ATS GET, app JSON, analytics |
| ATS-24 | PDF/DOCX matches stored result and fits 4 pages | Content and pagination should be complete and bounded | PDF truncates overflow; DOCX page count not guaranteed; report compacts fields | FAIL (static) | `_ats_export_pages`, exports |
| ATS-25 | Student/admin isolation of report IDs | Unauthorized caller should not see other candidate report | Ownership helper used in report fetch; no runtime authorization test run | NOT TESTED | `report_data`, `owned` |

## Execution record
Only ATS-04 and ATS-17 were executed as direct synthetic `analyze()` calls using `importlib.util.spec_from_file_location` on `backend/app/services/scoring.py`. The scorer imports Python standard-library modules only. No `app` package, DB, candidate data, files, providers, or external API was accessed. Outcomes are in the Actual finding column. Existing tests were reviewed but not run due to app import side effects.
