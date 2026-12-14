# Phase 2 — API Audit

Source reviewed: route decorators and handlers in `backend/app/main.py`, `assessment_api.py`, `interview_api.py`, plus auth helpers/models. Static only; no endpoint was called and app was not imported. All routes use FastAPI's default success status 200 unless explicitly streamed; request validation defaults to 422. There are no declared `response_model`s. Error payloads are generally `{detail: ...}` for `HTTPException`; unexpected exceptions use FastAPI's default 500 response. Use `API_SPEC.md` for complete request field bounds.

## Authentication/error conventions

- `Public`: no bearer token. `Signed-in`: `current_user`. `Admin`: `require_admin` checks the DB-loaded user role.
- Ownership helpers hide some missing/unauthorized application/assessment resources as 404; explicit interview owner violations return 403.
- Observed status classes: 400 business/input errors, 401 bad/expired login/token, 403 role/ownership denials, 404 not found/hidden ownership, 409 duplicates/state conflicts, 413 upload size, 415 recording MIME, 422 Pydantic/business validation, 501 missing report dependency, 502/503/504 provider failures.
- No 429 response/rate limit, common custom 500 handler, or consistent response envelope found.
- Endpoint response descriptions below identify shape/source behavior, not a formal compatibility promise.

## Core routes (`main.py`)

| Method + route | Auth / restrictions | Request → response | DB, validation, errors and audit note |
|---|---|---|---|
| `GET /api/health` | Public | None → `{status}` | No DB. Liveness only; 200. |
| `POST /api/auth/register` | Public | `Registration` → token + user | Writes User. Email syntax only; no mailbox verification. Duplicate email/register no 409. Password min 8/max 128. Fields UI-required beyond department/register are optional here. No rate limit. |
| `POST /api/auth/login` | Public | `Login` → token + user | User lookup + bcrypt verify. Invalid credentials 401 same message. No throttle/lockout; possible timing-based account enumeration because unknown user skips bcrypt. |
| `GET /api/auth/me` | Signed-in | None → private user JSON | Reads current user; invalid token 401. Returns profile PII to self. |
| `GET /api/profile` | Signed-in | None → private user JSON | Same current user read; no frontend direct call found. |
| `PUT /api/profile` | Signed-in self | `ProfileInput` → updated user JSON | Writes user. Register duplicate 409, invalid DOB/phone/academic year/study level 422. Email/role cannot be edited through schema. |
| `POST /api/profile/password` | Signed-in self | current/new/confirm → message | Writes hash. Wrong current password 400; confirmation/reuse 422. Existing JWTs are not revoked. |
| `POST /api/auth/password-reset/request` | Public | EmailStr → generic message | Reads user/code rows; writes code before SMTP delivery. SMTP missing/failure 503. 60s per-email cooldown; no broader rate limit. Known mailbox + SMTP failure returns 503 while unknown mailbox returns generic success, which can reveal existence during outage. |
| `POST /api/auth/password-reset/confirm` | Public | email, six-digit OTP, new/confirm → message | Updates password and removes reset row. Wrong/expired/locked code 400; mismatch 422. Max five attempts, 10-minute expiry. No existing access-token revocation. |
| `POST /api/profile/photo` | Signed-in self | Multipart file → user JSON | Writes local file then DB path; 3MB; extension/MIME/magic-prefix checks; 400 invalid, 413 large. Full image decode/transactional filesystem rollback absent. |
| `GET /api/profile/photo` | Signed-in self | None → image bytes | Path constrained to profile directory and known suffix; 404 absent. Private/no-store. |
| `DELETE /api/profile/photo` | Signed-in self | None → user JSON | Deletes local photo and clears DB path; error between delete and DB commit can leave broken reference. |
| `GET /api/jobs` | Signed-in | None → active job array | Unbounded query; app_json not used. No pagination. |
| `POST /api/jobs` | Admin | `JobInput` → job JSON | Writes job. 400 blank description or empty skills. Title/list item content is not normalized/length-validated consistently; whitespace-only required skill can pass create. |
| `GET /api/jobs/{jid}` | Signed-in; inactive hidden from student | Path int → job JSON | 404 missing/hidden. No frontend direct reference found. |
| `PUT /api/jobs/{jid}` | Admin | `JobInput` → job JSON | Writes existing job; 404 missing; 422 blank title/description/normalized skills. Validation differs from POST. |
| `DELETE /api/jobs/{jid}` | Admin | Path int → `{ok}` | Soft-deactivates; 404 missing. |
| `POST /api/applications?job_id=` | Signed-in student only | Query int → `{id,message}` | Reads active job, checks existing app, inserts. 403 non-student, 404 job, 409 duplicate. No DB unique(student,job): parallel duplicate requests can race. |
| `GET /api/applications/my` | Signed-in | None → app array | Admin gets all applications; student gets own. No pagination; lazy relationships may cause N+1. |
| `GET /api/applications/{aid}` | Signed-in; owner or admin | Path int → application JSON | 404 absent, 403 other student's record. |
| `POST /api/resumes/upload` | Signed-in; application owner or admin | Multipart application_id/file → `{filename,characters,status}` | 8MB; PDF/DOCX extension + accepted MIME incl octet-stream; parser catches all errors and returns 400; 413 too large. Local storage; no malware/content signature scan. Generated timestamp path can collide within a second. DB/file writes are not atomic. |
| `POST /api/ats/analyze/{aid}` | Signed-in; owner or admin | Path int → score + analysis object | Reads resume/job, calculates, upserts result and updates app. 400 no resume; ownership 403/404. No separate per-user endpoint rate limit. |
| `GET /api/ats/{aid}` | Signed-in; owner or admin | Path int → stored score + analysis object | 404 no stored analysis. `json.loads` failure would surface as 500; persisted output is internally generated but not schema-validated on read. |
| `GET /api/admin/candidates` | Admin | Query filters + limit/offset → `{items,total,limit,offset}` | Limit 1–100, scores 0–100; candidates paginated. Per-student count/latest-result queries and serializer lazy loads suggest N+1. |
| `GET /api/admin/candidates/{student_id}` | Admin | Path int → `{profile,applications}` | 404 non-student/missing; returns application contact and ATS analysis detail to admin. |
| `GET /api/admin/candidates/{student_id}/photo` | Admin | Path int → image bytes | 404 absent; parent path/suffix checked; private no-store. |
| `GET /api/admin/analytics` | Admin | ATS filters → analytics object | Loads matching records and aggregates in Python; no pagination. Scale risk; query filters use SQLAlchemy expressions. |
| `GET /api/reports/{aid}/docx` | Signed-in owner/admin | Path int → DOCX stream | Ownership check; 403/404; 501 if dependency unavailable. Export includes candidate name/job/result; no cache header explicitly set. |
| `GET /api/reports/{aid}/pdf` | Signed-in owner/admin | Path int → PDF stream | Same as DOCX; 4 logical sections; export truncation/layout not runtime-tested. |

## Assessment routes (`assessment_api.py`; base `/api/assessments`)

| Method + suffix | Auth / restrictions | Request → response | DB, validation, errors and audit note |
|---|---|---|---|
| `GET /subjects` | Signed-in | None → subject list with topics | Read only; active subjects; unpaginated. |
| `POST /subjects` | Admin | `SubjectInput` → subject JSON | Insert/commit; unique name can fail as uncaught 500 unless lower helper handles it (handler has no IntegrityError catch). |
| `POST /topics` | Admin | `TopicInput` → topic JSON | Insert; duplicate subject/name mapped to 409 with rollback. |
| `GET /questions` | Admin | Query filters → up to 500 question payloads | Read-only; bounded 500; filter behavior in handler. |
| `POST /questions` | Admin | `QuestionInput` → question payload | Service validation; DB commit; duplicate/constraint errors may be uncaught. |
| `POST /questions/extract-document` | Admin | Multipart file/category/subject/topic → filename, parsed candidate list/count/review flag | 15MB bound; 413 large. Document parse is local; no DB persistence until import. Verify format/parser boundaries in tests. |
| `POST /questions/import-extracted` | Admin | `QuestionImportInput` → imported list/count | Validates/stores records; one commit; transaction error handling not consistently translated. |
| `PUT /questions/{question_id}` | Admin | `QuestionInput` → question payload | Updates question; 404 missing; validation via service. |
| `DELETE /questions/{question_id}` | Admin | None → message | Sets active false; 404 missing. Historical exam snapshots preserved. |
| `POST /questions/ai-generate` | Admin | Generic JSON dict → questions/review_required/saved=false | Provider call, no persistence; 503 missing API key; external provider failures mapped by service. No schema for dictionary payload. |
| `POST /questions/validate-preview` | Admin | `{question: object}` → ready/issues | Validation-only; 422 missing/wrong question object. |
| `GET /exams` | Admin | None → exam list | Unbounded non-practice query; drafts include snapshots. |
| `POST /exams` | Admin | `ExamInput` → exam JSON | Creates exam/question snapshots/assignment within helper commits; validation in helpers. |
| `PUT /exams/{exam_id}` | Admin | `ExamInput` → exam JSON | Draft-only; 404 missing; 409 non-draft; 422 invalid audience, release, variants/date. Deletes/recreates mappings/assignments then commits. |
| `POST /exams/{exam_id}/duplicate` | Admin | None → draft exam JSON | Copies question snapshots; no current assignments copied. 404 missing. |
| `POST /exams/{exam_id}/publish` | Admin | None → exam JSON | Publish validation; 404 missing; invalid state/requirements return handler error. |
| `POST /exams/{exam_id}/release-answers` | Admin | None → message | Sets answer release flag. |
| `DELETE /exams/{exam_id}` | Admin | None → message | Draft with no attempts physically deleted; otherwise deactivated. Cascade integrity depends on SQLite FK configuration. |
| `GET /students` | Admin | None → full student list | Unbounded PII list (email, department, registration); admin-only. |
| `GET /jobs` | Admin | None → job id/title list | Unbounded list. |
| `GET /mine` | Signed-in | None → available exams + up to 100 attempts | Personal filtered read. |
| `POST /practice` | Signed-in | Generic JSON dict → started attempt | Creates a practice exam and attempt; dictionary request not strongly schema-defined. Role is any signed-in user unless helper restricts; no separate admin rejection visible in route. |
| `POST /exams/{exam_id}/start` | Signed-in student only | None → attempt JSON | 403 non-student; state/audience/window/limit checks in helper; duplicate concurrent starts may race attempt limit (no unique DB constraint). |
| `GET /attempts/{attempt_id}` | Signed-in owner or admin | Path int → attempt detail | Unauthorized student gets 404; expired attempt may be submitted on read; answer keys hidden until allowed. |
| `PUT /attempts/{attempt_id}/questions/{exam_question_id}` | Signed-in student owner | `AnswerInput` → saved status | 404 hides unauthorized; 409 closed/submitted/deadline; may auto-submit at deadline. DB response upsert guarded by unique constraint. |
| `POST /attempts/{attempt_id}/submit` | Signed-in owner or admin | None → attempt detail | Admin can submit any attempt; student owner only. Submitted attempt idempotently returns current record. |
| `GET /attempts` | Signed-in | None → current user's up to 200 summaries | Query is user-filtered and bounded. |
| `POST /attempts/{attempt_id}/questions/{exam_question_id}/grade` | Admin | `ManualGradeInput` → admin attempt detail | Validates descriptive question/max marks and existing response; 404/409/422. Recalculates and commits. |
| `GET /admin/attempts` | Admin | Optional exam_id/status → up to 1000 summaries | Admin PII output; bounded. |
| `GET /admin/exams/{exam_id}/analytics` | Admin | Exam path → analytics object | Loads all attempts for exam and aggregates in Python; no pagination. |
| `GET /reports/attempts.csv` | Admin | Optional exam_id → CSV bytes | Reads all attempts for exam; unbounded export; sensitive learner result file. |
| `GET /reports/my-attempts.csv` | Signed-in | None → own CSV bytes | User-filtered query; no explicit row limit in export. |

All assessment responses are ad hoc serializers; see `API_SPEC.md` for exact request bounds. Handlers use 404/409/422 for common state/validation cases, but unexpected DB constraint errors can become 500. No 429 limit found.

## Interview routes (`interview_api.py`; base `/api/interviews`)

| Method + suffix | Auth / restrictions | Request → response | DB, validation, errors and audit note |
|---|---|---|---|
| `GET /status` | Signed-in | None → provider status/model | Reveals configured model/AI readiness to authenticated user; no DB. |
| `GET /options` | Admin | None → application/candidate option list | Unbounded; includes candidate name/email/job/resume flag. |
| `POST /` | Admin | `ScheduleInput` → session summary | Requires application + resume; overlap check then insert; 404/422/409. Check-then-insert scheduling overlap is not backed by DB exclusion/unique constraint, so concurrent scheduling can race. |
| `GET /` | Signed-in; admin all, student own | None → up to 250 summaries | Bounded. |
| `GET /analytics` | Admin | None → aggregate report | Loads latest 1000 sessions and all their turns; Python aggregation; N+1 candidate lookup by session. |
| `GET /{session_id}` | Signed-in; owner or admin | Path UUID → summary/detail | Other candidate 403. Full candidate detail available after completion; admin detail includes events/review notes. |
| `POST /{session_id}/start` | Candidate owner; admin explicitly blocked | `{video_consent}` → session summary | 422 missing consent; 409 wrong schedule/status. Writes session status/start/consent. |
| `POST /{session_id}/resume` | Candidate owner; admin explicitly blocked | None → summary | 409 unless active and consented. |
| `POST /{session_id}/question` | Any session owner or admin (no admin rejection) | None → question id/text/competency/time | 409 state/timeout/concurrent generation; 503/502/504 provider failures. BUG: admin can invoke candidate question-generation path. Generation claim is committed before provider; reset on provider exception. |
| `POST /{session_id}/answer` | Any session owner or admin (no admin rejection) | `AnswerInput` → saved + evaluation | 404 question not in session, 409 state/finish/changed response, provider 502/503/504. Answer is committed before evaluation. BUG: admin may submit candidate answer text. |
| `POST /{session_id}/events` | Any session owner or admin (no admin rejection) | `EventsInput` → saved boolean | Only three event strings recorded; unknown strings silently ignored. BUG: admin can post candidate event records. |
| `POST /{session_id}/complete` | Any session owner or admin (no admin rejection) | None → full detail | 409 unless valid completion state. BUG: admin can complete candidate session through API. |
| `POST /{session_id}/recording` | Candidate active owner; admin explicitly blocked | Multipart file → saved/bytes | MIME allowlist and 300MB max; 400 empty, 413 large, 415 wrong MIME. No content sniff/retention quota; stores locally. |
| `GET /{session_id}/recording` | Admin | Path UUID → video bytes | 404 missing/unavailable; hardcodes `video/webm` response even for accepted MP4 upload. |
| `DELETE /{session_id}/recording` | Admin | Path UUID → deleted boolean | File removed then path cleared. Filesystem/DB updates not atomic. |
| `PUT /{session_id}/review` | Admin | `ReviewInput` → saved/notes | Updates review note; max 5000. |

### Endpoint audit conclusion

- Core routes generally check `current_user` and use `owned()` or `require_admin` for sensitive areas. No explicit 429 handling or global API throttling exists.
- Authentication absence is correctly required for account creation/login/reset/health; reset endpoints are intentionally public.
- Existing API contract docs do not imply email verification/OAuth. Those are product requirements from Phase 2 and are absent.
- Admin interview turn actions are the clearest route-level role boundary inconsistency found.
- Upload routes apply size limits, but file storage is local, lifecycle is absent, and media type/content mismatches remain.
- No HTTP/API-level test client coverage was found for route response codes, auth middleware, headers, or serialized schemas.
