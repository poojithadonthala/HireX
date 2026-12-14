# AI prompt and context audit — Phase 6

## Interview question prompt

`services/interview_service.py:next_question` separates a trusted system prompt from serialized user JSON. System instructions explicitly call resume, job description and conversation untrusted, request concise spoken questions, coverage, grounded follow-ups, no invented candidate experience, and prohibit affect/personality/intent inference. User payload contains role, full job description, skills, coverage targets, up to 18,000 resume characters, selected stored ATS analysis, last 16 turns and remaining seconds.

Strengths: system/user role separation; explicit untrusted-data instruction; groundedness and non-repetition goals; duration context; output key requirements.

Risks/gaps: no prompt versioning; no input token budgeting or output token cap; history is count-limited but each answer may be up to 12,000 chars (up to 16 turns); instructions are not tested against hostile resume/JD/answer injections. Coverage is model-asserted, not validated against substantive evidence by deterministic logic. Prompt asks coverage target names exactly but server accepts arbitrary coverage list values.

## Interview evaluation prompt

`evaluate_answer` asks for score 0–100 or null, confidence, evidence, strengths, improvements, follow-up and human-review. It limits the rubric to answer correctness/relevance/reasoning/detail, accepts equivalent wording, requests supportive coaching, and excludes facial/voice, accent, demographic, emotion, silence/speed, honesty, tab-use and personality inference. Resume context is clipped to 4,000 chars, answer to 12,000; job context contains role, not full job description or explicit scoring rubric.

This is a useful policy prompt but it is not a technical guarantee. Model score calibration/consistency, evidence quotation fidelity, and fairness have not been validated. “confidence” is model-supplied and should not be confused with calibrated probability. Prompt does not explicitly require the score to be justified by each evidence item or separately define scoring bands.

## Assessment generation prompt

`assessment_service.py:generate_ai_questions` uses OpenAI Responses API `instructions` plus JSON input. It asks exact count and fields, unambiguous answer keys, explanations, difficulty, duplicate avoidance, arithmetic checks, no unsupported topics. Input includes up to 100 existing question prompts. Request count is 1–50; generated question prompt size/options/answer are later run through `validate_question`, duplicates fingerprinted against supplied existing list and same batch. Admin must preview and save explicitly.

Gaps: existing questions list is not scoped to selected subject/topic; near-duplicate detection is exact normalized fingerprint, not semantic; generated answer correctness is not independently solved/verified; no prompt version. User-controlled assessment topic/text is untrusted JSON, but injection-specific defense/testing is absent.

## Shared context controls

Resume email and phone-like strings are redacted when interview context snapshot is built. Candidate name and direct account identifiers are not included in the LLM request constructed by service code. The resume text, job description, skills and interview transcript are sent to the configured provider. Interview context is stored as a snapshot; storage/retention controls are outside prompts and not established here.

No prompts were changed and no provider was called. References: `backend/app/services/interview_service.py:52–96`, `interview_api.py:_context`, `backend/app/services/assessment_service.py:240–353`.
