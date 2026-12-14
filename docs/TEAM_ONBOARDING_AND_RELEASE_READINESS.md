# Team onboarding and release readiness

## What was completed
- Inspected interrupted worktree state (no reset/restore/clean). Preserved existing Stage 1-8 changes and did not modify backend/hirex.db or backend/uploads/.
- Validated interrupted auth hardening already present: persistent SQLite auth throttling (backend/app/auth_protection.py + auth_rate_limits + migration v6), JWT revocation via users.token_version checked in current_user (logout/password change/reset increment), neutral signup/password-reset responses for enumeration resistance, additive migration v6 in runner, runtime config validation (backend/app/config.py).
- Test hygiene fixes during verification only: updated backend/tests/test_stage4_email_oauth.py legacy migration expectation 5->6 for additive v6; adjusted backend/tests/test_team_security_hardening.py to use RFC-valid example.com addresses and compare stable public-response fields (reserved .test was rejected by EmailStr before route logic).

## Files changed (current worktree)
- Interrupted/final-phase relevant: backend/app/main.py, backend/app/auth.py, backend/app/database.py, backend/app/migrate.py, backend/app/migrations/runner.py, backend/app/auth_protection.py (new), backend/app/config.py (new), backend/tests/test_team_security_hardening.py (new), backend/tests/test_stage4_email_oauth.py, backend/tests/test_account_admin_api.py, .gitignore, README.md, backend/.env.example, frontend/.env.example, docs/*.
- Also present from prior stages (preserved): assessment/interview modules, many docs/tests, frontend source/build outputs, deleted backend/uploads/2_2_1791335537.pdf and replaced dist assets. See git status/git diff for full list.

## Test / verification results (actually run)
Isolated contexts only; no workspace DB/uploads modified; backend tests used HIREX_SECRET=test-secret-for-local-validation-only-123456.
- backend: .venv\\Scripts\\python.exe -m pip install -r requirements-dev.txt --disable-pip-version-check - PASS (installed missing httpx).
- backend: .venv\\Scripts\\python.exe -m unittest tests.test_team_security_hardening -v - PASS (7 tests).
- backend: .venv\\Scripts\\python.exe -m unittest tests.test_stage4_email_oauth tests.test_account_admin_api -v - PASS (18 tests).
- backend: .venv\\Scripts\\python.exe -m unittest discover -s tests - PASS (Ran 86 tests, OK). DeprecationWarnings for datetime.utcnow() emitted; no failures.
- frontend: npm test - PASS (5 tests).
- frontend: npm run build - PASS.
- git diff --check - LF/CRLF warnings only; no whitespace/error markers.
- Not run/claimed: real SMTP, real Google OAuth, real AI provider calls, browser E2E/manual UI, production deploy, load/security scans, migrations against real backend/hirex.db.

## Local startup (development)
Backend:
1. cd backend
2. .\\.venv\\Scripts\\Activate.ps1
3. $env:HIREX_SECRET='replace-with-a-random-secret-of-at-least-32-characters'
4. python -m app.migrate upgrade
5. python -m uvicorn app.main:app --reload

Frontend (new terminal):
1. cd frontend
2. npm ci
3. npm run dev

URLs: API http://127.0.0.1:8000 (docs /docs in non-production), Frontend http://localhost:5173.

## Configuration teammates must provide
- Required: HIREX_SECRET (strong random; >=32 chars for production).
- Required for email verification/password reset: HIREX_SMTP_HOST/PORT/USER/PASSWORD/FROM (+ TLS options).
- Optional Google OAuth (all together): HIREX_GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI, HIREX_FRONTEND_URL.
- Optional AI: OPENAI_API_KEY/HIREX_OPENAI_MODEL; HIREX_LLM_API_KEY/HIREX_LLM_MODEL/HIREX_LLM_BASE_URL.
- Optional: HIREX_DATABASE_URL (SQLite only), HIREX_CORS_ORIGINS, VITE_API_URL.
- Use backend/.env.example and frontend/.env.example as templates; never commit real secrets.

## Backup / restore / data handling
- Stop API before restore (prefer before backup). Keep backups outside repo in encrypted/access-controlled storage.
- Backup: python -m app.recovery backup <dest>
- Restore: python -m app.recovery restore <backup> --confirm then python -m app.migrate upgrade
- backend/uploads/ and *.db are sensitive/local-only and gitignored; do not commit candidate data.

## Remaining issues / release blockers
- Production readiness: NOT READY. No production deployment topology, no verified real SMTP/Google/AI, no browser E2E/accessibility/load/security scan, no production restore drill, no monitoring/proxy trust validation.
- Auth hardening has synthetic tests but real reverse-proxy/IP trust, distributed rate-limit storage, and operational alerting are not production-validated.
- datetime.utcnow() deprecation warnings remain.
- Worktree contains many uncommitted Stage 1-8 changes and generated frontend dist artifacts; review before commit.

## Readiness statement
- Teammates can clone and run the development app locally: YES (with HIREX_SECRET, migrations, and SMTP for verification/reset flows; Google/AI optional).
- Production deployment ready: NO.

