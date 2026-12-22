# HireX API Specification (source-verified inventory)

**Source files:** `backend/app/main.py`, `assessment_api.py`, `interview_api.py`, `auth.py`, `database.py`, `assessment_models.py`, `interview_models.py`. FastAPI generates runtime OpenAPI at `/openapi.json` and Swagger UI at `/docs`; no checked-in OpenAPI snapshot is present. Routes below reflect registered decorators. Unless stated, successful handler responses use HTTP 200; FastAPI request validation uses 422. Error bodies use `{"detail": ...}` unless FastAPI handles validation, in which case `detail` is a validation-error array.

## Authentication conventions

- Protected routes require `Authorization: Bearer <JWT>` using OAuth2 bearer parsing. Token lifetime is 12 hours. `current_user` also requires the current DB account to have `email_verified=true`.
- **Public** means no `current_user` dependency.
- **Signed-in** means `current_user`; route may further restrict role or ownership.
- **Admin** means `require_admin`, which checks `user.role == "admin"`.
- Public signup creates `student`. Admin provisioning is an out-of-band shell command.
- Most resource ownership failures are 403; missing resources 404. Exact additional status codes are summarized where verified.
- Every error is JSON with a `detail` message. 422 `detail` is a list of field problems. 429 and busy or maintenance 503 answers carry `Retry-After` in seconds. An unexpected failure is a 500 with a general message; its cause is only in the server log.
- A request body over the general limit answers 413 before sign-in is checked: 2 MB, 16 MB for file uploads and the question import, 310 MB for interview recordings. The smaller per-file limits below still apply.
- While `HIREX_MAINTENANCE` is on, every `/api/` route except `/api/health` answers 503 with `{"detail": …, "code": "maintenance"}`.
- No route declares an explicit response model; responses below describe handler return shapes verified in source, not generated schema guarantees.

## Core API routes (`main.py`)

| Method and route | Access | Request | Success response / behavior |
|---|---|---|---|
| `GET /api/health` | Public | None | `{"status":"ok"}`, or `{"status":"maintenance"}` during maintenance |
| `POST /api/auth/register` | Public | JSON `Registration`: name (2–120), `EmailStr`, password (8–128, at least one letter and one number), department and register_number required; optional profile fields (date_of_birth: in the past, age 16–100; academic_year `YYYY-YYYY`, end after start, at most 6 years, start ≥ 1950, end ≤ current year + 10; additional_email must differ from the login email) | Creates a pending Student and emails a six-digit verification code; returns generic message/email/verification_required, no session. Requires SMTP config; duplicate 409; validation 422 |
| `POST /api/auth/login` | Public | JSON `{email: EmailStr, password: string}` | token and user only for verified account; invalid credentials 401; valid unverified account 403 |
| `POST /api/auth/verify-email` | Public | `{email,otp: six digits}` | Verifies once and returns HireX session; invalid/expired/exhausted code 400. Ten-minute expiry, five-attempt cap |
| `POST /api/auth/verify-email/resend` | Public | `{email: EmailStr}` | Generic message; 60-second per-email cooldown; SMTP config required |
| `GET /api/auth/google/start` | Public | None | Redirects to Google authorization; requires client id/secret, exact callback URI, configured frontend URL; state cookie is HttpOnly/SameSite=Lax |
| `GET /api/auth/google/callback` | Public | Google `code`, `state` query | Exchanges code server-side, validates ID token, links existing verified email, redirects with short-lived handoff code in URL fragment. When it fails in a browser it redirects to the frontend with `#google_error=<status>`; other clients get the JSON error |
| `POST /api/auth/google/exchange` | Public | `{code: one-time handoff}` | Consumes handoff once and returns HireX session; invalid/expired code 400 |
| `GET /api/auth/me` | Signed-in | None | Private profile JSON |
| `GET /api/profile` | Signed-in | None | Private profile JSON |
| `PUT /api/profile` | Signed-in | JSON `ProfileInput` (name required; profile fields optional; same date_of_birth, academic_year and additional_email rules as registration) | Updated private profile; student dept/register required; duplicate register 409; rule failures 422. Another account's address is accepted as additional_email so the response never reveals which emails are registered |
| `POST /api/profile/password` | Signed-in | `{current_password,new_password,confirm_password}`; new password 8–128 with at least one letter and one number | `{message}`; wrong current password 400, mismatch/reuse 422 |
| `POST /api/auth/password-reset/request` | Public | `{email: EmailStr}` | Generic `{message}`. 503 if SMTP not configured or delivery fails. Ten-minute code; 60s resend cooldown |
| `POST /api/auth/password-reset/confirm` | Public | `{email,otp: six digits,new_password: 8–128 with at least one letter and one number,confirm_password}` | `{message}`; invalid/expired/attempted code 400; mismatch 422 |
| `POST /api/profile/photo` | Signed-in | Multipart `file`; JPG/JPEG/PNG, max 3 MB | Updated profile JSON; bad type/signature 400, too large 413 |
| `GET /api/profile/photo` | Signed-in owner | None | Current user's image bytes; 404 absent or invalid stored path |
| `DELETE /api/profile/photo` | Signed-in | None | Updated profile JSON with no photo |
| `GET /api/jobs` | Signed-in | Optional query `include_closed` (default `false`) | Active job JSON list; for admins `include_closed=true` also returns closed (inactive) roles, students always get active roles only |
| `POST /api/jobs` | Admin | JSON `JobInput`: title, description, minimum_score 0–100, required_skills list, optional_skills list default `[]`, active default `true` | Created job JSON; 400 empty description/required skills |
| `GET /api/jobs/{jid}` | Signed-in | Path integer | Job JSON; inactive job hidden from non-admin; 404 missing/hidden |
| `PUT /api/jobs/{jid}` | Admin | Same `JobInput` | Updated job JSON; 404 missing; 422 invalid/empty required values |
| `DELETE /api/jobs/{jid}` | Admin | Path integer | `{"ok":true}`; closes the role (sets `active=false`), does not physically delete. Reopen with `PUT` and `active: true` (409 when an open role already has the title) |
| `POST /api/applications?job_id=…` | Signed-in student | Query `job_id` integer; no JSON body | `{id,message}`; 403 non-student, 404 inactive/missing job, 409 duplicate application |
| `GET /api/applications/my` | Signed-in | None | Application JSON list; admins receive all applications, students own only |
| `GET /api/applications/{aid}` | Signed-in owner/admin | Path integer | Application JSON; 404 missing, 403 another student's record |
| `POST /api/resumes/upload` | Signed-in owner (admin can upload as admin) | Multipart `application_id`, `file`; PDF/DOCX up to 8 MB | `{filename,characters,status}`; 400 unsupported/unreadable, 413 too large |
| `POST /api/ats/analyze/{aid}` | Signed-in owner/admin | Path application ID | `{application_id,score,...analysis detail}`; 400 no resume; result saved/upserted |
| `GET /api/ats/{aid}` | Signed-in owner/admin | Path application ID | Stored analysis; 404 not yet available |
| `GET /api/admin/candidates` | Admin | Query filters (text filters match `%` and `_` literally): department, register_number, search, job_id, status, min_score/max_score (0–100), date_from/date_to, limit (1–100 default 25), offset (default 0) | `{items,total,limit,offset}` paginated student directory |
| `GET /api/admin/candidates/{student_id}` | Admin | Path integer | `{profile,applications}`; analysis attached where stored; 404 not student |
| `GET /api/admin/candidates/{student_id}/photo` | Admin | Path integer | Candidate image bytes; 404 absent/invalid |
| `GET /api/admin/analytics` | Admin | Same ATS filters as candidate view, except no pagination | ATS scores, qualification/distribution, department and job aggregates from stored ATS results |
| `GET /api/admin/ranking` | Admin | Optional `job_id`, `department`, `batch` and weight query values (each 0–100) | `{rows,…}`; students with results in more of the weighted areas rank first, then by score. Each row has `decision` (`hired`, `shortlisted`, `rejected` or `null`) from the student's applications (for the selected job when one is given) |
| `GET /api/reports/{aid}/docx` | Signed-in owner/admin | Path application ID | DOCX stream; 403 unauthorized owner, 404 no result, 501 missing dependency |
| `GET /api/reports/{aid}/pdf` | Signed-in owner/admin | Path application ID | PDF stream; same ownership; 501 missing dependency |

The field constraints for profile and job request objects are defined in `main.py`; they are not Pydantic classes stored in a separate schemas module.

## Assessment routes (`/api/assessments`, `assessment_api.py`)

### Request objects

- `SubjectInput`: `name` 2–120, category default `Technical` 2–80, description default empty max 2000.
- `TopicInput`: name 2–140, subject_id integer, optional parent_id.
- `QuestionInput`: prompt 8–10000; category default Technical; optional subject/topic IDs; difficulty default medium; question_type default single_choice; options array; arbitrary correct_answer; explanation/concept strings; rubric array; marks >0 and ≤100; negative_marks 0–100; tolerance 0–1,000,000; source default manual. Additional enum/business validation is performed by helper code.
- `ExamInput`: title 3–180; description max 5000; type default technical; duration 1–600 minutes; passing_marks ≥0; attempt_limit 1–20; optional ISO-like start/end strings; answer_release; audience and audience_data; optional job_id; question_ids, variant_groups; delivery mode; shuffle flags; sections. Helpers validate the detailed semantics.
- `QuestionImportInput`: 1–200 `QuestionInput` records.
- `AnswerInput`: arbitrary answer, marked_for_review default false, seconds_spent 0–36000.
- `ManualGradeInput`: marks_awarded ≥0 and feedback max 5000; awarded marks are also checked against question marks by handler.
- Practice and AI-generation routes accept JSON dictionaries rather than a dedicated Pydantic model; request shape is therefore less strongly specified.

### Route inventory

| Method and route | Access | Purpose and response |
|---|---|---|
| `GET /subjects` | Signed-in | Active subject catalog |
| `POST /subjects` | Admin | Create subject; subject JSON |
| `POST /topics` | Admin | Create topic under subject; topic JSON |
| `GET /questions` | Admin | Filtered question-bank rows; query filters include category, subject/topic, difficulty, type, active/search as implemented |
| `POST /questions` | Admin | Validate and save question; bank question JSON |
| `POST /questions/extract-document` | Admin | Multipart document extraction/preview for supported text-bearing files |
| `POST /questions/import-extracted` | Admin | Import selected extracted questions; JSON list wrapper |
| `PUT /questions/{question_id}` | Admin | Edit bank question |
| `DELETE /questions/{question_id}` | Admin | Deactivate a question rather than hard-delete |
| `POST /questions/ai-generate` | Admin | Provider-backed AI question preview; 503 when `OPENAI_API_KEY` absent, provider error statuses mapped |
| `POST /questions/validate-preview` | Admin | Validate one generated preview without saving it |
| `GET /exams` | Admin | Exam list |
| `POST /exams` | Admin | Create draft exam and associate question snapshots/assignments as configured |
| `PUT /exams/{exam_id}` | Admin | Update exam configuration |
| `POST /exams/{exam_id}/duplicate` | Admin | Create draft duplicate |
| `POST /exams/{exam_id}/publish` | Admin | Validate and publish |
| `POST /exams/{exam_id}/release-answers` | Admin | Release answer key according to exam policy |
| `DELETE /exams/{exam_id}` | Admin | Remove/deactivate exam according to handler status rules |
| `GET /students` | Admin | Student list for assessment assignment |
| `GET /jobs` | Admin | Job list for assessment linkage |
| `GET /mine` | Signed-in | Current user's available assessments and attempts |
| `POST /practice` | Signed-in | Create/start independent practice attempt from requested selection; dictionary request |
| `POST /exams/{exam_id}/start` | Signed-in | Start eligible exam or return existing permitted attempt |
| `GET /attempts/{attempt_id}` | Signed-in owner/admin | Attempt details; correct answers withheld until release/eligibility. `result.passed` is true/false only for a marked test with a passing mark above 0, otherwise null. `time_taken_seconds` is never more than the test allowed |
| `PUT /attempts/{attempt_id}/questions/{exam_question_id}` | Signed-in student who owns attempt | Save answer, review flag and time spent; deadline can auto-submit and return 409 |
| `POST /attempts/{attempt_id}/submit` | Signed-in owner or admin | Submit and return graded/current attempt summary |
| `GET /attempts` | Signed-in | Current user's attempt list |
| `POST /attempts/{attempt_id}/questions/{exam_question_id}/grade` | Admin | Manually grade descriptive response |
| `GET /admin/attempts` | Admin | Filtered attempt list (`exam_id`, `status`). Each row has `expires_at` and `monitoring`: `mode`, event `counts`, `away` (left and not back yet) and `last_event` |
| `GET /admin/exams/{exam_id}/analytics` | Admin | Per-exam attempt, subject and question metrics. With no passing mark (0), `passed` and `failed` are 0 and `pass_percentage` is null |
| `GET /reports/attempts.csv` | Admin | Assessment attempts CSV (optional exam filter); Pass/fail is empty while there is no result |
| `GET /reports/my-attempts.csv` | Signed-in | Current user's attempt history CSV |

Assessment handlers commonly use 400 for invalid workflow requests, 403 for unauthorized/non-owned attempts, 404 missing records and 409 for invalid state transitions; exact checks are endpoint-specific. Full route code is authoritative where this summary omits detailed generated JSON fields.

## Interview routes (`/api/interviews`, `interview_api.py`)

### Request objects

- `ScheduleInput`: application_id; interview_type `technical|hr`; scheduled_at datetime; duration 10–120 (default 30); grace_minutes 0–10 (default 3).
- `StartInput`: `video_consent: bool`.
- `AnswerInput`: question_id and answer (1–12000 characters).
- `EventsInput`: list of event strings, max 50 per request; only `page_hidden`, `page_visible`, `camera_ended` are stored.
- `ReviewInput`: notes default empty, max 5000.
- `RescheduleInput`: scheduled_at datetime (not in the past); duration 10–120 (default 30); grace_minutes 0–10 (default 3).

### Route inventory

| Method and route | Access | Purpose and response |
|---|---|---|
| `GET /status` | Signed-in | Provider availability/model and browser speech capability description |
| `GET /options` | Admin | Application candidates and whether each has a resume; applications that are hired or not selected are left out |
| `POST /` | Admin | Schedule session for application; 404 missing app, 422 missing resume/role or start time in the past, 409 overlapping session |
| `POST /{session_id}/cancel` | Admin | Cancel a session that has not started (status `scheduled`, including missed ones): status becomes `cancelled` and the student is notified; 404 missing, 409 any other status |
| `PUT /{session_id}/schedule` | Admin | `RescheduleInput`; move a session that has not started to a new time, length and grace; the student is notified. 404 missing, 409 not `scheduled`, closed application or overlapping session, 422 start in the past |
| `GET /` | Signed-in | Admin list all sessions; students list their own, max 250 |
| `GET /analytics` | Admin | Aggregate session/answer score, review, type, department and competency values (latest 1000 sessions) |
| `GET /{session_id}` | Signed-in owner/admin | Session summary; full detail for admin and completed student session. The student's copy leaves out the AI's notes for the recruiter: each turn's `rationale`, and `confidence`, `follow_up_needed`, `follow_up_reason` and `human_review` in its evaluation |
| `POST /{session_id}/start` | Student owner | Start only within 15 min before/after schedule and with video consent; 409 outside window/state |
| `POST /{session_id}/resume` | Student owner | Retrieve in-progress consented session |
| `POST /{session_id}/question` | Student owner | Fetch current unanswered question or generate next; provider dependency; 409 invalid/finished state, 503 unconfigured provider, 502/504 provider errors |
| `POST /{session_id}/answer` | Student owner | Save answer first, then provider evaluation; response contains saved flag and the candidate's feedback (`score`, `evidence`, `strengths`, `improvements`); prior response is immutable |
| `POST /{session_id}/events` | Student owner | Store allowed context events. Each item is an event name, or `{type, duration_seconds?, seconds_ago?}`; at most 50 per request and 500 per interview. Unknown types are ignored; nothing is stored while the interview is paused. The recruiter's interview detail returns them as `monitoring` |
| `POST /{session_id}/complete` | Student owner | Complete after current answer is finished or grace window passed; returns the student's own detail, as in `GET /{session_id}` |
| `POST /{session_id}/recording` | Candidate in active session | Multipart WebM/MP4 upload, max 300 MB; 400 empty, 413 too large, 415 unsupported type |
| `GET /{session_id}/recording` | Admin | Stream recording, private/no-store; 404 absent/unavailable |
| `DELETE /{session_id}/recording` | Admin | Delete local recording and clear path |
| `PUT /{session_id}/review` | Admin | Save recruiter review notes |

Session ownership helper returns 403 for another student's session. The model prompt prohibits face/voice affect, character or cheating inferences; stored browser visibility events are not a validated misconduct classifier.

## API discrepancy / caveats

- There is no external API specification or checked-in OpenAPI JSON; runtime generated OpenAPI can differ from the prose summary when route code changes.
- Assessment `/practice`, `/questions/ai-generate`, `/questions/validate-preview` use dictionary bodies rather than dedicated request schemas. Some route error and response detail is not expressed in typed response models.
- The code does not set explicit response models; treat response key descriptions as observed implementation, not a compatibility guarantee.
- SQLite is hard-coded in `database.py`; the README previously said `DB_URL` could be changed, but no such environment lookup exists.
- No route inventory in this document should be used as a substitute for current code review before client changes.
