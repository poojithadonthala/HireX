# ATS eligibility, education, experience and certifications audit — Phase 5

## Education

`extract_percentage`, `extract_degree_result`, and `education_eligibility` (`scoring.py:2243–2418`) use regexes and fixed rules. Available 10th, 12th/intermediate and degree percentages/CGPA are compared with a fixed threshold of 60. If a CGPA denominator is absent, the code assumes a 4.0 scale when the value is at most 4 and 10.0 otherwise. Missing levels are ignored; no comparable values means Not Available/null; any available value below 60 means Not Qualified; all available values at/above 60 means Qualified. No branch/stream restrictions are applied.

Education is excluded from the overall ATS score and qualification condition. Ambiguous scales, multiple/conflicting values, and percentages in unrelated contexts may be misread; credentials are not verified.

## Experience

`experience_score` (`:1870–1939`) scores sentence/action/technical/result signals and reads both experience and project sections. It does not extract or validate employment dates, duration, current employment, overlap, internship status, or claimed years. Project text can contribute both here and to the separate projects component.

## Certifications

`certifications_score` (`:2009–2030`) counts non-short certification-section lines at 20 points each, capped at 100. Issuer/date/relevance/duplicates/expiration/authenticity are not parsed or checked.

## Technical expression

`technical_expression_analysis` (`:2096–2227`) scores lexical sentence traits: action verb, method, technical terms, purpose and measurable result. It is a heuristic proxy, not a correctness, communication, or claim-verification model. Returned analysis is limited while score calculation uses the sentences it processes.

## Frontend and limits

Frontend normalization maps stored `education_eligibility` to education analysis; no independent frontend eligibility threshold calculation was found in the reviewed path. Runtime rendering was not exercised. No real records were used.

Evidence: `backend/app/services/scoring.py:1870–1939, 2009–2030, 2096–2227, 2243–2418, 2725–3140`.
