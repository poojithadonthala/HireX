# HireX Phase 4 — Interaction Inventory

**Status convention:** `PARTIALLY WORKING` means the handler and API path are present in source, but behavior was not runtime-tested. `BROKEN` means static control/state wiring is internally ineffective. `UNKNOWN` means the result depends on runtime/browser/device/provider behavior. This inventory groups repeated controls by page and workflow; it does not imply a click test occurred.

## Public/authentication

| Page/control | Static status | Evidence / limitation |
|---|---|---|
| Login form, email/password, show/hide password, submit | PARTIALLY WORKING | Calls `/api/auth/login`; token saved and root loads account. No browser/API test; submit has no visible loading lock, so duplicate submits are possible. |
| Switch login/register/forgot-password views | PARTIALLY WORKING | React auth mode changes. Browser keyboard/focus state unknown. |
| Student registration fields/validation | PARTIALLY WORKING | Labeled native fields and required/pattern constraints; calls student registration route. Backend fields differ in requiredness; backend remains authoritative. |
| Profile photo choose/crop/zoom/use | PARTIALLY WORKING | File selection + `CropDialog` canvas crop; crop upload is afterward. Canvas/file browser support unknown. |
| OTP request/confirm, reset password | PARTIALLY WORKING | Calls request/confirm API and displays response/error; delivery requires SMTP and was not triggered. |

## Shared shell and navigation

| Control | Static status | Evidence / limitation |
|---|---|---|
| Role-specific sidebar links | PARTIALLY WORKING | React state changes page; backend authorization is separate. No URLs/deep links. |
| Mobile menu open/close | PARTIALLY WORKING | React `mobile` state and CSS breakpoint. Not device-tested. |
| In-app Back arrow | PARTIALLY WORKING | Pops `pageHistory`; not browser history and disabled when empty. |
| Account dropdown, profile/settings, sign out | PARTIALLY WORKING | State-controlled dropdown; sign out removes local token. No server revocation. |
| Notification icon | VISUAL ONLY / intentionally disabled | `disabled` with title/accessible unavailable label; notifications are not implemented. |
| Root success/error notices and retry | PARTIALLY WORKING | State-backed notices; retry shown for ATS analysis. Screen-reader announcements are inconsistent. |

## Student workflows

| Page/control | Static status | Evidence / limitation |
|---|---|---|
| Student dashboard cards, upcoming events, chart and profile CTA | PARTIALLY WORKING | Values are derived from own apps, jobs, assessment/interview data. Optional module API failures can omit data; no live aggregation check. |
| Resume screening: job selection/application, upload/replace, analyze | PARTIALLY WORKING | API-backed apply/upload/analyze and loading notices. No file/API run; submit duplicate guard not proven. |
| My Applications: search and result actions | **BROKEN (INT-01)** | Input mutates `window._search`; row filter reads it only during render. No React state update on typing, so filtering does not refresh on input. Result-open/upload buttons are handler-backed. |
| ATS analysis sections/tabs/evidence disclosures | PARTIALLY WORKING | React state and saved API result drive the report; PDF/DOCX use authenticated fetch/download. Export opening/pagination not tested. |
| Available/assigned assessments and independent practice | PARTIALLY WORKING | `AssessmentModule` fetches catalog, mine/practice; API handlers exist. No account/test execution. |
| Assessment question navigation, answer autosave, timer, submit, result review | PARTIALLY WORKING | Refs/save queue/submit lock and handlers are source-present. Deadline, browser sleep, network-loss and duplicate submit behavior not run. |
| Student interview preflight/consent/start/resume | PARTIALLY WORKING | Uses camera/mic access, MediaRecorder and consent API. Requires secure context/device permission/browser support. |
| Interview repeat/speech/typed response/submit/continue/finish | PARTIALLY WORKING | Speech APIs with typed fallback, answer API persistence and finish flow present. Provider and browser behavior not tested. |
| Student Final Analysis tabs/refresh | PARTIALLY WORKING | Reads own application/assessment/interview APIs. Assessment mine is capped at 100 attempts and interview list at 250 sessions; older records may not appear. |
| Profile edit/photo crop/remove/password reset | PARTIALLY WORKING | API-backed fields/actions and crop dialog. No API or image rendering test. |

## Admin workflows

| Page/control | Static status | Evidence / limitation |
|---|---|---|
| Admin dashboard cards/charts/quick actions | PARTIALLY WORKING | ATS analytics and jobs/apps; assessment/interview API data is loaded as optional module data. No dataset validation. |
| Candidate directory search/filter/pagination/detail | PARTIALLY WORKING | API-backed query and 25-row pagination; source table has clickable `<tr>` and nested button. Keyboard row activation is missing. |
| ATS Screening filters, charts and candidate pagination | PARTIALLY WORKING | Filter form updates API query and loads analytics plus 25-row candidate page; browser persistence/filter results untested. |
| Recruitment Analytics summary/charts | PARTIALLY WORKING | Separate admin `Analytics` page state renders stored ATS analytics, but it is not a separate current sidebar link. |
| Job create/edit/deactivate | PARTIALLY WORKING | Forms call POST/PUT/DELETE; delete uses native confirm; server errors are shown. No browser/backend run. |
| Candidate application list/search | **BROKEN (INT-01)** | Same global `window._search` render issue as student application list. Admin sees endpoint-permitted candidate data. |
| ATS screening/admin candidate review | PARTIALLY WORKING | Routes and owner/admin API paths exist. Client navigation visibility does not enforce backend security. |
| Assessment subject/topic CRUD | PARTIALLY WORKING | `AssessmentModule` handlers call routes. Dialog/validation/backend results not tested. |
| Assessment question bank search/filter/edit/deactivate/import | PARTIALLY WORKING | APIs and selected-import/document extraction handlers are present. File/parser behavior unknown. |
| AI question generate/validate/save | PARTIALLY WORKING | Optional API flow; provider key/service needed. External provider not invoked. |
| Exam create/edit/duplicate/publish/answer release/deactivate | PARTIALLY WORKING | API calls and status state exist. No lifecycle/browser checks. |
| Assessment results/analytics/manual grading/CSV download | PARTIALLY WORKING | APIs and client actions exist. CSV formula-injection issue documented in Phase 3; no export opened. |
| Interview schedule/list/report/recording/review/delete | PARTIALLY WORKING | APIs plus forms and confirmation on delete; provider/video capabilities unknown. Candidate-side authorization gap is in Phase 3 SEC-01. |
| Final Analysis module tabs, candidate search, pagination, drilldown | PARTIALLY WORKING | React state and APIs are present. Candidate list paginates 100; assessment attempts cap at 1000, interviews at 250; module analytics/list coverage differs. |
| Profile/settings | PARTIALLY WORKING | API-backed profile/photo/reset; admin/student forms differ. No live validation. |

## Duplicated / context-specific interactions

- Search controls: dashboard/admin directory uses React query state; the `My Applications`/candidate application list uses mutable `window._search` (broken).
- API notices/loading are implemented separately in root, Assessment, Interview and Final Analysis. Error parsing and 401/logout behavior differ.
- Destructive actions: job deactivation uses `window.confirm`; interview recording delete uses `window.confirm`; assessment delete confirmation is implemented in its module. No shared dialog service.
- Main app button/link targets are predominantly native `<button>` controls with handlers. Notification is explicitly disabled. No control was classified as “working” in a runtime sense because no browser run occurred.
