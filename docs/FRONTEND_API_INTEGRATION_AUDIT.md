# HireX Phase 4 — Frontend/API Integration Audit

**Method:** compare client path strings/payload-building code against backend route decorators and `docs/API_SPEC.md`. This is static; no request was sent. No backend app import or DB interaction was performed.

## Route-family comparison

| Client workflow | Frontend calls | Backend route match | Finding |
|---|---|---|---|
| Authentication/profile | `/api/auth/login`, `/register`, `/me`, `/api/profile`, photo, reset request/confirm | Matches `main.py` routes and payload names in `API_SPEC.md` | No path/method mismatch found by source comparison. Root helper handles 401; reset is public. |
| Jobs/applications/resumes | `/api/jobs` GET/POST/PUT/DELETE; `/api/applications/my`; `/api/applications?job_id=…`; `/api/resumes/upload` multipart | Matches core API routes | Upload field names `application_id` and `file` match backend. Candidate application list search defect is client-side (INT-01), not API mismatch. |
| ATS/reports | `/api/ats/analyze/{id}` POST; `/api/ats/{id}` GET; `/api/reports/{id}/{pdf|docx}` GET with bearer | Matches routes | Report uses separate `fetch`, handles non-OK and 401, then creates browser download. Actual response content/disposition/pagination not tested. |
| Admin analytics/directory | `/api/admin/analytics`, `/api/admin/candidates` with filters/limit/offset; candidate detail | Matches `main.py` routes | Root directory uses 25-page limit; Final Analysis uses 100-page offset. Query and server filtering behavior not exercised. |
| Assessment | Subjects/topics/questions, extract/import/generate/validate, exams/duplicate/publish/release/delete, mine/practice/start/attempt answers/submit/grade, analytics and CSV reports | Route paths align with `assessment_api.py` and `API_SPEC.md` | No static path mismatch identified. Request bodies are mostly built from form state; runtime request validation not tested. |
| Interviews | `/api/interviews`, `/status`, `/options`, `/{id}`, `/start`, `/resume`, `/question`, `/answer`, `/events`, `/complete`, `/recording`, `/review`, `/analytics` | Route paths align with `interview_api.py` | Candidate and admin UI actions exist. Backend role gap SEC-01 remains; frontend hiding/role views are not a security control. |
| Final Analysis | Admin analytics, candidates (limit/offset), assessment admin attempts, interview analytics/list; student own apps/mine/interviews; candidate ATS/interview/recording detail | Paths match backend routes | Dataset caps differ from aggregate coverage; see API-04. Error handling returns partial views. |

## Verified integration issues

| ID | Severity | Evidence | Effect |
|---|---|---|---|
| API-01 | MEDIUM | Root `api()` clears token/user on 401; wrappers in `AssessmentModule.jsx`, `InterviewModule.jsx`, and `FinalAnalysisModule.jsx` only throw/show errors. | Expired/invalid session in a feature module does not consistently return to login or clear stale client auth. User may see repeated unauthorized errors until navigating through root API. |
| API-02 | LOW | Root uses `API + path`; Assessment uses `${apiBase}${path}`; Interview uses `${apiBase}/api/interviews`; Final Analysis alone strips a trailing slash. | `VITE_API_URL` with trailing slash may create double slashes and route failures in root/assessment/interview requests. The documented local default is empty, so this is configuration-dependent. |
| API-03 | MEDIUM | Applications table writes search text to `window._search`; table filter reads it during React render, but there is no state setter. | The displayed filter does not update as the user types unless an unrelated render occurs. Not an API defect. |
| API-04 | MEDIUM | Admin Final Analysis loads `/api/interviews` (backend returns up to 250) and `/api/assessments/admin/attempts` (backend caps at 1000), then candidate drill-down filters these lists. Interview analytics can summarize latest 1000 sessions. | Candidate-level interview/assessment detail can omit older records while aggregate chart totals cover a larger window. No explicit “showing most recent” cue appears in the candidate detail. |
| API-05 | LOW | Student Final Analysis uses `/api/assessments/mine`, whose backend attempt list is capped at 100, and `/api/interviews`, capped at 250; UI presents summary without pagination. | Older self results may be absent from visible totals/history after caps are reached. |
| API-06 | LOW | Some dashboard/final-analysis loads use `Promise.allSettled` and render available responses after others fail. | Partial data is an intentional resilience choice, but charts/cards can omit one module; final-analysis shows a combined error, while root dashboard's optional data can be less obvious. |

## Status/error/refresh review

- Root helper parses JSON `detail`, maps non-JSON to status text, clears token on 401 and shows ATS retry action. It does not provide a universal retry for other mutations.
- Assessment wrapper maps network failure and JSON detail to a message; 401 is not special. It returns `Response` objects for non-JSON downloads; module download handler processes the blob. No global cancellation/debounce behavior was identified for all filters.
- Interview wrapper parses JSON errors and tracks local `busy/error/notice`; it does not clear auth on 401. Browser media/provider failure paths are locally surfaced.
- Final Analysis wrapper parses JSON errors but does not clear auth on 401. It aggregates with `Promise.allSettled`, retaining partial datasets and listing failures.
- Mutations generally call `load()` or update local state, but refresh ordering, duplicate submission races and stale response races were not runtime tested.
- Request and response shapes appear aligned for the traced route families; no 400/403/404/409/422/500 request was made. All runtime status behavior is unknown.

## Configuration

`VITE_API_URL` defaults empty and Vite proxies `/api` to `127.0.0.1:8000`. Trailing-slash normalization differs among clients. There is no typed/generated API client; frontend and backend contracts are maintained independently. Floating `latest` dependency declarations increase future compatibility risk even with the current lockfile.
