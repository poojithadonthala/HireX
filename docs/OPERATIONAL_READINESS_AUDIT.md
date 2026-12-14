# Operational readiness audit — Phase 7

## Configuration and deployment

- Database path is hard-coded SQLite under backend; `DB_URL` override is not implemented. No container, orchestration, production server, deployment manifest, TLS/reverse-proxy setup, or multi-environment configuration was found.
- Startup creates tables, runs ad hoc SQLite migration, seeds assessment data at import time. No formal migration/versioning system or rollout/rollback procedure exists.
- Core frontend package uses floating `latest` for React, React DOM and Vite while lockfile resolves concrete versions. `npm ci` is reproducible when lockfile and package manifest remain aligned; dependency audit was not run.
- Backend requirements are pinned, but no CI pipeline, release workflow, or automatic deployment evidence was found.
- CORS defaults are localhost development origins; production origin configuration and deployment headers are not established by repository evidence.

## Storage and recovery

SQLite DB, resumes/profile images/interview videos are local filesystem assets. No object storage, retention policy, quota, cleanup, backup, restore test, disaster-recovery objective, or data reconciliation tool was found. A database backup alone would not guarantee corresponding file recovery. Existing DB and files were not inspected.

## Monitoring and health

`GET /api/health` returns static status and does not verify DB connectivity, writeability, disk capacity, or provider configuration. No metrics, tracing, structured request logging, error monitoring, alert rules, SLOs, or performance dashboards were found in source. Sensitive payload logging should be avoided if operational logging is later introduced.

## Process and capacity management

No worker/queue service, background processing, connection pool configuration, provider concurrency control, rate limiting, or horizontal scaling architecture is present. Synchronous PDF/DOCX parsing, ATS scoring, reports and LLM HTTP calls consume API worker capacity. SQLite single-writer behavior and local storage constrain concurrent workloads.

## Production readiness classification

**Not demonstrated / insufficient evidence for production readiness.** This is not a claim that a deployment is insecure or unavailable; repository evidence lacks production deployment settings, operational recovery, observability, tested capacity, and migration controls. A controlled deployment review would need to supply environment-specific evidence.

No secrets/config values, DB contents, candidate data, provider endpoints or external services were accessed.
