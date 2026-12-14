# Scalability assessment — Phase 7

These are qualitative scenarios requested by the Phase 7 brief, not tested capacities. No load test, database access, or benchmark was performed. Application size alone is not enough to infer supported concurrent users; concurrency, resume sizes, question counts, hardware, and deployment topology matter.

| Illustrative users | Likely behavior from current architecture | Main risks to watch |
|---:|---|---|
| 10 students | Likely fits a local single-process/single SQLite development workflow under ordinary activity; this is not a guarantee or measurement. | Startup-time DB side effects, synchronous document/LLM calls, unbounded collections. |
| 100 students | More simultaneous uploads, autosaves and interviews expose SQLite write serialization and worker occupancy. Admin tables/analytics query volume becomes visible. | Candidate list N+1, admin analytics materialization, local disk and video size. |
| 500 students | Application/history/result datasets make unbounded list APIs and Python aggregates materially heavier. Concurrent assessment autosaves or scheduled interviews can queue behind SQLite writes and provider waits. | DB lock contention; report/parse CPU; LLM latency consumes threadpool; full in-memory report/export data. |
| 1,000 students | Admin analytics, interview/assessment result serialization, question/attempt exports and initial dashboard fan-out can involve large datasets. Limits on some endpoints (1000 rows) truncate views rather than provide full pagination. | Response payload size, per-row query loops, frontend duplicate detail fetches, worker saturation. |
| 5,000 students | Current local SQLite + local disk + synchronous monolith should be treated as a scaling risk; code contains no demonstrated capacity evidence or horizontal storage/queue architecture. | Single-writer DB; data growth and backups; unbounded history/export; concurrent file/provider load; multi-worker startup/seed races. |

## Workload-specific observations

- **Concurrent login:** bcrypt verification is CPU work; no rate limiter or measured capacity. Every request also loads account from SQLite.
- **Resume upload and ATS:** bounded to 8 MiB per upload, but parser/scorer work is synchronous and each operation includes file I/O and DB writes. Many simultaneous analyses can occupy worker threads and SQLite writes.
- **Admin dashboard:** analytics reads all matching applications and Python-aggregates; candidate list pages but issues per-candidate queries. Root frontend additionally fetches cross-module datasets and some result details.
- **Assessment:** objective grading is local; autosave cadence and database write lock could dominate at concurrency. Analytics reads all attempts for selected exam and queries response rows per question.
- **Interview:** LLM latency is provider-bound; server has no job queue or provider concurrency limit. Recording size limit is 300 MiB each; local capacity/retention is unmanaged.
- **Report generation:** synchronous, assembled in memory per request. Concurrent exports can raise memory and worker pressure.

## Capacity conclusion

No numeric capacity or service-level objective is supported. Before selecting a target scale, define expected peak concurrency, per-user file sizes, assessment question/attempt volume, provider latency/limits and retention. Then benchmark in an isolated copy with synthetic data and representative deployment settings.
