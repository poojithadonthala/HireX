# HireX Phase 3 — Authorization Matrix

**Source review only.** “Signed in” means `current_user`; “Admin” means `require_admin`. IDs were not probed. For rows marked owner, code compares authenticated user ID to the persisted owner/candidate ID unless noted. This matrix records implementation as inspected, not runtime proof.

## Core authentication, profile, job, application and ATS routes

| Method and route | Required role | Ownership/resource rule | Implementation and result |
|---|---|---|---|
| `GET /api/health` | Public | None | Public status only. |
| `POST /api/auth/register` | Public | New account forced student | Role field is absent from schema and handler hardcodes student; no public admin escalation found. |
| `POST /api/auth/login` | Public | Valid account credentials | bcrypt verification, generic bad-credential response; no throttle. |
| `GET /api/auth/me`, `GET /api/profile` | Signed in | Self | `current_user`; self profile only. |
| `PUT /api/profile` | Signed in | Self | Updates allowlisted profile schema; role/password hash/admin type are not assignable. |
| `POST /api/profile/password` | Signed in | Self + current password | Checks current password and confirmation; existing tokens remain valid. |
| `POST /api/auth/password-reset/request` | Public | Email challenge | Generic response except configured-SMTP delivery failure can reveal a known address. |
| `POST /api/auth/password-reset/confirm` | Public | Valid email OTP | HMAC/expiry/attempt check; no global/IP limit; successful reset does not revoke current JWTs. |
| `POST/GET/DELETE /api/profile/photo` | Signed in | Self | Authenticated profile owner; generated file name; GET uses own stored path and parent check. |
| `GET /api/jobs` | Signed in | Active jobs only | No private student-specific data. |
| `POST /api/jobs` | Admin | Create job | `require_admin`. |
| `GET /api/jobs/{jid}` | Signed in | Active job for student; admin can see inactive | DB lookup plus role/status condition. |
| `PUT/DELETE /api/jobs/{jid}` | Admin | Job ID | `require_admin`; delete deactivates. |
| `POST /api/applications?job_id=…` | Student | Creates own application | Explicit student role; active job required. Duplicate check is application-side only; race untested. |
| `GET /api/applications/my` | Signed in | Self for student; all for admin | Query is owner-filtered for non-admin; admin receives all. |
| `GET /api/applications/{aid}` | Signed in | Owner or admin | `owned()` returns 403 for another student's row. |
| `POST /api/resumes/upload` | Owner student or admin | Application ID; admin can upload for any application | Owner/admin check; per-file size/type checks. Admin write privilege is broad by design. |
| `POST /api/ats/analyze/{aid}`, `GET /api/ats/{aid}` | Signed in | Application owner or admin | `owned()` enforced. Admin can analyze/read all candidates as recruiter workflow. |
| `GET /api/admin/candidates`, `/api/admin/candidates/{student_id}`, `/photo`, `/api/admin/analytics` | Admin | Candidate/student IDs | `require_admin`; candidate detail rejects non-student IDs; intended broad recruiter access. |
| `GET /api/reports/{aid}/pdf`, `/docx` | Signed in | Application owner or admin | `report_data()` enforces `owned()`; report only when result exists. |

## Assessment routes (`/api/assessments`)

| Method and route | Required role | Ownership/resource rule | Implementation and result |
|---|---|---|---|
| `GET /subjects` | Signed in | Active catalog | Public-to-authenticated catalog; no candidate-specific records. |
| `POST /subjects`, `POST /topics` | Admin | Subject/topic IDs | `require_admin`; topic handler validates parent subject. |
| `GET/POST /questions`, `POST /questions/extract-document`, `/questions/import-extracted`, `/questions/ai-generate`, `/questions/validate-preview`, `PUT/DELETE /questions/{id}` | Admin | Question-bank record IDs | Inspected route decorators require admin. Delete deactivates. |
| `GET/POST /exams`, `PUT /exams/{id}`, `/duplicate`, `/publish`, `/release-answers`, `DELETE /exams/{id}` | Admin | Exam IDs | Admin-only decorators; destructive delete is draft-only without attempts, otherwise deactivates. |
| `GET /students`, `GET /jobs` | Admin | Directory/job data | Admin-only; student list exposes name/email/register number to admins. |
| `GET /mine` | Student (signed-in; admin explicitly 403) | Published exam audience/assignment and self attempts | `_can_access_exam()` filters exam visibility; owner query for attempts. |
| `POST /practice` | Student | Self-created practice attempt | Explicit student guard; selects active bank questions and creates practice exam. |
| `POST /exams/{exam_id}/start` | Student | Published/open exam and assignment/audience eligibility | Explicit student guard; `_start_attempt()` checks access, dates and attempt limit. |
| `GET /attempts/{attempt_id}` | Student owner or any admin | Attempt ID | Owner comparison for student. Admin receives full `admin=True` detail, including **practice attempts**; admin listing at `/admin/attempts` excludes practice. SEC-02. |
| `PUT /attempts/{attempt_id}/questions/{exam_question_id}` | Student owner | Attempt and question belong to same exam; attempt in progress/time valid | Explicit `student` + owner check, exam mapping checked. |
| `POST /attempts/{attempt_id}/submit` | Student owner or admin | Attempt ID | Student must own; admin can submit any attempt. Admin submit permission is broad and can terminate candidate attempt; confirm intended policy. |
| `GET /attempts` | Signed in | Self | Always filters `user_id=user.id`, including for admins; an admin sees only their own attempt list. |
| `POST /attempts/{attempt_id}/questions/{exam_question_id}/grade` | Admin | Attempt/question relationship checked | Admin-only; validates descriptive type/marks and requires submitted response. |
| `GET /admin/attempts`, `/admin/exams/{id}/analytics`, `/reports/attempts.csv` | Admin | Admin datasets | Admin-only; listing excludes practice; analytics and CSV route accept exam ID. CSV includes user-controlled cells without formula mitigation (SEC-03). |
| `GET /reports/my-attempts.csv` | Signed in | Self attempts | Filters by current user; no other candidate records. |

## Interview routes (`/api/interviews`)

| Method and route | Required role | Ownership/resource rule | Implementation and result |
|---|---|---|---|
| `GET /status` | Signed in | Provider configuration status | No sensitive record. Response shows configured model/readiness only. |
| `GET /options`, `POST /` (schedule), `GET /analytics` | Admin | Candidate applications/sessions | Admin-only. Scheduling accepts an application ID and snapshots that application. |
| `GET /` (list) | Signed in | Admin gets all; student gets own sessions | Query filters student by `candidate_id=user.id`; list bounded at 250. |
| `GET /{session_id}` | Owner or admin | Candidate owns session; admin allowed | `_session()` checks candidate ID for students; admin gets detail. In-progress candidate response is reduced. |
| `POST /{id}/start` | Student owner | Scheduled session; consent and join window | Explicitly rejects admin and requires consent. |
| `POST /{id}/resume` | Student owner | In-progress and consent timestamp | Explicitly rejects admin. |
| `POST /{id}/question` | **Should be student owner; actually student owner OR admin** | `_session()` permits owner or admin; then only status checked | **HIGH SEC-01:** missing role rejection lets admin generate/retrieve next candidate question, can mutate turn state. |
| `POST /{id}/answer` | **Should be student owner; actually student owner OR admin** | `_session()` permits admin; question must belong to session | **HIGH SEC-01:** admin can set immutable candidate answer and invoke evaluator. |
| `POST /{id}/events` | **Should be student owner; actually student owner OR admin** | `_session()` permits admin; active-state check | **HIGH SEC-01:** admin can write contextual events attributed to candidate session. |
| `POST /{id}/complete` | **Should be student owner; actually student owner OR admin** | `_session()` permits admin; state/pending-turn conditions | **HIGH SEC-01:** admin can complete a candidate interview. |
| `POST /{id}/recording` | Student owner | Active interview | Explicitly rejects admin; consent is represented by start flow. |
| `GET/DELETE /{id}/recording`, `PUT /{id}/review` | Admin | Session ID | `require_admin`; recording path parent checked before read/delete. |

## Access-control test priorities

1. Add student-vs-admin negative tests to each of the four interview routes in SEC-01; confirm a candidate can still use them.
2. Define and enforce practice-attempt confidentiality for admin direct lookup; test `/attempts/{id}` against practice and assigned attempts.
3. Decide whether admins may submit candidate attempts via `/attempts/{id}/submit`; current role allows it.
4. Exercise every object-ID route with a second synthetic student and unauthenticated request in an isolated API test setup; this audit did not execute them.
