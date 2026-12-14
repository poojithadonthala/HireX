# HireX Phase 4 — Frontend Test Gaps and Safe Browser Plan

## Existing test/tool inventory

- No frontend test files or scripts were found in `frontend/package.json` (only `dev` and `build`).
- No Playwright, Cypress, Vitest, or Axe test files/configuration were found by repository inventory.
- `frontend/node_modules` exists, but `@playwright`, `playwright`, and `axe-core` directories were absent. No tool was installed.
- Backend unit tests exist, but Phase 2 records that importing `app` may create/migrate/seed the hard-coded workspace SQLite database. Those tests were not run in Phase 4.
- No frontend build, test, browser, API, device, or accessibility scan was executed. No package was installed.

## Runtime status

Browser workflow testing is **BLOCKED**. A frontend-only server would not safely verify authenticated pages; a backend server/import can touch the valuable workspace SQLite DB and upload paths, and no disposable isolation was proven. The Phase 4 brief forbids real candidate accounts/data, email sends and external AI calls. No real account or database was opened.

## Coverage gaps and priorities

| Priority | Missing scenario | Why it matters |
|---|---|---|
| P0 | React build/route smoke in isolated environment; error boundary recovery on root/assessment/interview | Catch syntax/runtime/render failures without touching valuable DB. |
| P0 | Applications search updates on each keystroke and filters correct student/admin rows | Source currently uses a mutable global, likely ineffective until another render. |
| P1 | Login/register/OTP flows with mocked API; duplicate submit; 401 handling in each module | Confirm loading, validation, auth transitions and parity of feature API clients. |
| P1 | Admin and student route navigation; role-specific pages; API 403/404 behavior | Verify client visibility and backend enforcement separately. |
| P1 | Candidate directory filters/pagination and Final Analysis candidate drilldown | Verify that large datasets, page offsets and source caps are disclosed and consistent. |
| P1 | Resume/profile image upload/crop, ATS screen, PDF/DOCX downloads | Validate browser file handling, object URL cleanup, error states and rendered exports. |
| P1 | Assessment question persistence/navigation/timer/auto-submit/offline errors/import/admin CRUD | Validate answer-loss prevention, deadline behavior, retry and keyboard usability. |
| P1 | Interview consent/device permission/speech fallback/recording upload/provider unavailable/finish-at-time | Browser-specific media and speech behavior; no emotional/cheating inference. Use mocked provider. |
| P2 | Responsive at 320/375/768/1024/1440 CSS px; zoom 200%; horizontal overflow | CSS contains extreme font/control sizes and many breakpoints; source cannot establish layout. |
| P2 | Keyboard-only and screen-reader checks for modals, notices, tables, chart labels and focus restoration | Clickable table rows and announcements/dialog focus are incomplete in source. |
| P2 | Visual regression against UI_SPEC and computed contrast | Blue/red live tokens disagree with green/blue documentation; legacy teal remains. |

## Safe future browser plan (requires approved isolation, no feature code changes assumed)

1. Create a disposable source copy without `backend/hirex.db`, uploads, environment files or credentials; do not use workspace data.
2. Establish database and upload path redirection before importing `app`; current hard-coded DB path and import-time table/migration/seed behavior must be safely isolated first.
3. Use synthetic student/admin fixtures, a mocked SMTP/provider, and isolated browser profile. Disable all outbound network except local test services.
4. Run frontend build and available unit tests only against the disposable copy; add Playwright only after explicit approval to add/install tooling.
5. Exercise auth, dashboard, profile, roles, applications, ATS/export, assessment, interview and final-analysis workflows; test failures, loading, empty states, auth expiry and responsive viewports.
6. Use automated accessibility checks if installed/approved, then perform keyboard and screen-reader-oriented checks.
7. Confirm artifacts/logs contain no tokens, candidate material, provider secrets or uploads; remove only temporary disposable data.

This is a proposal only; no browser session or test fixture was created in Phase 4.
