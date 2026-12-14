# AI security and privacy audit — Phase 6

## Prompt injection and untrusted content

Interview system prompts explicitly classify resume, job description, conversation and candidate answer as untrusted. They are sent as serialized user-role JSON, not interpolated into system instructions. This is a useful boundary, but prompt-only defenses are probabilistic; no injection detection, adversarial tests, or independent output safety review exists. Generated coverage/evaluation is not trusted as executable instruction, but some fields are stored and displayed as recruiter-facing text.

Assessment generation places administrator-supplied topic/category fields and existing question text in user input. Instructions occupy the API `instructions` field, but injection resistance is not verified. Generated content is validated structurally and requires admin review, which limits direct publication risk but does not prove factual correctness.

## Data exposure and retention

Interview provider payload includes resume text (up to 18,000 characters for questions; 4,000 for evaluations), job description, skill lists, previous turns (last 16), and current answer (up to 12,000 chars). Email and phone patterns are redacted in the stored interview context. Provider is configurable for interview; assessment generation sends prompts to OpenAI. Actual provider data retention, region, contractual terms and deployment consent are unknown. No API keys are emitted in responses by reviewed provider code; `/status` exposes readiness boolean and model identifier to any signed-in user.

Interview video is stored locally and stream/delete are admin-only. Candidate consent is required at start and frontend notice describes recording/provider processing. No retention expiry/purge job was found in reviewed implementation. Candidate answer and generated evaluation persist in database JSON.

## Authorization and model authority

Non-admin interview callers are restricted to their own sessions. **Authorization gap:** `_session` allows admins through, and interview `/question`, `/answer`, `/events`, `/complete` routes do not explicitly reject admins; a signed-in admin can invoke candidate-turn actions, including triggering provider work or writing an answer/event in an in-progress interview. `/start` and `/resume` explicitly reject admin. Admin-only review and recording operations require admin. Assessment generation and validation preview require admin. Model output does not directly change user role, eligibility, candidate status or job record. Assessment output is previewed and a separate admin action saves it. Interview evaluation is stored for review and score analytics; applicant status is not automatically modified by the LLM.

No shell/tool execution or model-provided SQL path was found. Model fields are not used as application instructions. The configured interview base URL comes from server environment, not request payload; only trusted operators should control it.

## Output validation risks

Interview JSON parser requires object; question length is bounded and evaluation score is integer-coerced/clamped. Other fields receive type/default/length cleanup, but no strict Pydantic schema; arbitrary coverage values are accepted, truthy strings can become true booleans, confidence is not calibrated, and evidence quotations are not verified against answer. Assessment validates more fields but does not solve/verify answers independently. Provider error detail may include response body or network exception text in client-facing errors.

## Policy boundary

`AGENTS.md` prohibits inference of emotion, dishonesty, confidence, gaze, posture, disability, intent, or cheating from video/audio/page visibility. Interview prompts follow this restriction; browser tab and camera events are logged context only. Video review is human-only. No affect/biometric classifier was found. Do not treat an event as proof of misconduct.

Static audit only; no secrets, candidate records, answers, recordings, or provider calls accessed. References: `interview_service.py`, `assessment_service.py`, `interview_api.py`, `assessment_api.py`, `interview_models.py`, `AGENTS.md`.
