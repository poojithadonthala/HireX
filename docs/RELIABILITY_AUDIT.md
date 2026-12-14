# Reliability audit — Phase 7

## Startup and process lifecycle

`backend/app/main.py` creates tables, runs compatibility migration and seeds assessment catalog at module import. There is no explicit FastAPI lifespan startup/shutdown hook or migration gate. A failed migration/seed can prevent application import; multiple workers/processes may race startup writes. `/api/health` returns a fixed `{"status":"ok"}` and does not check database, filesystem, provider or mail readiness.

## Database failure and transaction behavior

Sessions close in dependency `finally`; commits are inline. There is no shared transaction abstraction/error handler, readiness check, connection retry, or documented recovery process. Uncaught commit errors can surface as generic 500 responses. SQLite concurrent writes can produce lock errors; no busy timeout/retry/WAL policy was found.

## File and database consistency

Resume, profile image and interview recording writes/deletes happen separately from DB commit. Disk failure or DB commit failure can leave orphan files or stale DB paths. Interview recording upload removes the previous recording only after writing new file, but old-file deletion and DB commit are still separate. Resume replacement writes before parsing, then replaces DB row and removes old file around commit; rollback cannot atomically restore filesystem state. No cleanup/reconciliation job was found.

## Provider and long-request failure

LLM calls have fixed urllib timeouts (35s interview; 60s assessment), no retry/backoff/circuit breaker. Interview saves candidate answer before evaluation, which preserves response on provider failure; retry may call provider again. Assessment generation is preview-only and says draft is preserved on provider errors. Provider-dependent latency and availability are unknown. Synchronous route handlers wait on provider requests in worker threads.

## Partial workflows and idempotency

- Assessment attempts/answers persist incrementally; duplicate start behavior reuses an existing eligible attempt. Autosave supports recovery from navigation but client requests/network races and timer behavior were not runtime-tested.
- Interview turn sequence has a unique session/sequence constraint and a generation claim timestamp; answer has response ID and is immutable once saved. Evaluation retry can repeat provider call if result did not persist.
- Some mutations are not protected by idempotency keys. Repeated external calls or double submissions may produce conflicts or extra provider cost.
- Report generation builds response in memory; interrupted client download does not mutate stored ATS data, but no runtime behavior tested.

## Observability and recovery

No centralized structured logs, request IDs, metrics, tracing, error aggregation, backup/restore routine, DB integrity check, file reconciliation, retention cleanup or operational runbook was found in the reviewed source/docs. No production monitoring or alerting setup is represented. Existing local uploads and DB should not be treated as recoverable without separate backup evidence.

No failures were injected and no existing DB/files were examined. Findings are source-level only.
