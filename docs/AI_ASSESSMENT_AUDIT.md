# AI and assessment audit — Phase 6

## AI-assisted generation

Admin frontend calls `/api/assessments/questions/ai-generate`. `generate_ai_questions` uses `OPENAI_API_KEY`, model from `HIREX_OPENAI_MODEL` (source default `gpt-4.1-mini`), OpenAI Responses endpoint and JSON-object mode. Input count 1–50; descriptive type is excluded. Results are preview-only (`saved:false`); frontend requires review and then calls question create. This is genuinely provider-backed when configured, but current provider state is unknown.

Output checks enforce JSON parse, question array count, per-question object normalization, question validation, duplicate fingerprint checks, and preview review state. Validation checks prompt length, type/difficulty, explanation, marks, choice option/key consistency, numeric/short-answer keys and descriptive rubric. It does not independently verify correctness of generated explanations/answer keys or semantic relevance; float coercions and malformed provider structures may still raise errors not normalized into a safe provider error.

Assessment question generation is the only AI assessment functionality found. There is no LLM aptitude answer scoring, coding execution/grading, or descriptive response AI grader in the reviewed routes. Objective scoring is deterministic; descriptive questions require a reference answer/rubric and admin manual grading. Document question extraction is parser/heuristic based, not AI.

## Limits and duplicate detection

Existing prompts supplied to provider are capped to first 100 active bank rows; route loads all active questions first. Duplicate check uses normalized exact fingerprint, including same generated batch. It cannot reliably detect paraphrase duplicates. No timeout retries/backoff or explicit provider rate/quota handling. Request timeout is 60 seconds and output tokens are bounded by `min(12000,count*450)`.

## Classification

| Capability | Classification | Evidence |
|---|---|---|
| Generate assessment question preview | IMPLEMENTED BUT PROVIDER CONFIGURATION UNKNOWN | Provider call and missing-key 503 path are in source. |
| Validate preview | IMPLEMENTED deterministic | `validate_question` and duplicate check. |
| Save generated questions | IMPLEMENTED after admin action | Separate create route; not automatic. |
| Objective scoring | IMPLEMENTED deterministic | `answers_equal`, server scoring. |
| Descriptive grading | IMPLEMENTED manual | Admin grade route. |
| AI aptitude/coding/communication assessment | PLANNED / NOT IMPLEMENTED | No LLM evaluation path found. |

References: `backend/app/services/assessment_service.py:38–127, 240–353`; `assessment_api.py:837–849, 539–591, 1090+`; `frontend/src/AssessmentModule.jsx:238–260, 316–318`.
