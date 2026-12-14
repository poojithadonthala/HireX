# ATS scoring audit — Phase 5

## Implemented formula

Verified in `backend/app/services/scoring.py` (`WEIGHTS`, `analyze`, approx. lines 37–49 and 2725–3140):

`overall = round(clamp(0,100, required×0.40 + preferred×0.10 + job-description relevance×0.10 + experience×0.10 + projects×0.15 + certifications×0.05 + resume quality×0.05 + technical expression×0.05))`

Each component is nominally on a 0–100 scale. Weights sum to 100%. The weighted sum is clamped to [0,100], then Python `round()` returns an integer. Education is explicitly excluded.

| Component | Weight | Observed calculation / missing handling |
|---|---:|---|
| Required skills | 40% | Mean of evidence scores; related capabilities can yield `matched=True`. Empty required list passes the gate. |
| Preferred skills | 10% | Mean evidence score; empty list handled by helper. |
| Job-description relevance (`semantic_relevance`) | 10% | Important-token overlap 45% plus literal configured-skill overlap 55%; no embedding model. |
| Experience | 10% | Sentence/action/technical/result heuristic; reads experience and projects. |
| Projects | 15% | Per-project action 30%, technical 55%, outcome 15%; averaged. |
| Certifications | 5% | Non-short lines in certification section, 20 each capped at 100. |
| Resume quality | 5% | Section presence 60%, length 40%; section presence includes education/certifications irrespective of role. |
| Technical expression | 5% | Lexical action/method/technical/purpose/result features. |
| Education | 0% | Separate eligibility only. |

## Normalization and qualification

Normalization lowercases, normalizes whitespace/dashes, and applies selected aliases. Boundary-aware matching has special cases such as C versus C++/C#. Evidence fields distinguish exact and related records, but the qualification gate consumes `matched`, including related matches. Required and preferred lists are deduplicated separately, so overlap can count in both components. Negation, recency, proficiency, authorship, and truth of claims are not validated. Short evidence lines may be missed by sentence-length filtering.

Qualification is `total_score >= effective_minimum` AND all required skills have `matched=True`; with no required skills, the evidence gate is true. Education is not part of that condition. The API's application stage uses score alone, unlike qualification.

`minimum_score = int(getattr(job, 'minimum_score', 60) or 60)` means a configured zero becomes 60. Safe synthetic direct-file probe: configured threshold 0, empty requirements, short synthetic resume → score 0, reported threshold 60, NOT QUALIFIED. Another synthetic probe: CNN/deep-learning wording for required TensorFlow → `matched=True`, `exact_match=False`, “Related Match”, evidence 60; score 44 and NOT QUALIFIED overall, so it did not clear numeric threshold.

## Mathematical and model findings

- Declared weights total 100%; final clamp limits result to [0,100].
- Experience reads project content while projects are separately weighted, overlapping project contribution.
- Final rounding is integer Python `round`; persisted score, charts and PDF formatting use that stored value.
- This is a deterministic lexical and heuristic rules engine. No trained model, embeddings, calibration dataset, precision/recall benchmark, or fairness validation was found. `semantic_relevance` is a field name, not evidence of semantic-model inference.

Evidence: `scoring.py:37–49, 56–110, 1665–1747, 1793–1864, 1870–2075, 2096–2227, 2725–3140`; `main.py:265–273`. No real resumes or external calls were used.
