# Stage 6 — Frontend fixes and accessibility

Date: 2026-12-13

## Scope and preservation

Focused changes address the verified frontend search, auth-session, ATS freshness, keyboard/accessibility, color-token, avatar-shape and narrow-screen issues. Existing workflows and actions were kept. No backend source, database, candidate upload, or generated `frontend/dist` output was modified. Existing uncommitted work was preserved; no dependencies were installed.

## Changes

- Added [shared API client](../frontend/src/apiClient.js) for normalized API URLs, bearer headers, JSON/FormData content handling, network errors, and a shared unauthorized callback. Root API calls and authenticated photo, report, recording, assessment, interview, and final-analysis requests use it. A 401 now clears the token/user and returns the app to sign-in consistently.
- Replaced the applications table's `window._search` global with controlled React state and a case-insensitive filter. It has an accessible search label and a useful empty result state.
- Stale ATS summaries and detail payloads are marked as requiring reanalysis. Reports describe the saved score as historical, provide a reanalysis action, and avoid presenting stale qualification/score as current. Resume replacement and job criteria updates refresh application summaries.
- Candidate directory table rows support Enter/Space activation and visible keyboard focus. Root/module errors use alert semantics. Shared focus visibility is retained.
- Restored active design tokens to the green-blue HireX palette, with red retained for destructive and warning states. Avatar frames and their image clipping stay circular. Added narrow-screen constraints for tables, dialogs and stale notices.
- Added focused dependency-free Node tests under `frontend/tests` and a `npm test` script.

## Verification

- `npm test`: **5 passed, 0 failed** (API URL normalization, application filtering, stale-status recognition, 401 invalidation callback, FormData headers).
- `node --check src/apiClient.js`: passed.
- `npm run build -- --outDir <temporary-directory>`: Vite production build passed (1,571 modules transformed). The temporary output was removed; existing `frontend/dist` stayed untouched.
- `npm run typecheck`: unavailable. This JavaScript/JSX project has no `typecheck` script and no installed TypeScript package. Vite build verifies JSX/module syntax but is not a static typecheck.
- `git diff --check`: recorded after final verification.
- No browser, API server, backend DB, upload directory, external service, or candidate data was accessed.

## Remaining issues and limits

- No browser automation, manual keyboard/screen-reader session, responsive viewport matrix, or contrast measurement was available; CSS behavior remains unverified at runtime.
- General modal focus trapping/restoration and Escape handling remain incomplete. This stage adds keyboard access to candidate rows but is not a full WCAG audit.
- Legacy CSS still contains repeated selectors and hard-coded component colors; the active shared palette is green-blue, but complete rendered color consistency requires browser review.
- The helper tests verify request normalization and the unauthorized callback contract, not mounted React workflows or a live API's 401 behavior.
- ATS freshness is read from backend-provided stale markers; frontend does not independently calculate scoring or freshness.
