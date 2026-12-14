# AI provider resilience audit — Phase 6

## Interview provider

- Key selection: `HIREX_LLM_API_KEY` then `OPENAI_API_KEY`; base URL `HIREX_LLM_BASE_URL` or `https://api.openai.com/v1`; model `HIREX_LLM_MODEL` or source default `gpt-4o-mini`.
- `provider_status()` reports key presence as `ai_ready` and model string. It does not validate key, endpoint reachability, model existence, or request compatibility.
- HTTP request timeout is 35 seconds. No retries/backoff, explicit rate-limit/quota classification, usage accounting, cost budget, or request token cap is present.
- The interview turn routes permit admins through the shared session helper without explicit rejection, so admin callers may trigger provider work; this intersects with missing per-user rate/cost controls.
- HTTP provider failures map to 502 and include up to 500 characters of provider response body. URL/timeout maps to 504; malformed/missing JSON fields map to 502. Non-HTTP `OSError` coverage is not explicit in interview handler.
- Candidate answer is committed before LLM evaluation. If evaluation fails, saved response remains; retry can repeat provider billing. Question generation claim lock expires at 45 seconds, request timeout at 35.

## Assessment provider

- Uses `OPENAI_API_KEY`, `HIREX_OPENAI_MODEL` or source default `gpt-4.1-mini`; OpenAI Responses API URL is fixed in code.
- Request timeout 60 seconds; output token limit capped at 12,000 and scaled by requested count; count 1–50.
- Missing key returns 503, network/timeout/OS errors map to 502, invalid response JSON/incomplete count map to 502. Provider HTTP status and quota classes are not handled separately; `URLError` message can be surfaced.
- No retries/backoff, explicit rate limit/quota handling, usage/cost accounting, or request idempotency/billing controls. Existing draft is preserved and generated results are preview-only before save.

## Common operational unknowns

Current environment configuration was not inspected. Model IDs were documented exactly as source defaults, not checked for current provider validity. SDK dependencies are not used for these calls; standard-library urllib is used. Provider status, billing, connectivity, model compatibility, logging/observability, and external retention are unknown. No provider call or network test was made.
