# HireX

HireX is a local recruitment and assessment application with a FastAPI service and React/Vite client. The repository contains student and recruiter/professor workflows for job applications, resume screening, assessments, AI assisted interviews, and recruiter review. This README describes the code currently present; it does not imply production deployment or production readiness.

## Problem and current objectives

The application is intended to organize applicant-to-role workflows and present resume evidence and assessment/interview results for human review. The source currently implements role-based account access, role applications, evidence-based resume screening, practice/assigned tests, scheduled AI-assisted interviews and recruiter analysis views. These are observed code capabilities; no external product brief was provided to validate the broader business problem or intended Review 1 acceptance criteria.

## Project purpose and scope

The application connects resume evidence to job criteria, lets students apply and complete assessments or scheduled interviews, and gives administrators review screens. The repository does not contain a Review 1 brief or an authoritative acceptance-criteria document, so the exact Review 1 scope is **unknown**. See [SPEC.md](SPEC.md) for current behavior and planned/not-implemented distinctions.

## Current implementation at a glance

| Area | Verified status |
|---|---|
| Student registration, email verification, login, profile and password reset | Implemented; registration verification and password reset require configured SMTP |
| Recruiter/professor accounts | Provisioned through a local shell command; public signup creates students only; Google can link only an existing verified account |
| Job roles, applications, resume upload and ATS analysis | Implemented; local PDF/DOCX text extraction and heuristic evidence scoring |
| Admin candidate directory and ATS analytics | Implemented; analytics are based on stored ATS application results |
| Assessment question bank, exams, attempts, grading and reports | Implemented; AI question generation is optional and provider dependent |
| AI interviews | Implemented with provider-dependent generation/evaluation; camera recording requires browser support and candidate consent |
| Emotion, honesty, gaze, posture or tab-switch misconduct inference | Explicitly excluded by current interview prompts; visibility events are context events only |
| Production deployment and private object storage | Not implemented in this repository |

The detailed inventory is in [docs/MODULE_INVENTORY.md](docs/MODULE_INVENTORY.md); limitations and source-to-documentation discrepancies are in [docs/AUDIT_READINESS.md](docs/AUDIT_READINESS.md).

## Technology and architecture

- Backend: Python, FastAPI, Pydantic 2, SQLAlchemy 2, SQLite, JWT (`python-jose`), bcrypt via Passlib.
- Resume/document handling and reports: `pypdf`, `python-docx`, `reportlab`.
- Frontend: React 19, Vite 8, Lucide React. The package manifest uses `latest` for React, React DOM and Vite; the lockfile currently resolves React 19.3.0 and Vite 8.3.1. Keep the lockfile committed and review upgrades deliberately.
- External AI: optional HTTP chat-completions calls for assessment question generation and interview question/evaluation; provider configuration and data flow are described in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

The backend owns authentication, authorization, persistence, resume extraction, scoring, assessment state and provider calls. The browser uses bearer JWTs and the `/api` routes. See [API_SPEC.md](docs/API_SPEC.md).

## Repository layout

```text
backend/
  app/                 FastAPI application, SQLAlchemy models and services
  tests/               unittest suites for account/admin, assessment and scoring behavior
  uploads/             Local uploaded files (do not publish candidate data)
  requirements.txt
frontend/
  src/                 React application and module components/styles
  dist/                Existing generated Vite output; rebuild after frontend changes
  package.json
deploy/                Example nginx site for a production build
docs/                  Source-of-truth discovery and audit documentation
```

The SQLite file is configured at `backend/hirex.db`; it is ignored by Git. Local uploads are persisted under `backend/uploads`. Neither database contents nor candidate documents belong in documentation or public artifacts.

## Local setup (Windows PowerShell)

### Backend

From the repository root:

```powershell
Set-Location .\backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:HIREX_SECRET = 'replace-with-a-long-random-secret'
python -m app.migrate upgrade
uvicorn app.main:app --reload
```

For local secrets, copy `backend/.env.example` to `backend/.env`, then edit the
local file with a unique `HIREX_SECRET` and any optional provider credentials.
The backend loads `backend/.env` automatically; process environment values take
precedence. `.env` is ignored by Git. Never put provider keys in `frontend/.env`,
the browser, screenshots, or chat.

`HIREX_SECRET` is required at API startup. Run `python -m app.migrate upgrade` before starting the API; importing `app.main` no longer creates tables, upgrades a schema, or seeds the assessment catalog. The versioned SQLite migrations are additive and repeatable; `python -m app.migrate current` shows the applied version. The default database is `backend/hirex.db`. `HIREX_DATABASE_URL` may override it with a SQLite URL for isolated deployments and migration checks; other database engines are not supported. A fresh database gets the starter assessment catalog once. To restore the catalog explicitly, run `python -m app.migrate seed-catalog`. API docs are exposed by FastAPI at `http://127.0.0.1:8000/docs` when the service is running.

### Database backup and restore

Stop the API before restoring, and preferably before backing up so the SQLite file and upload directory represent the same point in time. Backups contain the database plus all local uploads; store them outside the repository in an access-restricted, encrypted location. The tool does not encrypt backup contents.

```powershell
python -m app.recovery backup 'D:\ProtectedBackups\HireX\snapshot-2026-12-13'
python -m app.recovery restore 'D:\ProtectedBackups\HireX\snapshot-2026-12-13' --confirm
python -m app.migrate upgrade
```

Backup destinations are never overwritten. Restore verifies the manifest, SQLite integrity and file hashes, requires `--confirm`, and writes a pre-restore recovery copy beside the configured database. Restore does not downgrade schema; apply pending additive migrations before restarting. See [the database backup and restore runbook](docs/DATABASE_BACKUP_RESTORE.md) for verification and recovery details.


Email verification and password-reset settings (required for registration verification):

```powershell
$env:HIREX_SMTP_HOST = 'smtp.example.com'
$env:HIREX_SMTP_PORT = '587'
$env:HIREX_SMTP_USER = 'your-mail-user'
$env:HIREX_SMTP_PASSWORD = 'set-outside-source-control'
$env:HIREX_SMTP_FROM = 'HireX <no-reply@example.com>'
# Optional: implicit TLS (for example port 465); otherwise STARTTLS defaults to enabled.
$env:HIREX_SMTP_SSL = 'false'
```

Signup verification and password-reset codes use this SMTP relay. Registration is unavailable until it is configured. Codes expire after ten minutes; verification resends have a 60-second per-email cooldown and codes allow five attempts. Never put real secrets in the repository, command history, or screenshots.

Google sign-in requires a Google OAuth web application client. Set these server-side environment variables; register the exact callback URI in Google Cloud Console and ensure it reaches the backend route. Do not expose the client secret to Vite or the browser:

```powershell
$env:HIREX_GOOGLE_CLIENT_ID = 'set-outside-source-control'
$env:HIREX_GOOGLE_CLIENT_SECRET = 'set-outside-source-control'
$env:HIREX_GOOGLE_REDIRECT_URI = 'https://your-app.example/api/auth/google/callback'
$env:HIREX_FRONTEND_URL = 'https://your-app.example'
```

For local development, configure a registered localhost callback URI and matching frontend URL. Google sign-in links an already registered, email-verified HireX account; it does not create an account.

### Optional AI provider for assessments and interviews

Put one provider configuration in `backend/.env` and restart the backend to
test it. Use the model identifier currently available in your provider account.

For Groq:

```dotenv
HIREX_LLM_PROVIDER=groq
HIREX_LLM_API_KEY=your_groq_key
HIREX_LLM_MODEL=your_available_groq_model
HIREX_LLM_BASE_URL=https://api.groq.com/openai/v1
```

For Gemini:

```dotenv
HIREX_LLM_PROVIDER=gemini
HIREX_LLM_API_KEY=your_gemini_key
HIREX_LLM_MODEL=your_available_gemini_model
HIREX_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta
```

The key stays on the backend. Only one provider is active at a time; change the
four settings and restart to test the other. Interview prompts and answer
evidence, which may include resume-derived details, are sent to the configured
provider when AI interview features run. Generated assessment questions remain
previews until reviewed and explicitly saved.

### Provision an administrator

Public signup always creates a student. Register the intended account, then from `backend` run:

```powershell
python -m app.bootstrap_admin recruiter@example.com recruiter
# or
python -m app.bootstrap_admin professor@example.com professor
```

The command changes the existing account to role `admin` and records `admin_type`. It does not create a new account or set/reset its password. Restart/re-login as needed after provisioning.

### Frontend

In a second PowerShell window from the repository root:

```powershell
Set-Location .\frontend
npm ci
npm run dev
```

Vite runs at a local development address (commonly `http://localhost:5173`; use the address printed by Vite). Its `/api` proxy targets `http://127.0.0.1:8000`. If using a separate browser-reachable API host, set `VITE_API_URL` in the frontend environment and add the exact frontend origin to backend `HIREX_CORS_ORIGINS` (comma-separated). CORS defaults include localhost and 127.0.0.1 on ports 5173 and 5174.

## Tests and build commands

Commands declared by the repository (not executed for this discovery task):

```powershell
# Backend, from backend after activating its virtual environment and setting HIREX_SECRET
python -m unittest discover -s tests -v

# Frontend, from frontend
npm run build
```

**Database caution:** database setup is explicit. `python -m app.migrate upgrade` targets the configured `HIREX_DATABASE_URL` (default `backend/hirex.db`); do not point it at a valuable database until a protected backup is available. Backend tests must still be run with an isolated disposable database and synthetic files. Existing test files and their scopes are listed in [docs/AUDIT_READINESS.md](docs/AUDIT_READINESS.md).

## Hosting and maintenance

`npm run build` writes `frontend/dist`, including a `404.html` that is a copy of `index.html`. A host that answers unknown addresses with `404.html` (nginx, GitHub Pages, Netlify, Cloudflare Pages) opens HireX there, and HireX shows its own Page Not Found screen with a real 404 status. Send `/api/` to the backend before that rule so API errors stay JSON. [deploy/nginx.conf](deploy/nginx.conf) is an example; it has not been run against a live nginx from this repository.

HireX pages live after `#` (`/#/job-roles`), so refreshing or sharing one needs no server rule.

To show the maintenance screen, set `HIREX_MAINTENANCE=true` in the backend environment and restart the API. Every `/api/` route except `/api/health` then answers 503, and open pages cover themselves without losing what was typed. Remove the setting and restart to end it; open pages come back on their own within about 30 seconds.

## Known limitations and security notes

- Resume parsing handles text-based PDF and DOCX files up to 8 MB. Scanned-PDF OCR is not implemented.
- ATS scoring uses explicit/related evidence, lexical relevance and rule-based section/experience/project/certification/quality/technical-expression analysis. It is not an embedding search or general language-quality model. Education/experience output is advisory.
- Resume and interview recording files are local development storage. There is no deployment, object-storage, retention lifecycle, backup, or production-hardening implementation here.
- Test and interview monitoring records context events (for example leaving the tab, copying a question, or a phone, book, laptop or screen in view). Detection is approximate and runs in the candidate's browser; the events do not establish that a candidate cheated. HireX cannot see what happens inside a Google Meet call. The service explicitly disallows face/voice emotion, honesty, personality or intent inference.
- The migration runner is a small project-owned SQLite migration system, not Alembic; it has no automatic downgrade. The database URL is configurable through `HIREX_DATABASE_URL`, but only SQLite is supported.
- Several user changes are currently uncommitted in the working tree. Treat generated outputs and uploads as local state; do not overwrite or remove them while doing unrelated documentation work.
- Review candidate data, recording consent, retention and deployment security before any real recruiting use. This repository is not documented as production-ready.

### ATS analysis returns 401

The ATS analyze/result endpoints require the signed-in user's bearer token. Sign out and sign in again to refresh the browser session, confirm that the backend is running at the configured API origin (`VITE_API_URL`, or the default Vite proxy target), then retry from the authenticated HireX screen. Opening a protected endpoint directly in the address bar does not send the HireX bearer token; use the app or an API client with an `Authorization` header.

## Roadmap

Only the observed repository can confirm current work. A requirements list for additional modules or a release roadmap is not present, so future scope is **unknown** rather than asserted. See [SPEC.md](SPEC.md) for planned/not-implemented items explicitly grounded in repository configuration or absent capabilities.

## Source-of-truth documents

- [SPEC.md](SPEC.md): functional behavior and status classifications.
- [UI_SPEC.md](UI_SPEC.md): frontend pages, design tokens and observed interaction structure.
- [ARCHITECTURE.md](docs/ARCHITECTURE.md): implementation architecture and data flows.
- [API_SPEC.md](docs/API_SPEC.md): endpoint inventory and contract summary.
- [docs/MODULE_INVENTORY.md](docs/MODULE_INVENTORY.md): module implementation matrix.
- [docs/AUDIT_READINESS.md](docs/AUDIT_READINESS.md): verified evidence, risks, unknowns and recommended test order.
- [AGENTS.md](AGENTS.md): repository engineering instructions.
