# HireX Architecture (verified from repository)

## System shape

```mermaid
flowchart LR
  Browser[React + Vite browser client] -->|Bearer JWT / JSON or multipart| API[FastAPI app]
  API --> Auth[JWT auth and role/ownership dependencies]
  API --> Core[(SQLAlchemy / SQLite)]
  API --> Uploads[Local backend/uploads]
  API --> Scoring[Rule-based ATS scoring]
  API --> Assessment[Assessment services]
  API --> Interview[Interview service]
  Interview -->|chat-completions HTTP when configured| Provider[Configured LLM provider]
  Assessment -->|question generation HTTP when configured| Provider
  API -->|SMTP when configured| Mail[SMTP server]
```

Arrows indicate calls found in code, not deployment topology. The repository contains no production infrastructure configuration.

## Frontend architecture

- `frontend/src/main.jsx` mounts React `App` and imports `style.css` followed by `design-system.css`.
- `App.jsx` owns auth token/user, page navigation, job/application data, dashboards, profile/settings, top shell, root notices, and crop UI. Navigation is conditional on `user.role`; there is no router dependency.
- Feature modules are `AssessmentModule.jsx`, `InterviewModule.jsx`, and `FinalAnalysisModule.jsx`; each receives token, user, and API base and makes its own fetch calls.
- API root is `VITE_API_URL || ''`; normal dev request goes through Vite `/api` proxy to `http://127.0.0.1:8000`.
- Auth token is stored in `localStorage`; frontend helper adds bearer header and clears token/user on 401.
- Charts are generated in React from JSON values using CSS/SVG; no chart dependency is listed.

## Backend architecture

- `backend/app/main.py` creates a FastAPI application, imports services/routers, creates tables, calls `migrate_schema()`, and seeds assessment catalog at module import/startup.
- Core routes and models are in `main.py` / `database.py`; assessments use `assessment_api.py`, `assessment_models.py`, `services/assessment_service.py`; interviews use `interview_api.py`, `interview_models.py`, `services/interview_service.py`.
- SQLAlchemy `SessionLocal` binds to a SQLite engine. `get_db` yields/closes a session. SQLite `check_same_thread=False` is set.
- `database.py` hard-codes `backend/hirex.db`; there is no environment lookup, Alembic directory or migration history. `migrate_schema()` only performs add-column/index statements for the core `users` table. `Base.metadata.create_all` creates current model tables but does not migrate existing table definitions comprehensively.
- `app/request_limits.py` caps the size of every request body, counting the bytes as they arrive, because FastAPI reads the body before it checks who is signed in. A new upload endpoint must be added to `UPLOAD_PATHS` there.
- Backend errors typically raise FastAPI `HTTPException`; request validation is from Pydantic. `app/error_handling.py` adds the cases FastAPI does not answer as JSON: an unexpected failure is a 500 with a general `detail` (the traceback goes to the server log only), a busy database is a 503 with `Retry-After`, and an ID too large for SQLite is a 400. In the browser, `src/apiClient.js` turns every failed response into an error with a readable message and its `status`.

## Authentication and authorization flow

1. Login or registration verifies/stores bcrypt hash; auth response includes a JWT.
2. `auth.py` signs HS256 with required `HIREX_SECRET`; token subject and role are included, expiration is 12 hours.
3. `OAuth2PasswordBearer` extracts bearer token. `current_user` decodes token and loads account by ID from DB. `require_admin` checks DB user's role string.
4. Application, attempt and interview endpoints additionally check ownership in handlers.
5. Public registration always sets role student. `bootstrap_admin` promotes an existing account from shell; there is no public role selector.

## Database entities and key relationships

Core: User → Job (created_by), Application → User student + Job, Resume (unique application), ATSResult (unique application), PasswordResetCode (email keyed; no user FK). Assessment: subjects/topics/questions, exam snapshots/questions, assignments, attempts and responses. Interview: sessions linked to application/candidate/creator, ordered turns, events. See field definitions in corresponding model files and the inventory in `SPEC.md`.

## Resume upload and ATS pipeline

1. Authenticated multipart upload references an application and is ownership checked.
2. Extension/content type and 8 MB bound are checked; PDF text extracted through pypdf, DOCX paragraphs/tables through python-docx. Text shorter than 30 characters is rejected. Files are written locally; prior resume for the application is replaced.
3. `/api/ats/analyze/{aid}` calls `services.scoring.analyze(extracted_text, job)`, upserts one ATSResult per application and changes application status/stage.
4. The scorer parses sections and evidence, calculates weighted components, applies required-skill gate and returns structured detail. Weights and qualification rules are in `SPEC.md`.
5. UI consumes stored detail and requests PDF/DOCX export endpoints, which generate server-side documents from stored result data.

No OCR, embedding service or cloud storage pipeline exists in the source inspected.

## Assessment pipeline

- On module initialization, database tables are created and `seed_assessment_catalog` inserts catalog rows when absent. Assessment API provides question bank/exam/attempt operations and assessment service contains parsing, generation and question validation helpers.
- Exam question snapshots are stored in `AssessmentExamQuestion.snapshot_json`; attempt answers are stored in `AssessmentResponse.answer_json`, supporting later review even if bank data changes.
- Objective scoring and result breakdown are performed server-side. Descriptive responses can require admin grading. Answer disclosure is controlled by release settings and attempt state.
- Optional AI generation uses `OPENAI_API_KEY` and `HIREX_OPENAI_MODEL` via standard-library HTTP call. It produces preview output; approval/save remains an admin action.

## Interview pipeline and provider data

- Admin chooses an application. Scheduler snapshots job/resume/ATS context into `InterviewSession.context_json`; email/phone-like substrings are redacted from resume text before snapshot.
- Candidate joins during the scheduling window and must acknowledge video consent. Browser code uses camera, speech recognition/synthesis when supported and typed fallback; recording upload uses local file storage.
- Question and evaluation provider calls are made from server-side `interview_service.py` through `urllib` to `{HIREX_LLM_BASE_URL}/chat/completions`. Key is `HIREX_LLM_API_KEY` or `OPENAI_API_KEY`; model is `HIREX_LLM_MODEL` (default configured in code). Transcript/resume context is included in provider request. Network/provider errors map to 502/503/504.
- Submitted answer is committed before evaluation call, reducing risk of answer loss on provider failure. Provider-generated evaluation is stored as JSON in turn record.
- Page, clipboard and camera context events persist with their time and length and appear in recruiter review. Test events are sent as they happen; the recruiter's live view polls `GET /api/assessments/admin/attempts` (there is no push channel). Face and object detection runs in the candidate's browser (`frontend/src/monitoring.js`, shared by tests and interviews); no detector determines whether another tab was used to find answers. The prompt prohibits biometric/emotion/trustworthiness inference.

This is an integration wrapper, not an included trained model. Provider availability, retention, data-processing terms and compatibility are external/unverified.

## Email OTP

Password-reset request requires SMTP config and sends a six-digit code. Code is stored as HMAC-SHA256 keyed using `HIREX_SECRET`, expires after ten minutes, has a one-minute resend cooldown and five attempt limit. SMTP supports configured SSL or STARTTLS. It is not an email ownership verification flow for registration.

## Configuration, deployment and errors

| Setting | Use/default |
|---|---|
| `HIREX_SECRET` | Required JWT and OTP HMAC secret; startup raises if absent |
| `HIREX_CORS_ORIGINS` | Comma-separated origins; defaults localhost/127.0.0.1 ports 5173/5174; credentials disabled |
| `HIREX_SMTP_*` | Optional SMTP for OTP; host, port, user, password, from; TLS controls in README |
| `OPENAI_API_KEY`, `HIREX_OPENAI_MODEL` | Optional assessment question generation |
| `HIREX_LLM_API_KEY` or `OPENAI_API_KEY`, `HIREX_LLM_MODEL`, `HIREX_LLM_BASE_URL` | Optional interview provider |
| `HIREX_MAINTENANCE` | `true` answers every `/api/` route except `/api/health` with 503 and `code: "maintenance"` |
| `VITE_API_URL` | Optional browser API origin; defaults to same-origin `/api` dev proxy |

Uploads are local beneath backend. `.gitignore` ignores SQLite DB, venv, pycache, frontend node_modules and interview uploads; it does not ignore every path under general `backend/uploads`. Review repository tracking before handling real candidate files. `deploy/nginx.conf` is an untested example for serving the build and passing `/api/` to the backend. No deployment, TLS termination, production object storage, observability, backup, rate-limit middleware, or lifecycle retention configuration was found. Do not treat local defaults as production-safe.

## Known architecture limitations

- SQLite URL is hardcoded despite old README language about `DB_URL`; only a narrow SQLite startup migration is present.
- `main.py` is a large module mixing schemas, endpoint logic, service orchestration, and export generation.
- Frontend API access patterns are duplicated among root and module components; no generated client/typed shared API layer.
- Dependency manifest uses floating `latest` for core frontend libraries, while lockfile fixes the currently resolved versions.
- Local upload paths and personal data have no documented retention/purge job.
- Provider requests transmit resume-derived context/answers to configured external provider. Data handling terms and deployment consent process remain external work.
