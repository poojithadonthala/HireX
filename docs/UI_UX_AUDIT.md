# HireX Phase 4 — UI/UX, Accessibility and Responsive Audit

**Method:** source inspection of `UI_SPEC.md`, `style.css`, `design-system.css`, React markup and event/state use. No browser screenshots, computed-style inspection, zoom/device simulation or assistive-technology run was performed. Therefore all visual outcomes are source-indicated, not browser-verified.

## Design system consistency

| Area | Source evidence | Finding |
|---|---|---|
| Brand baseline | `UI_SPEC.md` and `AGENTS.md` call for green/blue identity; active tokens at top of `design-system.css` define blue/red, with legacy teal in `style.css`. | Product history requested red/blue, but current documented baseline and active source disagree. Older assessment/interview rules still use teal/green; chart components introduce purple, amber and green. Visually coherent final output cannot be confirmed without browser QA. |
| Tokens | Shared blue/navy/red/neutral tokens exist; root CSS still uses many literal hex/RGB values. | Tokens are not consistently applied across legacy pages, charts, badges and module-specific rules. |
| Typography/sizing | Inter/system family is declared. Source CSS scan found 387 `font-size: …px` declarations; repeated selectors and later overrides. Declared values range 18px–94.05px; body/heading/button/module overrides include 39.6px, 79.2px, 82.5px control height and 94.05px metric values. | Intentional enlargement is evident, but the wide scale and repeated `!important` rules risk hierarchy, wrapping and viewport overflow. These numbers do not establish computed size or actual usability. |
| Buttons/inputs | Shared selectors style primary, secondary, danger, focus and module controls. | Some controls inherit global `button` sizing; page-specific rules can compete. Color and height are not uniform in source. Runtime state, contrast and touch-target sizing are unknown. |
| Surfaces/cards | White panels, borders, shadows and radius tokens exist. | Repeated and module-local rules create variation; no browser check for spacing or contrast. |
| Icons/charts | Lucide icons and custom CSS/SVG charts. | Icon set is consistent. Charts mix blue/red/green/purple. Some visual charts expose text/aria, but many CSS bars rely on visible labels and numeric text. |
| Motion | Reduced-motion media query exists in shared CSS. | Positive source support; actual animation behavior was not tested. |

## Role experiences and usability

- Admin navigation groups Overview, Recruitment, Evaluation and Account. Student groups Overview, Prepare, Progress and Account. This keeps recruiter/student links distinct.
- The application uses conditional page state, not URL routes. In-app Back uses `pageHistory`; it is not browser history. Opening an inner module or refreshing cannot be linked/bookmarked reliably.
- Notifications are deliberately disabled with an “unavailable” label, not a fake active control.
- Admin lists have explicit pagination; candidate directory page is 25, final-analysis directory loads 100 per page. Candidate applications table is not paginated in its UI and depends on the unbounded `/api/applications/my` response.
- Student dashboard aggregates applications, assessments and interviews into summary, chart, upcoming activity and recommendations. Admin dashboard mixes ATS analytics with optional assessment/interview data; failures may leave some cards unavailable while page remains usable.
- Resume screening and ATS analysis are separate views. ATS report has four client-side sections and report actions; download/export rendering and page counts were not tested.
- Assessment UI is extensive and includes distinct admin subtabs and student practice/assigned/player/results flows. Interview UI has explicit consent, timer, camera/mic state, typed fallback, save/evaluation state and recruiter review. Browser support and visual clarity are unknown.

## Profile photo presentation

Source applies `aspect-ratio: 1/1`, `border-radius: 50%`, clipping and `object-fit: cover` in `PrivateAvatar`, with a CSS circle for final-analysis avatars. Initials/icon fallback appears when no photo or image fetch failure occurs. Crop dialog displays a circular guide and crop/zoom controls. This is good source-level coverage; actual fit/circle on every breakpoint and stale image transitions are **not browser verified**.

## Accessibility findings

### Positive source evidence

- Many fields are nested in labels; registration fields use `required`, type, length, `pattern`, and autocomplete attributes.
- Buttons are native buttons; some icon-only actions have `aria-label`/title. Navigation uses `aria-current`; account dropdown has `aria-haspopup`/`aria-expanded`.
- Crop modal has `role="dialog"`, `aria-modal="true"` and an accessible title.
- Charts include some SVG `role="img"` plus labels, and processing state is marked `role="status"` in the interview module.
- Focus-visible styles and reduced-motion overrides exist.
- Image elements generally have alt text; initials are used as fallback.

### Gaps and risks

- Candidate table rows use `onClick` on `<tr>` without a keyboard role/tab stop. The nested register-number button is keyboard reachable, but the full row affordance is mouse-only.
- Root/app-level notices and Assessment errors are not consistently `role="alert"` or `aria-live`; screen-reader announcement of validation/API failures is uncertain. Final Analysis boundary uses `role="alert"`.
- Modal markup exists, but source does not show a general focus trap, focus restoration or consistent Escape handling. Dialog keyboard behavior is unknown.
- Several search controls rely on placeholder text rather than a persistent programmatic label. The applications search also has the broken-state issue INT-01.
- Some chart values may have limited text alternatives; no axe/ARIA audit was run.
- Color-coded statuses generally include text labels, but contrast ratios were not measured.
- `small` and dense table content are extensively overridden by large CSS values; zoom/reflow and text clipping need direct visual review.

## Responsive behavior

Styles include breakpoints between roughly 420px and 1050px, sidebar mobile state, dashboard grid collapse, assessment tab scrolling, interview video-column collapse, form stacking and table overflow containers. These are source mechanisms only. No browser/device test was run, so horizontal overflow, clipped buttons/labels, focus order, touch targets, narrow-screen modal sizing, and video aspect ratio remain **UNKNOWN**.

## Findings

- **UI-01 (Medium): Design baseline mismatch.** UI spec says green/blue, active system uses blue/red, and old teal remains; resolve the source-of-truth before future redesign work.
- **UI-02 (Medium): Cascade and size instability.** Hundreds of fixed declarations and repeated selectors with `!important`; 18–94.05px declared range and 82.5px buttons can make layouts inconsistent. No visual defect is claimed without a rendered check.
- **UI-03 (Medium): Accessibility gaps.** Clickable table row keyboard semantics, live error announcements and dialog focus handling require verification/follow-up.
- **UI-04 (Low): CSS color token drift.** Hard-coded component/chart colors and legacy module colors reduce maintainability and consistency.
- **UI-05 (Unknown): Responsive/contrast quality.** CSS adaptations exist, but no viewport or contrast testing ran.

No redesign or style changes were made.
