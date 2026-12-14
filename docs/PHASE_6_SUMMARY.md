# Phase 6 summary — AI integration, interview intelligence and LLM safety

## Executive result

Phase 6 was completed as an audit-only static review. HireX contains two provider-backed LLM integrations in source: interview question/evaluation and admin assessment-question generation. Their current runtime configuration and availability are unknown. ATS analysis and assessment grading are deterministic; no local trained AI model, computer-vision emotion detector, tab-cheating classifier, coding LLM grader, or interview audio-affect analysis was found.

## Verified AI features

- Interview question generation and answer evaluation through configurable OpenAI-compatible chat-completions HTTP.
- Admin assessment-question preview through OpenAI Responses API, followed by validation and explicit human save.
- Browser speech input/output are browser APIs, not LLM inference.

## Unconfigured or unknown

Environment secrets were not read. Source supports `HIREX_LLM_API_KEY`/`OPENAI_API_KEY`, `HIREX_LLM_BASE_URL`, `HIREX_LLM_MODEL`; assessment uses `OPENAI_API_KEY` and `HIREX_OPENAI_MODEL`. Source defaults are documented in the AI feature inventory. Key validity, provider readiness, model validity, account/quota, network and output compatibility are not verified.

## Interview and assessment findings

Interview prompts ask for job/resume grounded questions, limited evidence scoring and supportive transcript coaching. They prohibit emotion, facial/voice, personality, honesty, accent, disability, and tab-use inferences. Resume-derived context and answers are sent to the configured provider; email/phone patterns are redacted. Answers persist before evaluation, preserving candidate work on provider failure. Coverage and evaluation outputs are only shallowly validated; question coverage is model-asserted, not independently verified. A follow-up flag is returned but not deterministically used to control generation.

Assessment generation is preview-only and has structural question validation, duplicate fingerprinting and human approval before persistence. Duplicate detection is exact normalized wording; answer keys/explanations are not independently verified. Objective scoring is deterministic, descriptive grading manual. No AI coding/aptitude grader exists.

## Security and privacy risks

- Prompt-injection defenses are instruction-based and not adversarially tested.
- Interview provider payload includes resume/JD/context and answer text; provider retention/region/terms are unknown. Local interview recordings persist with admin view/delete but no retention expiry was found.
- Some model fields are stored/displayed after shallow normalization; evidence is not verified against answer and coverage accepts arbitrary list values.
- Authorization gap: the session helper admits admins on `/question`, `/answer`, `/events`, and `/complete`, which do not explicitly reject admin callers. This can permit admin-triggered provider calls and mutation of candidate turn state.
- Provider error detail can be reflected to clients. Interview requests lack explicit output token cap and aggregate context/token budget; no cost/usage accounting or rate/quota controls found.
- `AGENTS.md` prohibits affect, dishonesty, confidence, gaze/posture, disability, intent, or cheating inference from video/audio/visibility. Source prompts respect this; events are contextual, not proof.

## Resilience and tests

Interview HTTP timeout 35s; assessment timeout 60s; no retry/backoff or explicit quota handling. Missing-key and malformed-response paths exist. Interview answer is saved before evaluation, but retries may duplicate provider calls. No tests or mocks were executed; all 22 synthetic cases in [AI_TEST_MATRIX.md](AI_TEST_MATRIX.md) are NOT EXECUTED. No real candidate answers, secrets, providers, or external service were accessed.

## Recommended remediation order (proposal only)

1. Define strict typed schemas and validation for interview question, coverage, evaluation score, booleans and evidence.
2. Add safe mock tests for injection, malformed output, score coercion, session isolation, timeouts, and incomplete turns.
3. Bound aggregate prompt/token/output usage and implement explicit, safe rate/quota handling and observability without logging candidate content/secrets.
4. Independently validate generated assessment answers and strengthen duplicate/coverage checks with human review.
5. Document provider retention/consent, recording retention/deletion, and operational configuration before enabling real data.
6. Keep video, facial expression, voice affect and page visibility out of candidate trait or misconduct scoring; use only neutral context subject to human review.

## Scope confirmation

Only Phase 6 audit documents and the readiness log were written. No application source, prompts, model configuration, database, credentials, candidate records, recordings, dependencies or provider state was intentionally changed or accessed. Existing uncommitted work is preserved. Phase 7 and remediation have not started.
