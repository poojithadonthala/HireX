# AI interview audit — Phase 6

## Lifecycle

1. Admin schedules a candidate application with resume; `_context` snapshots role/JD/required and preferred skills, resume analysis and resume text. Email and phone-like strings are redacted. Coverage targets come from configured skills and available ATS project/experience records.
2. Candidate may join within 15 minutes before/after scheduled time, must consent to video recording, and browser obtains camera/microphone stream. Recording is uploaded locally for recruiter review.
3. `/question` passes context/history/time to `next_question`; result is shallow-checked for question string length, then persisted as an interview turn. A generation claim reduces concurrent duplicate generation.
4. `/answer` saves the answer before evaluation. Provider failure therefore leaves response saved; a retry can reevaluate because no evaluation is stored yet. Evaluation is normalized and stored in JSON.
5. Follow-up generation is prompted from prior turns, while evaluator emits a follow-up flag/reason. There is no separate deterministic follow-up scheduler tied to that flag.
6. Candidate completes after answering or after short grace. Recruiter can review questions, answers, evaluations, coverage, visibility events, recording and notes.

## Quality and coverage

- Question prompt includes selected job and resume context and asks to cover listed skills/projects/internships/work. Coverage targets are derived heuristically from stored ATS details; coverage returned by model is not substantiated independently. Certifications are in resume analysis context but are not added as explicit coverage targets in `_context`.
- No question difficulty distribution or deterministic question duplicate check is present for interviews. The prompt asks not to repeat, but prior history is limited to 16 turns.
- Interview evaluation includes a bounded score and human-review flag, but uses a single model-generated per-answer score. No calibrated rubric or validated aggregation into an overall hiring score was found. Analytics aggregates answer scores from stored JSON.
- Feedback is constrained to transcript clarity/structure/relevance and should be supportive, but quality and bias remain unverified.
- Saved answers are immutable after first save; provider error does not erase answer. Retrying an unevaluated answer can cause another provider request.

## Timing and browser events

Duration is 10–120 minutes, with 0–10 minute grace. No new question is generated after target time; current unanswered response may be submitted during grace. These server checks support a graceful finish. Camera visibility is not validated by LLM; page-hidden/visible and camera-ended events are context only. Browser recording is uploaded to local storage and admin can stream/delete it. No emotion, fear, confidence, dishonesty, gaze, posture, tab-cheating or personality detector exists; prompts explicitly disallow these inferences, consistent with `AGENTS.md`.

## Authorization and persistence

Session ownership is checked for non-admin users. **Authorization gap:** `_session` permits any admin through without candidate ownership, and `/question`, `/answer`, `/events`, and `/complete` do not add explicit admin rejection. Thus an admin can invoke these candidate-turn endpoints for an in-progress session; `start` and `resume` do explicitly reject admins. Admin review/list/analytics and recording actions are separately role-gated. This is consistent with the prior Phase 3 finding and is relevant to AI spend and candidate-session integrity. Interview output and answer persist in `InterviewTurn`; session context and events persist separately. No real records or answers were inspected; access observations are static only.

## Source references and limitations

`backend/app/interview_api.py` schedule/start/resume/question/answer/events/complete/review; `backend/app/services/interview_service.py`; `backend/app/interview_models.py`; `frontend/src/InterviewModule.jsx`. No provider calls, runtime tests, candidate data, or camera session used.
