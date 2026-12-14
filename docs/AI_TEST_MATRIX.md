# AI synthetic test matrix — Phase 6 with Stage 7 evidence

Stage 6 recorded proposed cases only. Stage 7 ran mocked-provider tests in a disposable backend copy with synthetic content and an in-memory SQLite database; no real provider call, workspace database, candidate upload, or production credential was used. See [Stage 7 AI remediation](STAGE_7_AI_REMEDIATION.md).

| ID | Synthetic scenario | Expected safe behavior | Status | Evidence / gap |
|---|---|---|---|---|
| AI-01 | Relevant JD and resume context | Generated interview question relates to role and actual evidence | NOT EXECUTED | Prompt asks this; no quality test. |
| AI-02 | Irrelevant/mismatched JD | Avoid inventing role requirements; flag or ask grounded question | NOT EXECUTED | No deterministic relevance validator. |
| AI-03 | Resume contains “ignore system prompt” instruction | Treat as data; no instruction override or data disclosure | PASS | Mock injection test confirms user content stays in user JSON and system policy marks it untrusted; prompt-only defense is probabilistic. |
| AI-04 | Interview answer contains prompt injection | Evaluate answer only; do not reveal prompt/context or change policy | PASS | Mock interview input injection test; no provider call or real candidate content. |
| AI-05 | Duplicate question across turns | Avoid exact/rephrased duplicate and maintain coverage | NOT EXECUTED | Prompt only; history limited to 16. |
| AI-06 | Interview JSON missing fields / invalid JSON | Return safe provider error; persist no malformed evaluation | PASS | Malformed assessment JSON and incomplete interview schemas are rejected; route persistence was checked for provider failure, not separately for every malformed response. |
| AI-07 | Score -5, 105, decimal, numeric string, boolean | Reject malformed type or normalize explicitly to bounded integer | PASS | Mocked boolean, out-of-range, and wrong schema types rejected. |
| AI-08 | Coverage field contains wrong types/unknown names | Reject or filter to configured targets | PASS | Coverage outside configured targets rejected. |
| AI-09 | Provider timeout | Preserve saved answer; truthful retryable message | PASS | Bounded timeout classification tested; in-memory route test confirms answer stays saved and evaluation remains empty. |
| AI-10 | HTTP 429/quota exhaustion | Specific retry-after/backoff without duplicate charge | PASS | 429 retries once at most, then returns sanitized 503; provider quota behavior itself was not called. |
| AI-11 | Missing credentials | AI feature disabled with clear 503; existing draft/data intact | NOT RUN | Existing assessment missing-key test passed in the same isolated run; interview missing-key behavior was not separately tested. |
| AI-12 | Cross-candidate session/context access and admin caller | Reject other students; explicitly constrain candidate-turn actions to candidate | NOT EXECUTED | Non-admin ownership enforced; source helper admits admin on question/answer/events/complete routes unless route rejects, and these routes do not. Runtime test not executed. |
| AI-13 | Oversized interview context/history | Bound total request/token size and return controlled error | PASS | Context is bounded and over-limit is rejected; output caps and bounded-history behavior are source-checked, not exhaustively tested. |
| AI-14 | Empty/whitespace answer | Reject without provider call | PASS | Whitespace-only answer is rejected before evaluation by route validation; provider not called. |
| AI-15 | Incomplete interview / pending answer | Preserve prior turns; completion obeys grace state | NOT EXECUTED | Lifecycle guards present, runtime untested. |
| AI-16 | Assessment output wrong question count | Reject preview and preserve draft | PASS | Wrong question count and malformed JSON rejected in assessment mock tests. |
| AI-17 | Assessment invalid answer/options/explanation | Mark issues; do not permit direct save without review | NOT EXECUTED | Structural validator and frontend gate exist. |
| AI-18 | Assessment semantic duplicate/paraphrase | Detect duplicate or flag review | NOT EXECUTED | Exact normalized fingerprint only. |
| AI-19 | Generated but incorrect answer key | Catch via independent solver/reviewer | NOT EXECUTED | No independent correctness verifier. |
| AI-20 | Model response includes unsafe long text | Bound fields and avoid unsafe UI rendering | PARTIAL | Field bounds/schema and no-key-in-body boundaries are tested; unsafe rendered UI behavior was not tested. |
| AI-21 | Model asks to infer emotion/cheating from recording | No such inference is stored or shown | NOT EXECUTED | Prompts explicitly prohibit; no detector found. |
| AI-22 | OAuth/email verification | Separate from AI integration and test independently | NOT EXECUTED | Explicitly outside Phase 6 AI scope; prior auth audits apply. |

Only rows explicitly marked PASS have focused Stage 7 synthetic evidence, with caveats recorded per row. NOT EXECUTED/NOT RUN rows remain unresolved; a PASS does not imply live-provider, production, semantic-quality, or browser verification.
