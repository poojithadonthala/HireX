# Performance audit — Phase 7

## Method and measurements

Source inspection plus file-size measurement of the already-existing `frontend/dist/assets` files. No build, test, browser run, API request, database query, candidate-file processing, or benchmark was performed. Asset sizes are raw on-disk sizes, not gzip transfer size or browser performance.

| Existing asset | Bytes |
|---|---:|
| `index-T--sVV_R.js` | 454,145 |
| `index-COIztmUF.css` | 98,708 |
| Total | 552,853 |

The current `frontend/dist` timestamps are 2026-11-17; this is a snapshot, not a claim about current source build output.

## Frontend

- `App.jsx` statically imports `AssessmentModule`, `InterviewModule`, and `FinalAnalysisModule`; no route/module lazy loading was found. Users may download module code before entering those areas.
- The root `App.jsx` is a very large component holding auth, routing-by-state, dashboard data, forms, modals and admin/student views. Many state updates can rerender a large tree; no React profiler measurement was taken.
- Startup load is sequential in stages: `/auth/me`, then jobs+applications, then admin analytics and four module datasets or student assessment/interview lists followed by up to five attempt details and three interview details. Module components fetch their own datasets again when mounted. This is a source-level duplicate-request opportunity, not measured network latency.
- Admin dashboard calls analytics and candidate listing together; candidate filters trigger requests on state changes. Root API calls do not use cancellation/abort controllers, so obsolete requests can finish after a filter/page transition.
- Tables and question selection have limits in some areas (candidate page 25, question picker visible slice 80; question endpoint 500); other lists remain unbounded from API. Long tables/lists can increase rendering and transfer cost.
- Avatar images are fetched as authenticated blobs per component instance; repeated avatars may cause duplicate requests. There is no shared image cache.
- Timers/event listeners in assessment/interview modules are generally cleaned up in effects. Interview recording preview creates object URLs; its `showVideo` path has no corresponding revoke in that component, so repeated preview replacement/unmount can retain blobs. Final analysis has cleanup.
- No lazy loading, frontend test/performance harness, virtualization, or measured browser metrics were found.

## Backend

- Core API handlers are synchronous `def`; FastAPI dispatches them in its worker pool, but Python scoring, PDF/DOCX parsing and report generation are synchronous CPU/memory work per request. They compete for finite worker capacity during bursts.
- Resume upload reads up to 8 MiB+1 in memory and parses PDF/DOCX synchronously; ATS scoring performs lexical/heuristic passes over extracted content. No throughput benchmark or large-document stress test was run.
- Report builders assemble full document streams in memory. Interview recording upload streams chunks to disk, but allows up to 300 MiB per recording; playback is file streaming.
- LLM calls are synchronous urllib calls (35s interview; 60s assessment), so those requests occupy worker capacity while awaiting provider. No streaming, retry queue, circuit breaker, or per-provider concurrency pool was found.
- No request-size middleware/global timeout, response compression, cache layer, background queue or distributed job runner was found in source reviewed.

## Reliability/performance evidence

Potential N+1 queries, unbounded result collections, Python-side aggregation and SQLite writer contention are documented in [DATABASE_PERFORMANCE_AUDIT.md](DATABASE_PERFORMANCE_AUDIT.md). No latency, throughput, CPU, memory or concurrency claims are made from source inspection.
