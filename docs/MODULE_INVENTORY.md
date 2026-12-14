# Module inventory

Inventory derived from route decorators, model declarations, frontend references and existing test files. No tests were run for this discovery. **Tests** column means source test coverage found, not a passing result.

| Module | Backend | Frontend | Database | Tests | Status |
|---|---|---|---|---|---|
| Authentication and role provisioning | `main.py`, `auth.py`, `bootstrap_admin.py` | Auth card, role-based shell | `users`, `password_reset_codes` | `test_account_admin_api.py` | IMPLEMENTED; OTP mail requires SMTP; no public admin signup |
| Profile and profile photo | `main.py` | Profile/settings form, crop dialog, circular avatars | User profile columns and photo path | Account/admin tests include photo validation/profile updates | IMPLEMENTED; department list is frontend constant |
| Job roles | `main.py` | Job role cards, create/manage dialogs | `jobs` | Indirectly exercised in account/admin fixtures; no dedicated job CRUD test suite found | IMPLEMENTED |
| Applications and resumes | `main.py` | Resume Screening, applications table, upload controls | `applications`, `resumes` | Ownership test and admin directory tests touch application paths; no comprehensive parser/upload matrix found | IMPLEMENTED; local storage and text extraction only |
| ATS scoring | `services/scoring.py` | ATS analysis view; 4-part student report; admin analytics | `ats_results` stores per-application score/details | `test_project_aware_scoring.py`; admin analytics test | IMPLEMENTED; heuristic, not embedding/ML model |
| ATS export | `main.py` report helpers | PDF/DOCX report buttons | Uses stored ATS detail | No dedicated report export tests found | IMPLEMENTED by source; rendered page counts not audited |
| Assessment catalog and question bank | `assessment_api.py`, `assessment_service.py` | Admin subjects/topics, bank, document import, AI preview | Subject/topic/question tables | Assessment unit tests | IMPLEMENTED; AI generation depends on OpenAI key |
| Assessment exams, attempts and scoring | `assessment_api.py`, helper functions | Admin exam publishing/results/grading; student assigned/practice/player/history/results | Exam snapshots, assignments, attempts, responses | Assessment unit tests cover publish/start/save/submit, negative scoring, release, authorization, snapshots, limits and practice | IMPLEMENTED; runtime/browser timing not tested here |
| Assessment reports | `assessment_api.py` | CSV download actions | Reads attempts | Tests exercise metrics but no dedicated download response assertions found | IMPLEMENTED by endpoint/UI source |
| AI interview scheduling and question/evaluation | `interview_api.py`, `interview_service.py` | Admin schedule/list/review; student preflight/live experience | Session, turns and events | No interview test file found | PARTIALLY IMPLEMENTED; external provider key required for generation/evaluation |
| Interview media and review | `interview_api.py` | Camera/mic UI, recording upload/review/delete, recruiter notes | Session recording path/consent, review notes | No interview media/consent tests found | PARTIALLY IMPLEMENTED; local files/browser support and consent policy outside source |
| Final analysis and dashboards | `main.py`, assessment and interview APIs | Dashboard and `FinalAnalysisModule.jsx` | Aggregates core/assessment/interview records | Admin analytics data test; no frontend component tests | IMPLEMENTED by source; client aggregates some independently fetched endpoints |
| Notifications | None found | Disabled topbar button titled unavailable | None | None | NOT IMPLEMENTED |
| Deploy/operations and retention | No infrastructure/config beyond local app | N/A | Local SQLite/files only | None | NOT IMPLEMENTED / UNKNOWN depending capability |

## Connectivity and maintenance observations

- Frontend feature modules reference their corresponding API route families. Static source search found no frontend caller for `GET /api/profile` (the shell reads `/api/auth/me`) or `GET /api/jobs/{jid}` (job cards are loaded from `/api/jobs`); retain as potentially unused endpoints pending runtime/API client audit.
- `backend/app/services/scoring_backup.py` has no import/reference found in source; appears to be a disconnected backup copy. Its intended lifecycle is UNKNOWN.
- There is duplicated styling between `style.css` and `design-system.css`, with repeated overrides and some old green/teal module rules. This complicates predicting computed styles.
- Several fetch clients are separately implemented in root and feature modules; no shared typed client or generated OpenAPI client exists.
- No standalone duplicate page component or nonfunctional visible button was conclusively identified through this source-only inventory. The notification button is intentionally disabled and clearly marked unavailable. Runtime confirmation of every action remains outstanding.
- Build outputs and local candidate uploads are present in the working tree; avoid changing these while performing documentation-only or unrelated work.
