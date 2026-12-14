# HireX Phase 4 — Frontend Architecture Audit

**Scope:** source-only inspection of the React/Vite frontend and related package/config files. No redesign, source edit, browser run, build, app server, real account or candidate data was used. Implementation classifications below mean the source path is present; they do not claim runtime success.

## Architecture inventory

| Area | Current implementation | Audit finding |
|---|---|---|
| Entry | `frontend/src/main.jsx` mounts `<App />`; imports `style.css` then `design-system.css`. | No application-level error boundary or router at entry. |
| Navigation | `frontend/src/App.jsx` owns `page`, `pageHistory`, role navigation arrays and conditionally renders pages. | No URL route/deep-link state. Browser refresh/back does not follow feature history; the in-app Back button uses React state. Page, modal, profile, dashboard, API and ATS-report logic all live in one root component. |
| Authentication | Root keeps token/user in state and `localStorage`; initial `load()` calls `/api/auth/me`; role navigation is based on returned DB role. | Token persistence is convenient but exposes bearer token to same-origin script; see Phase 3 SEC-08. A 401 clears root token, but feature-module clients do not share this behavior. |
| API access | Root helper in `App.jsx`; separate fetch wrappers in `AssessmentModule.jsx`, `InterviewModule.jsx`, `FinalAnalysisModule.jsx`. | Four parallel request/error implementations duplicate headers, base URL, JSON parsing, 401 behavior and error display. The configured base URL is concatenated without consistently trimming a trailing slash. |
| Pages/modules | Root implements dashboards, candidate/job/application/resume/profile/ATS screens. Separate modules implement assessments, interviews and final analysis. | Feature separation exists but shared loading, notices, dialogs, API and data models are not centralized. Root and modules use large, dense components and long compressed JSX lines, raising change/debug cost. |
| State | Local React `useState`, effects, refs and callbacks; no context/state package. | Root owns many unrelated states; child modules duplicate server data and refresh logic. `window._search` is used as mutable global for applications search rather than React state (broken interaction, INT-01). |
| Reusable UI | Small helpers/components exist: avatars, charts, tables, ATS evidence/report sections; module-specific controls. | No shared Button/Input/Dialog/DataTable/Toast/API-client system. Shared classes are applied inconsistently. Native `window.confirm` is used for some destructive actions. |
| Styles | `style.css` followed by `design-system.css`; shared tokens plus many legacy/component rules. | Repeated selectors, hard-coded colors and `!important` overrides create a deep cascade. Measurements below are source declarations; actual computed styles are not browser-verified. |
| Error handling | API wrappers convert network/status errors to page-local notices; final-analysis has a class error boundary. | Error boundary covers Final Analysis only; root, assessment and interview rendering errors have no equivalent recovery boundary. Per-feature 401 handling is inconsistent. |
| Environment/build | Vite proxy `/api` to `http://127.0.0.1:8000`; `VITE_API_URL` is read by client. Package scripts are `dev` and `build`. | Manifest uses floating `latest` for React, React DOM and Vite although lockfile resolves versions. No lint/test script or CI workflow was found. The dev server binds `0.0.0.0`; that is development configuration, not deployment security evidence. |

## Page inventory (role and component ownership)

The shell has no URL route; these are `page` state values and navigation aliases.

| Page/state | Intended role | Main source/components | Source-traced data/actions |
|---|---|---|---|
| Sign in / registration / reset | Public; signup creates student | Root auth shell and `StudentRegistrationFields` | Login/register, OTP request/confirm, show/hide password, photo crop/upload; calls `/api/auth/*` and `/api/profile/photo`. |
| Dashboard | Student and admin | `StudentDashboard`, `AdminDashboardInsights`, `AdminCharts` | Root loads profile, jobs, applications; assessments/interviews load as optional aggregates. Student metrics use own result arrays; admin charts use analytics API. |
| Candidates / Candidate Detail | Admin | `CandidateTable`, directory filters, candidate detail state | `/api/admin/candidates` paginated list, `/api/admin/candidates/{id}` drill-down, candidate photo. Search/filter/pagination are implemented in root. |
| Analytics | Admin | Root ATS recruitment analytics view and `AdminCharts` | Uses already-loaded `/api/admin/analytics` data; route state exists but is not a separate item in current sidebar (Final Analysis is the navigation destination for cross-module reporting). |
| ATS Screening | Admin | Root ATS filter form, candidate table and `AdminCharts` | `/api/admin/analytics` and paginated `/api/admin/candidates`; filtering applies department/register/search/job/status/score/date values to chart/table. |
| Job Roles / Available Jobs | Admin / student | Job cards and create/manage dialogs | `/api/jobs`, create/update/deactivate; student can apply via `/api/applications`. Available Jobs renders through the student resume-screening view; student nav uses Resume Screening rather than a distinct Jobs item. |
| My Applications | Student; admin sees candidate applications | Application table | `/api/applications/my`; resume upload, ATS analysis/open result and list search. Search uses `window._search` rather than state. |
| ATS Screening / Resume | Admin / student | `StudentResumeScreen` and upload controls | Jobs/applications loaded from APIs; resume upload, analysis/retrieval and status. Admin route is label “ATS Resume Analysis”; student’s “Resume Screening” alias includes available roles and applications. |
| ATS Analysis | Student owner/admin | `ATSAnalysisReport`, evidence charts/disclosures | `/api/ats/{id}` plus authenticated PDF/DOCX report download. Four local report sections and score/evidence presentation exist. |
| Assessments / Tests & Assessments | Admin / student | `AssessmentModule` | Role-separated sections; catalog, question bank, imports, AI preview, exam CRUD/publish/duplicate, assignments, analytics/grade/report; student practice/take/save/submit/results. |
| AI Interviews | Admin / student | `InterviewModule` | Admin schedule/list/report/review/delete recording; student preflight, consent, camera, speech/typed responses, timer, completion. Browser APIs/provider are prerequisites. |
| Final Analysis | Admin / student | `FinalAnalysisModule` | Admin aggregate charts and candidate/module drill-down; student’s own ATS/assessment/interview summaries. Own error boundary exists here. |
| Profile | Admin / student | Root profile/settings panel and `CropDialog` | `/api/profile`, photo upload/delete, password-reset OTP. User data limited by own token; admin and student profile fields differ. |

## Maintainability and reliability findings

1. **Root component is an application container for most concerns.** `App.jsx` owns auth, navigation, dashboard aggregation, profile, job CRUD, candidate search, ATS workflow, downloads, global notices and dialogs. This makes state dependencies and regressions difficult to isolate.
2. **API logic is duplicated.** The root helper invalidates token on 401; Assessment/Interview/Final Analysis wrappers display an error but do not clear stored token/user. Header construction, `apiBase` normalization and error parsing differ.
3. **No URL routing.** Feature selection, candidate detail and ATS analysis are in-memory only. Direct links/bookmarks and browser history are unavailable; refreshing resets to initial page state.
4. **Error recovery is uneven.** Final Analysis has an error boundary (`FinalAnalysisModule.jsx`); there is no root boundary, so a render-time exception elsewhere can blank the app. Page-level API states do not catch React render errors.
5. **Styles are hard to reason about.** `design-system.css` repeats key selectors; e.g. `h1`, `h2`, `h3`, `body/#root`, `.topbar`, and module roots appear repeatedly. Many `!important` overrides and hard-coded per-module colors weaken tokens. Source has declared CSS font sizes from 18px through 94.05px and controls up to 82.5px high; computed layout is unknown.
6. **Dependency reproducibility risk.** `frontend/package.json` uses `latest` for React, React DOM and Vite, while `package-lock.json` records concrete package resolution. `npm ci` will use the lockfile; fresh lock regeneration can move major versions.
7. **Generated `frontend/dist` exists.** This audit did not build or compare it with current source; synchronization is unknown and preserved.

## Source-level interaction defects / risks

- Applications/candidate search mutates `window._search` from an input handler, while rows read that global during render. The handler does not set React state, so typing alone does not trigger filtered rendering (INT-01, **BROKEN by source logic**).
- Feature modules do not share root 401 logout behavior. Expired token requests in assessment/interview/final analysis surface local errors and retain the client token state (API-01, **PARTIALLY WORKING**).
- Root fetches `API + path`; Assessment uses `${apiBase}${path}`; Interview uses `${apiBase}/api/...`; Final Analysis strips one trailing slash. A `VITE_API_URL` ending in `/` can produce `//api/...` in three paths (API-02, **configuration-sensitive**).
- No loading lock is apparent on root login/register submission, and job apply action is not centrally protected against repeat clicks. Backend rejects normal duplicate applications, but duplicate prevention has a concurrent insert race per Phase 2. Browser/double-click outcome not tested.
- Some noncritical data requests use `Promise.allSettled`, correctly preserving partial views but making a page look complete while one module's data is missing unless the page notice is seen. Final Analysis reports which sources failed; admin dashboard uses optional module aggregates.
- Root error notice and assessment errors are not consistently announced with `role="alert"`/live regions. Final Analysis boundary error is `role="alert"`; interview has a `role="status"` for processing state.

## Role/navigation/security consistency

Role-specific sidebars hide modules, but frontend visibility is not authorization. Backend checks remain authoritative. Phase 3's interview authorization gap (admin may invoke question/answer/events/complete for an active interview) persists regardless of hidden controls. See [AUTHORIZATION_MATRIX.md](AUTHORIZATION_MATRIX.md) and Phase 3 SEC-01. Student dashboard/profile paths are populated using current-user APIs; no alternate student ID is supplied by those client flows.

## Verification limits

No runtime browser, React build, test suite, accessibility scanner, dependency audit, API request, or backend was started. Package discovery found no Playwright/Cypress/Vitest/Axe test files or installed Playwright/Axe packages. Browser workflow is **BLOCKED**: backend import/startup can initialize/migrate/seed the hard-coded workspace SQLite database, and the Phase 4 rules prohibit testing with real accounts/data. Findings are static source evidence only.
