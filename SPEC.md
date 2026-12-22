# HireX Functional Specification (verified baseline)

This document records behavior verified in the current source tree. It is not an acceptance contract for unimplemented work. Status means: **IMPLEMENTED** = a backend/frontend path exists in source; **PARTIALLY IMPLEMENTED** = provider/configuration/runtime limitations remain; **PLANNED / NOT IMPLEMENTED** = capability is explicitly absent or only a prospective requirement; **UNKNOWN** = repository evidence is insufficient. Source links are relative to the repository.

## 1. Vision and target users

HireX currently combines applicant tracking, evidence-oriented resume screening, assessments, and interview scheduling/review. It has two authorization roles: `student` and `admin`. Admin UI labels the latter as recruiter or professor using `admin_type`; both share the same backend admin authorization. The exact institutional/recruitment Review 1 acceptance scope is **UNKNOWN** because no Review 1 brief is present in this repository.

## 2. Roles and permissions

| Role | Current verified permissions |
|---|---|
| Student | Self-register; access own profile, resume/application/ATS result, available roles, assessments, own attempts/results, and scheduled interviews; upload own profile photo and interview recording during an active interview |
| Admin | Account provisioned from an existing account by `backend/app/bootstrap_admin.py`; manage jobs; view candidates, application screening data and analytics; manage assessment bank/exams/results; schedule and review interviews; view/delete interview recordings |

Backend authorization uses JWT bearer tokens, `current_user`, and `require_admin` (`backend/app/auth.py`). Public registration ignores any extra role field and creates a student. `admin_type` is display metadata (`recruiter` or `professor`), not a distinct permission policy. **IMPLEMENTED.**

## 3. Authentication and accounts

- Student registration requires name, valid email, password (8–128 characters), department and register number at the Pydantic boundary. The browser form additionally marks DOB, department description, academic year, study level, branch, section, institution, about, address, phone, gender and guardian name required; backend accepts these as optional. This mismatch is documented.
- Email is normalized with trim and casefold for duplicate check/login. Register number uniqueness is case-insensitive for students.
- Student registration creates an unverified Student and sends a six-digit email OTP. Verification is one-use, expires after ten minutes, has a 60-second resend cooldown and five-attempt cap. No session is issued until verification. Login and protected-route token checks reject unverified accounts. Existing accounts migrated without a verified marker require mailbox verification before use.
- Google sign-in uses a server-side authorization-code exchange, signed Google ID-token/JWKS validation, issuer/audience/expiry/nonce/email checks, PKCE and one-time browser-bound state. It links only a matching existing verified account; it does not provision users or assign roles. A one-use short-lived handoff code is exchanged for the HireX session. SMTP and Google provider configuration are environment-dependent.
- Login returns a 12-hour HS256 JWT and user JSON only after email verification. JWT includes user id (`sub`), role, expiration. Passwords use Passlib bcrypt.
- Authenticated profile editing permits student and admin fields; email/password are not profile-edit fields. Current-password change requires current password and matching confirmation.
- Email OTP password reset requires SMTP environment configuration, returns generic success text for known/unknown email, expires after ten minutes, applies a 60-second resend cooldown, and permits at most five code attempts.
- Student profile photos accept JPG/JPEG/PNG up to 3 MB, verify MIME/type signatures, store locally, and serve only to the authenticated owner; admin candidate image route is admin-only.

Status: signup verification and server-side Google flow are implemented in source. SMTP delivery and real Google sign-in are **PARTIALLY IMPLEMENTED** until provider credentials and callback configuration are supplied and deployed; no live provider call was made in Stage 4.

## 4. Candidate profile

Model fields in `backend/app/database.py`: name, email, role, admin type, department, register number, photo path, DOB, academic year, study level, branch, department description, about, address, section, institution, additional email, phone, gender, guardian name, created timestamp. Sensitive/private fields are included in the signed-in user's profile JSON; public admin candidate profile JSON intentionally omits private fields except the candidate list/detail has contact fields for authorized admins. UI includes circular crop/upload flow. Department options are a frontend constant list in `frontend/src/App.jsx`, not a backend-maintained department catalog. **IMPLEMENTED**, with a hard-coded client-side department list.

## 5. Jobs, applications and resumes

- Admin creates/edits job role title, description, minimum ATS score (0–100), required and optional skills, active flag. Deletion deactivates a job.
- Authenticated students list active jobs, submit once per job, and view their own application. Admin can list all applications.
- Resume upload is tied to an application; accepted extension/type PDF and DOCX, 8 MB maximum. Backend extracts text using pypdf/python-docx, rejects unreadable/short text and replaces an earlier resume file for that application.
- Scanned-document OCR, external resume parser and cloud file storage are **PLANNED / NOT IMPLEMENTED** in this codebase.

## 6. ATS analysis and evidence

`backend/app/services/scoring.py::analyze` computes rule-based component scores on a 0–100 scale. Current weights:

| Component | Weight |
|---|---:|
| Required skill evidence | 40% |
| Preferred/optional skill evidence | 10% |
| Job-description relevance | 10% |
| Experience | 10% |
| Projects | 15% |
| Certifications | 5% |
| Resume quality | 5% |
| Technical expression | 5% |

Education is explicitly excluded from the weighted score. Required skill matches include explicit/related evidence and project-derived evidence; scoring source includes rule-based phrase/section and technical concept extraction. The aggregate is rounded and clamped to 0–100. Qualification requires both score meeting the job threshold and all required skills to have `matched=true` (with no required skills treated as supported). This can yield not-qualified despite meeting the numeric threshold. No embedding model is used.

Analysis is stored per application, with a unique `ATSResult.application_id`; rerunning analysis replaces the stored score/details. The frontend exposes score, component scores, matched/missing skills, project and experience evidence, recommendations, and a four-section report. PDF and DOCX exports are server-generated. **IMPLEMENTED**, with advisory heuristic limitations; the score must not be treated as a standalone hiring decision.

## 7. Assessment module

### Admin workflow

Subjects/topics, question bank creation/edit/deactivation, text-document question extraction/import, AI question preview/validation/save, exam draft creation/edit/duplicate/publish/deactivate, audience/assignment/job linkage, start/end dates, durations, attempts, shuffled/variant question delivery, answer release, attempts, manual descriptive grading, per-exam analytics, CSV exports.

### Student workflow

Assigned/published exams and independent practice; attempt start/resume; persisted answer/mark-for-review/time tracking; timer; submission; answer key/explanation visibility based on release policy; per-topic/difficulty feedback and CSV history. New exams start with camera monitoring selected; the recruiter can choose browser events only or turn it off, and existing exams keep their setting. A monitored test asks for the camera and microphone as soon as it opens; a student who blocks them can continue, and that is recorded. Leaving the test tab or window is sent at once, and returning records how long the student was away. Results & analytics lists tests in progress with these events and refreshes every five seconds. Objective question scoring includes negative marks/tolerance behavior where configured; descriptive questions can remain pending manual review.

Question generation uses `OPENAI_API_KEY` and `HIREX_OPENAI_MODEL` (default model in source); generated questions are preview data until accepted. Without key generation is unavailable; existing question bank and exam flow remain local. **IMPLEMENTED**, with AI generation **PARTIALLY IMPLEMENTED** and provider-dependent.

- A passing mark of 0 means the test has none: it is then reported as neither passed nor failed. Time used is capped at the time the test allowed, because an attempt left open is only closed when it is next opened.

## 8. AI interviews

- Admin schedules technical or HR sessions against an application that has an uploaded resume. Duration 10–120 minutes; grace/finishing window 0–10 minutes; duplicate candidate schedule overlap is rejected.
- Candidate may join within a 15-minute early/late window, must accept video consent, then use browser speech input/output where supported or typed answers. Camera preview/recording depends on browser media support.
- Interview context snapshots role, job description, required/preferred skills, extracted resume text, ATS project/experience evidence and inferred coverage targets. PII-like email/phone substrings are stripped from resume context before provider submission.
- LLM question generation and answer evaluation use a configurable chat-completions endpoint. Answer is committed before external evaluation. Interview stops requesting new topics at target duration but allows current response through the configured grace window.
- Admin reviews questions, answers, evidence, score, confidence, supportive transcript-based improvement notes, human-review marker and recording; can save review notes/delete recording.
- After an interview the student can open their own report: questions, their answers, and the AI score and feedback for each. Recruiter notes, the recording and context events are not shown to them, and the API does not send them the AI's notes for the recruiter (why a question was asked, confidence, follow-up and human-review flags).
- During an interview the candidate's browser records context events for the recruiter to review: leaving the tab or window, copying question text (blocked), large pastes, the camera stopping, and no face, more than one face, a phone, book, laptop, TV or monitor in view. Face and object checks run on the candidate's device with the bundled MediaPipe models; only the event type, time and length are stored. Nothing is recorded during a pause, and sound is not checked because candidates speak. Events never change a score or end an interview, and they do not establish cheating. Prompt rules explicitly prohibit inference of emotion, fear, shock, honesty, personality, intent, gaze, posture, accent, disability or use of another tab.

Status: scheduling/review flow **IMPLEMENTED**; provider-dependent generation/evaluation **PARTIALLY IMPLEMENTED**; camera/transcription/speech depend on browser permissions/support. No trained model is included. Emotion recognition or tab-cheating determination are **PLANNED / NOT IMPLEMENTED** and explicitly excluded from current prompts.

## 9. Dashboards, reports and analytics

- Admin dashboard totals include students, roles, applications, ATS screens, assessments/interview counts where those API calls succeed; ATS visualizations use stored ATS results. Missing module API data is represented with fallback/null values.
- Student dashboard combines their applications, role data, available assessments/interviews, selected saved attempt/interview details and recommendations. It is assembled client-side from current APIs, not a separate dashboard API.
- Admin final analysis combines ATS analytics/candidate list, assessment attempts and interview analytics; student results show own applications/assessments/interviews. Assessment reports export CSV. ATS export generates PDF/DOCX. Interview exports are not present.
- Notification control in the top bar is explicitly disabled as unavailable. **NOT IMPLEMENTED** as a notification system.

## 10. Data entities and relationships

Core entities: User; Job; Application (student + job); Resume (application, unique one per application); ATSResult (application, unique one per application); PasswordResetCode. Assessment entities: AssessmentSubject, AssessmentTopic, AssessmentQuestion, AssessmentExam, AssessmentExamQuestion snapshot, AssessmentAssignment, AssessmentAttempt, AssessmentResponse. Interview entities: InterviewSession, InterviewTurn, InterviewEvent. Field-level definitions are in `backend/app/database.py`, `assessment_models.py`, `interview_models.py`; no separate formal schema/migration history exists.

## 11. Current workflow and error behavior

1. Student registers/signs in; session bearer token is held in browser local storage.
2. Student applies to active role, uploads PDF/DOCX, then initiates ATS analysis. Analysis can be rerun and is saved per application.
3. Student browses available and assigned assessments; answers save through API and results appear after submit/release/manual grade.
4. Admin schedules an interview; student joins during time window and consents to video recording; each submitted answer persists before AI evaluation; recruiter reviews later.
5. Errors are returned as FastAPI `detail`. A problem that stops a whole page opens a shared error page (`UI_SPEC.md`, error states); a smaller one is shown as a notice or inside the list that failed, with Try again.

## 12. Planned / not implemented and unknowns

| Capability | Status | Evidence/limit |
|---|---|---|
| Deployed production environment, CI/CD, external object storage | PLANNED / NOT IMPLEMENTED | No deployment or infrastructure files discovered |
| OCR for scanned resumes/questions | PLANNED / NOT IMPLEMENTED | Parsers extract embedded text only |
| Embedding/semantic vector ATS model | PLANNED / NOT IMPLEMENTED | ATS scoring is rule/lexical code |
| Emotion, honesty, gaze/posture or tab-use classification | PLANNED / NOT IMPLEMENTED; excluded | Interview prompts prohibit these inferences; visibility events are contextual |
| Notification delivery/inbox | PLANNED / NOT IMPLEMENTED | UI control disabled |
| Data retention/deletion policy and recording lifecycle | UNKNOWN / absent | No retention scheduler/policy implementation found |
| Formal OpenAPI contract snapshots and generated clients | UNKNOWN / absent | FastAPI runtime OpenAPI exists, no checked-in snapshot/client |
| Exact Review 1 requirements | UNKNOWN | No source document located in repo |
| Live page behavior across actual browser/device sizes | UNKNOWN | CSS/source inspected; no browser QA performed in this task |

Further architecture, endpoint and UI details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API_SPEC.md](docs/API_SPEC.md) and [UI_SPEC.md](UI_SPEC.md).
