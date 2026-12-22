# AI feature inventory — Phase 6

## Scope and classification

Static inspection only. No environment secrets were read, no provider was called, and no candidate answers were accessed. “Provider-configurable” means code contains a key/config path; it does not establish current deployment readiness.

| Feature | Frontend / API entry | Service and provider path | Inputs / outputs / persistence | Access and status |
|---|---|---|---|---|
| Interview question generation | `frontend/src/InterviewModule.jsx`; `POST /api/interviews/{id}/question` | `services/interview_service.py:next_question` → stdlib `urllib` to `{HIREX_LLM_BASE_URL}/chat/completions`; key `HIREX_LLM_API_KEY` or `OPENAI_API_KEY`; model `HIREX_LLM_MODEL`, default `gpt-4o-mini` | Snapshot role/JD/skills/resume context, history and remaining time → question/competency/rationale/coverage; persisted as `InterviewTurn` | Non-admin candidate owner; route helper also admits admin and endpoint does not reject it. **PARTIALLY IMPLEMENTED** (provider configurable; live configuration unknown). |
| Interview answer evaluation | same; `POST /api/interviews/{id}/answer` | `evaluate_answer` → same chat-completions provider/model | Question, competency, clipped resume, answer → score/confidence/evidence/strengths/improvements/follow-up/human-review JSON; answer is committed before provider call; evaluation stored in turn JSON | Non-admin candidate owner; admin also passes route helper and is not explicitly rejected. **PARTIALLY IMPLEMENTED** (provider configurable; structured checks shallow; runtime unverified). |
| Follow-up interview question | next-question prompt and prior conversation | Same interview provider | Prompt asks natural follow-up; evaluation returns `follow_up_needed`/reason (shown to recruiters, not sent to the candidate), history is passed to generator | No explicit API branch that requires follow-up flag; generation chooses next turn. **PARTIALLY IMPLEMENTED**. |
| AI assessment question generation | `AssessmentModule.jsx`; admin `POST /api/assessments/questions/ai-generate` | `services/assessment_service.py:generate_ai_questions` → OpenAI `POST /v1/responses`; `OPENAI_API_KEY`; model `HIREX_OPENAI_MODEL`, default `gpt-4.1-mini` | Category/subject/topic/difficulty/type/count/marks and up to 100 existing prompts → JSON questions; validation issues returned; preview only until admin review/save | Admin only. **IMPLEMENTED BUT PROVIDER CONFIGURATION UNKNOWN**. |
| Assessment scoring | student submit route → `answers_equal` / result service | No LLM call | Objective questions deterministically checked and scored; descriptive items require manual admin grading | Owner/admin workflow. **IMPLEMENTED deterministic**. |
| Resume analysis / ATS | upload/analyze routes | `services/scoring.py`; no AI provider | Resume text/job → heuristic scores and evidence JSON stored | Owner/admin. **IMPLEMENTED deterministic; no LLM/ML model found**. |
| Communication assessment | interview transcript evaluation prompt | Same interview LLM evaluates answer relevance/structure; no distinct speech/emotion model | Text transcript only is scored; browser speech recognition/synthesis are browser APIs | **PARTIALLY IMPLEMENTED** as text feedback. No facial, emotion, confidence, accent or voice-affect scoring; prohibited in prompt. |
| Aptitude / coding AI grading | assessment UI/API | No such LLM grader found | Objective checking deterministic; descriptive grading manual | **PLANNED / NOT IMPLEMENTED** as AI grading. |
| Interview video/focus analysis | browser camera, recording, page and clipboard events | MediaPipe face and object detectors, run in the candidate's browser | Video local recording and events stored; labels cover leaving the page, copying, large pastes, camera ended, faces in view and a phone, book, laptop, TV or monitor in view | **IMPLEMENTED collection; detection counts faces and objects only, with no identity or emotion**. Do not interpret focus event as misconduct or video as emotion evidence. |
| Google OAuth / email verification | auth flows | Not AI features | Existing password reset is separate | **OUT OF AI SCOPE**; see prior auth audits. |

## Provider configuration observed in source

- Interview defaults to OpenAI API base URL but permits `HIREX_LLM_BASE_URL`; sends a chat-completions request with JSON-object response format and temperature 0.35. Model default is `gpt-4o-mini`.
- Assessment generation uses OpenAI Responses API directly; default model identifier is `gpt-4.1-mini`, JSON-object output, request token limit computed from count.
- Exact model availability/compatibility, currently configured values, provider account status, cost, privacy terms and production network behavior are unknown. No model validity is claimed.
- No local mock/provider integration was exercised. Feature statuses describe source implementation only.

## Source references

`frontend/src/InterviewModule.jsx`, `frontend/src/AssessmentModule.jsx`; `backend/app/interview_api.py`; `backend/app/services/interview_service.py`; `backend/app/assessment_api.py`; `backend/app/services/assessment_service.py`; `backend/app/services/scoring.py`; `backend/app/assessment_models.py`; `backend/app/interview_models.py`.
