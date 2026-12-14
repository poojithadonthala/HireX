# Phase 7 summary — performance, reliability and scalability

## Executive result

Phase 7 was completed as an audit-only review. The current architecture is a synchronous FastAPI application with SQLite and local file storage. Source contains unbounded list reads, Python-side analytics, query-per-row paths, synchronous document/scoring/report work and provider waits. These are risk indicators, not measured bottlenecks. No app benchmark or runtime test was performed.

## Critical findings

No critical production impact was established. Deployment context and runtime were not tested.

## High-priority source risks

1. Hard-coded SQLite and local storage, single-writer concurrency, no configured busy/retry policy, and no demonstrated database/file backup-restore process.
2. Startup performs schema creation, migration and catalog writes at import time; multi-process startup/migration race and deployment availability risks.
3. Candidate directory has per-row query loops; analytics materializes matching applications; assessment analytics queries responses per question; interview list/options/detail have nested reads.
4. Several collection and report routes are unbounded; response sizes, serialization work and browser rendering grow with retained data.
5. Synchronous LLM calls wait up to 35/60 seconds in API worker threads; no queue, provider concurrency budget, retry/backoff, or explicit quota handling.

## Medium-priority findings

- Resume parsing/ATS and report generation are synchronous and use in-memory buffers; report concurrency may increase worker and memory pressure.
- Local recording upload allows 300 MiB each; no quota/retention cleanup or disk-space monitoring found.
- Frontend statically imports all large feature modules, has staged dashboard fan-out and duplicate module data fetches; root `App.jsx` is large and request cancellation is not used broadly.
- Interview video preview creates object URLs without a matching revoke in that component.
- Health endpoint is static and does not test DB/storage/provider readiness; centralized logs, metrics, tracing, alerting and runbooks not found.
- Migration, restore, environment-specific deployment and dependency update/release processes are not demonstrated.

## Low-priority findings

- Existing frontend dist asset total is 552,853 raw bytes (JS 454,145; CSS 98,708), measured by file stat only. Compression and browser cost unknown.
- Some per-user list endpoints are bounded, but fixed caps may omit historical records rather than support cursor/pagination.
- No response compression/cache strategy was found.

## Scalability assessment

Qualitative user scenarios (10, 100, 500, 1,000, 5,000) are in [SCALABILITY_ASSESSMENT.md](SCALABILITY_ASSESSMENT.md). No capacity number is claimed. Likely constraints are SQLite write serialization, query volume, unbounded collections, Python aggregation, local disk, synchronous worker occupancy and external provider latency.

## Reliability and operations

Positive patterns include request-scoped session close in `finally`, bounded upload sizes, saved interview answers before evaluation, and incremental assessment answer persistence. Risks include startup DB writes, split filesystem/DB transactions, generic uncaught failures, no structured observability, no health dependency checks, and no documented backup/restore/retention procedures. Production readiness is not demonstrated by repository evidence.

## Measurements and blocked tests

Only existing dist asset byte lengths were measured. No build, browser profile, database query, API test/load test, ATS benchmark, report benchmark, provider call, or CPU/memory profile ran. DB/runtime tests are blocked because the app hard-codes and initializes workspace SQLite at import and no disposable DB path is provided. Details: [PERFORMANCE_TEST_RESULTS.md](PERFORMANCE_TEST_RESULTS.md).

## Recommended remediation order (proposal only)

1. Establish isolated test configuration and migration-safe startup before running runtime benchmarks.
2. Define production targets, backups/restore tests, monitoring, and file-retention/space policy.
3. Profile query counts; address N+1 and unbounded list/analytics/export reads with supported pagination/aggregation.
4. Measure and reduce synchronous worker occupancy for parsing, reports and provider calls; set bounded concurrency/cost controls.
5. Add repeatable synthetic load profiles at explicitly selected user/file/attempt sizes; report percentiles and resource use.
6. Profile frontend bundle and dashboard requests in a safe browser environment; then consider lazy loading, request reuse/cancellation and object URL cleanup.

## Scope and safety

Only documentation was added and the readiness log appended. No source, configuration, schema, DB contents, candidate files, dependencies, build output, external service, or pre-existing uncommitted work was intentionally modified. Phase 8 and remediation have not started.
