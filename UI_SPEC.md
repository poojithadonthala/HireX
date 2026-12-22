# HireX UI/UX Specification (source inspection)

This document describes frontend source in `frontend/src/App.jsx`, `AssessmentModule.jsx`, `InterviewModule.jsx`, `FinalAnalysisModule.jsx`, `style.css` and `design-system.css`. It does not claim browser visual QA. A rendered layout/device behavior not verified in this discovery is marked **UNKNOWN**.

## Brand, tokens and typography

The active shared tokens are declared at the top of `design-system.css` and loaded after `style.css` from `main.jsx`. Stage 6 restores the documented green-blue identity in the active shared tokens; red remains available for destructive/error states:

| Token | Value |
|---|---|
| `--brand-blue` | `#287eaa` |
| `--brand-blue-dark` | `#206b91` |
| `--brand-navy` | `#102b43` |
| `--brand-red` | `#dc2626` |
| `--brand-red-dark` | `#b91c1c` |
| `--surface` | `#fff` |
| `--page` | `#f3f7f8` |
| `--ink` | `#183347` |
| `--muted` | `#70858f` |
| `--line` | `#dfe9ec` |
| `--soft` | `#edf5f5` |
| `--teal` / `--deep` / `--mint` | `#138574` / `#102b43` / `#e5f5ee` |
| `--radius-card` / `--radius-control` | 14px / 9px |

Older module rules still contain hard-coded colors and later overrides, so actual rendered consistency remains **UNKNOWN** until browser QA. Typography declares Inter/system fallbacks. The current stylesheet contains repeated scale overrides, exceptionally large px values, and later repeated declarations; the code's intended text scale is not a reliable description of the actual on-screen size at a given browser zoom.

## Shared shell and controls

- Authenticated shell: fixed left sidebar with role-specific grouped navigation; top bar with feature Back button, breadcrumb, disabled notification control, account dropdown and sign-out; main content area.
- Sidebar is scrollable and has mobile open/close state in React. The top Back button navigates the in-app page history, not browser history.
- Primary, secondary, danger, text/icon buttons and profile dropdown use shared CSS tokens and focus-visible rules. Hover/disabled behavior is styled; per-button loading states depend on each module implementation.
- Cards use white surfaces, borders, radius and shadow; form controls have focus rings; badges encode common states.
- React icons use Lucide React consistently.
- No general-purpose DataTable/Modal/Toast component library exists; several page components implement their own markup. Shared success/error notices and specific modals are source-present.
- Notification control is disabled with an accessible unavailable label. No notification dataset/API exists.

## Pages and workflows

The UI uses `page` state in `App.jsx`; no router library is declared or used. `src/routes.js` maps each page to a hash address (for example `#/job-roles`, `#/students/12`) so browser Back/Forward, refresh and bookmarks work. `readAddress` in the same file decides what an address asks for: an unknown path or hash shows the 404 page, a page that belongs to the other role shows the 403 page, and a known page while signed out shows sign-in and opens afterwards.

| Page / role | Purpose, components and main actions | API dependencies and states | Responsive/UX notes and status |
|---|---|---|---|
| Sign in / student registration / password reset — public | Auth card; email/password login, show/hide password, student-only form, optional profile photo crop, OTP reset form | Auth and profile photo APIs. Errors surfaced from API; auth switch toggles modes. Loading state is not consistently shown on submit. | Registration form is scrollable with sticky submit area; crop dialog. Browser/device behavior **UNKNOWN** |
| Dashboard — student | Welcome, cards, applications, ATS/resume progress, jobs, available/pending/completed assessments, upcoming interviews, insights/recommendations | `/api/auth/me`, jobs, applications, `/assessments/mine`, `/interviews`, selected attempt/interview details. Some optional requests use `Promise.allSettled`; unavailable values can be omitted/fallback. | Charts are custom CSS/SVG; data based on returned APIs. No separate dashboard endpoint |
| Dashboard — admin | Recruiter/professor heading, stat cards, ATS analytics visuals, assessment/interview counts, candidate pipeline and quick actions | `/api/admin/analytics`, jobs/apps, assessment exams/attempts and interview analytics/list | Assessment/interview extras load independently, can be missing. Rendered chart legibility **UNKNOWN** |
| Students / candidate directory — admin | Filtered, paginated candidate table and candidate detail link; filters/search; application/ATS indicators | `/api/admin/candidates`, `/api/admin/candidates/{id}`. Loading/error handled through root notice and page loader; empty state exists | Table overflow/filters styled; source includes pagination. Actual scroll and filter usability **UNKNOWN** |
| Job roles — admin; available jobs — student | Job cards show description, skill tags and threshold; admin creates/manages/deactivates; student applies | `/api/jobs`, POST/PUT/DELETE jobs, POST applications. Errors shown by root notices; empty role state exists | Create/manage dialog forms; styling responsive rules exist; runtime not verified |
| Candidate applications — student/admin | Table/list of application status/stage and score; student can upload resume for pending application or open result | `/api/applications/my`, upload and ATS routes. Search is client-side and uses a `window._search` property. | Horizontal table overflow CSS; search implementation should be reviewed for maintainability; runtime behavior **UNKNOWN** |
| Resume screening — student | Upload resume to selected application, select role/application, open analysis; user-facing label is Resume Screening | Jobs/applications, resume upload, ATS analyze/read and reports. Error/retry notices present | PDF/DOCX only per API. Profile/ATS screen responsive behavior **UNKNOWN** |
| ATS analysis — student/admin owner | Four source-defined sections: Overview, Skills match, Experience & projects, Feedback & next steps; score ring, evidence, recommendations, PDF/DOCX buttons | Stored result and report API; ownership enforced by backend | UI pagination is local state; report export server side. Print/PDF layout is not same as on-screen UI and is four pages by source logic |
| Assessments — student/admin | Admin subtabs: subjects/topics, question bank/import/generator, exam management, results/analytics. Student: assigned tests, independent practice, taking test, completed tests, result review | `/api/assessments/*`; loading state in module; error/notice, empty states and auto-save message present | Exam player max width and responsive CSS exist. Browser interaction and timer under tab sleep are **UNKNOWN** |
| AI interviews — student/admin | Admin schedules and reviews interviews; student preflight/consent, live question, mic/camera, typed or speech answer, timer, completion. Review has turn analysis/recording | `/api/interviews/*`; provider status; browser media/speech APIs. Module has loading/error state | Camera/media permission, speech support and actual layout on devices are **UNKNOWN**; not a biometric assessment system |
| Final Analysis — admin/student | Admin module tabs ATS/Assessments/AI Interview with class visuals and candidate drill-down; student can review own result summaries | Admin ATS analytics/candidates, assessment attempts, interview stats/details; student applications, own attempts/interviews | SVG/custom charts; detailed report opens by candidate/module. Visual readability and large datasets **UNKNOWN** |
| Profile & Settings — student/admin | Edit identity/profile data, profile photo crop/remove, current password or OTP reset | `/api/profile`, photo routes, password routes | Image containers are explicitly circular in CSS/inline styling. Profile form layout source exists, runtime size/crop behavior **UNKNOWN** |

## Forms, loading, empty and error states

`ErrorPage.jsx` draws every problem that stops a whole page (400, 403, 404, 408, 429, 500, 502, 503, no connection, offline, maintenance and a rendering crash); the words are in `errors.js`. Inside the app the sidebar and header stay; without them it shows the HireX brand and footer. A button appears only when it does something: Try again only for problems that can pass. 401 has no page of its own: the session is cleared and sign-in explains why. A list uses `ListGate.jsx`, so "nothing here yet" appears only after its data has loaded, with Loading or a Try again message before that. `useRetryWhenBack.js` reloads failed sections when the server answers again, and `ErrorBoundary.jsx` keeps the sidebar usable when one page crashes. Technical details are shown in development builds only.

Visible forms generally have labels and validation attributes. Backend Pydantic validation is authoritative. Root API helper parses `detail`, removes invalid token on 401 and shows retry for ATS. Assessments and interviews have local error/notice states; assessment has empty catalog/results messages. A complete skeleton strategy is not present in all pages. No global toast service was found; success notice auto-dismiss is implemented at root (4.2 seconds) and error notice is manually dismissible. Failed page and list loads offer Try again; a failed action (saving, uploading) shows its message and leaves the form as it was.

## Charts and reports

Charts are custom SVG, conic-gradient, bar/progress CSS and data-derived. ATS charts use stored screening rows; final analysis uses returned module rows. Empty chart messages exist. No chart library is declared. ATS UI report has exactly four local sections. Server exports DOCX and PDF each built from four sections and deduplicates repeated report text. PDF generation has a page boundary guard; source intends four pages. Actual rendered pagination is **UNKNOWN** until export inspection.

## Accessibility and responsive implementation

Source includes labels, `aria-label` on key chart/control elements, focus-visible rules, reduced-motion handling, table headers and some `aria-live` status. Do not infer full WCAG conformance. Media-query breakpoints occur from 420px through 1050px across stylesheets; mobile sidebar and form/table adaptations exist in source. No automated or manual accessibility/responsive review was performed during this discovery.

## Known UI issues from source inspection

- CSS declarations are heavily duplicated, and the latest cascade is complex. Keep page-specific fixes scoped and verify final computed styles.
- Current working-tree stylesheet has user changes, including very large font scale values and recent assessment color/spacing overrides. Treat that as user work; do not normalize or revert it during unrelated tasks.
- Some controls intentionally show unavailable state (notifications); this is not a broken fake notification action.
- The top feature Back control uses React page history. It is disabled if no earlier feature exists.
- Presence of source-level UI does not prove runtime API connectivity or successful completion; only tested runtime evidence can establish that.
