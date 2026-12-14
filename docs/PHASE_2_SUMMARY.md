# HireX Phase 2 — Backend, Database and Authentication Audit Summary

**Scope:** read-only source audit of the FastAPI backend, SQLAlchemy models, auth/session logic, file handling, route handlers and existing test files. The new real-email-verification and Google OAuth items were assessed as requirements only; they were not implemented. No test or app import ran. No database, candidate upload, secret, provider, or external service was accessed.

## Executive summary

The code has a functional local FastAPI/SQLAlchemy application with separate student/admin checks, bcrypt password hashes, 12-hour signed JWTs, owner checks on core application/attempt/session reads, bounded resume/profile uploads and some reset-code controls. It is not ready to assert verified email identity: syntactically valid addresses activate immediately. Google OAuth/OIDC does not exist. The database is hard-coded to SQLite, startup mutates schema/catalog at module import, and test imports trigger that side effect. There is no formal migration, backup, rate-limit or token-revocation layer.

## Critical findings

**None classified Critical** from static evidence. A live deployment/exposure profile was not inspected.

## High-priority findings

1. **Email ownership is not verified (SECURITY RISK · HIGH).** `EmailStr` validates syntax only; public signup writes an immediately usable student. No verification field, route, token persistence or login gate exists. This fails the new mandatory real-identity requirement.
2. **Database initialization is write-capable at import (SECURITY RISK · HIGH).** Importing `app.main` runs `create_all`, SQLite migration and assessment seeding. The DB path is hard-coded. Tests import `app.main` directly/indirectly; no test was safely run.
3. **No login/global auth throttling (SECURITY RISK · HIGH).** Login and public registration/reset routes have no IP/global rate limiter or lockout. Password reset has per-email cooldown and max five OTP attempts but can still be abused and races.
4. **No formal migration or recovery system (SECURITY RISK · HIGH).** `create_all` plus one additive SQLite users-table migration is not versioned/reversible, and no backup/restore path was found.
5. **SQLite FK enforcement is not enabled explicitly (SECURITY RISK · HIGH).** Models declare cascades but engine setup lacks `PRAGMA foreign_keys=ON`; draft exam hard-delete relies on cascade. Runtime behavior was deliberately not probed.

## Medium-priority findings

- Admin can call interview candidate-turn question, answer, event and complete endpoints because shared session helper allows admin and these handlers do not reject admin; other candidate actions explicitly reject admin (`BUG · MEDIUM`).
- Application duplicate prevention is query-then-insert only; no DB unique `(student_id,job_id)` constraint (`BUG · MEDIUM`).
- Reset records lack unique email constraint; parallel requests can create multiple code rows. SMTP failure behavior can reveal whether address exists (`SECURITY RISK · MEDIUM`).
- Logout/password update do not revoke existing JWTs; bearer token remains valid up to 12 hours if account persists (`SECURITY RISK · MEDIUM`).
- Resume upload uses timestamp rounded to seconds for destination name; replacement/concurrent uploads can collide and delete/lose the new file (`BUG · MEDIUM`, statically inferred; runtime not reproduced).
- Interview recording accepts MP4 but response media type is hard-coded WebM (`BUG · MEDIUM`).
- Local candidate files have no retention/quota/backup policy; interview upload limit is 300 MB per file, with no global disk quota (`SECURITY RISK · MEDIUM`).
- Unbounded collections, Python-side analytics, and per-row relationship/count lookups create N+1 and scale risks (`PARTIALLY VERIFIED`).
- `main.py` mixes schemas/routes/business logic/uploads/SMTP/reports; response schemas are untyped; no central logging/error envelope (`MAINTAINABILITY`).
- Google OAuth/OIDC and safe identity linking are wholly absent (`NOT IMPLEMENTED`, required future capability).

## Low-priority findings

- `JobInput` POST and PUT validation differ; create can accept blank title/whitespace required skill under current direct checks, whereas update strips/requires values.
- Assessment practice route uses generic JSON dict and does not visibly reject admin; most other request schemas are typed.
- `scoring_backup.py` is unreferenced and has a different old weight map; intended status is unknown.
- No OpenAPI snapshot, generated client, auth integration test suite, frontend tests, CI workflow, structured logs or metrics found.

## Confirmed strengths

- `HIREX_SECRET` is required; there is no insecure application-code fallback.
- Passlib bcrypt is used for password hashes; access token lifetime is set to 12 hours; decode pins HS256.
- Admin role comes from DB account and public registration hardcodes student; profile cannot set role.
- Core application ownership checks are present; image path parent/suffix is checked before serving; reset codes are HMAC stored, expiry-bound and constant-time compared.
- Resume/profile/recording endpoints enforce size limits and store generated path names rather than raw uploaded names. OTP codes have max five attempts and 60-second resend cooldown.
- Candidate interview prompt explicitly disallows emotion, honesty, intent and tab-cheating conclusions; visibility events are contextual, not a classifier.

## Unknown / blocked checks

- Tests were not executed. Importing app would initialize and seed hard-coded workspace SQLite. A safe isolated DB/import method was not established; test execution remains **BLOCKED** for this phase.
- Current database contents/schema version, actual FK pragma, cascade outcome, migration behavior on existing records, backup state, file permissions and whether tracked uploads are fixtures are unknown. None were inspected.
- HTTP integration behavior, route import health, CORS headers, JWT expiry at runtime, timing side channel, concurrency races, media playback, SMTP delivery, provider output, query plans, and deployed TLS/proxy are unverified.
- No approved email provider, sender domain, OAuth callback domain, redirect allowlist, account-linking policy or email retention plan has been selected.

## Recommended remediation order (future work only)

1. Establish isolated DB configuration and remove import-time DDL/seed side effects with a versioned migration/startup strategy and tested backups.
2. Define verified-email product flow/provider and approval details; add pending/verified state, single-use expiring tokens, activation/login gate, generic responses, resend and abuse protections.
3. Add API-level auth throttling/monitoring; address account enumeration and token revocation/session lifecycle.
4. Fix/define route-role boundary for interview candidate actions; establish concurrency-safe uniqueness for applications/reset challenges and upload file replacement.
5. Explicitly enable/test FK behavior and cascade paths; add endpoint schema models and central error/transaction policy.
6. Define local/private storage, quota, retention and recovery; test media MIME consistency and document parser boundaries.
7. Build isolated synthetic tests for all auth/API flows and add interview tests before any real provider/data use.
8. Evaluate Google OAuth only after provider, callback, account-link and secret-storage policies are approved; implement server-side issuer/audience/signature/expiry/state validation and student-only registration rules.

These are recommendations, not changes made in Phase 2.

## Changes deferred

No production backend/frontend code, API behavior, DB schema/data, config, tests or dependencies were modified. No Phase 3 implementation started. Source references and endpoint details are in [BACKEND_AUDIT.md](BACKEND_AUDIT.md), [DATABASE_AUDIT.md](DATABASE_AUDIT.md), [API_AUDIT.md](API_AUDIT.md), [AUTHENTICATION_AUDIT.md](AUTHENTICATION_AUDIT.md), and [BACKEND_TEST_GAPS.md](BACKEND_TEST_GAPS.md).
