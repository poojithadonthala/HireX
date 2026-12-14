# ATS evidence and project intelligence audit — Phase 5

## Skills and evidence

Skill parsing uses hand-maintained aliases, delimiters, normalization, boundary-aware matching and technology/concept maps (`scoring.py:56–110, 951–1095`). Case differences normalize; selected aliases include Node.js/NodeJS, React/ReactJS, sklearn/scikit-learn and Power BI variants. This is not open-vocabulary extraction.

The scorer exposes exact/related fields and labels such as explicit practical evidence, explicit mention, related match and no explicit evidence. The qualification gate does not preserve that distinction: related records set `matched=True`. Synthetic CNN/deep-learning wording marked required TensorFlow as matched while exact match was false. Related mappings may therefore create technology-specific false positives.

Matching does not robustly interpret negation, aspirational/outdated claims, proficiency, ownership, or whether a tool appears only in contextual text. It does not verify authorship or hands-on use. Short explicit bullets may be missed because sentence evidence filters very short text. A repeated mention generally does not multiply a single skill record, but a skill present as both required and preferred may contribute in both categories.

## Project intelligence

Project extraction (`extract_projects`, approx. 1478–1597) uses line/heading/action heuristics and fixed lexicons to infer name, domain, languages, frameworks, tools, models, methods, concepts, implementation evidence and metrics. It is not a project-understanding model. Narrative formatting can confuse boundaries; nearby technology may be attributed to the wrong project; robust duplicate-project detection and evidence provenance were not established.

Action/technical/outcome signals contribute to project score. Numeric patterns can count as outcome signals without validating the result. Tool use, project authorship, implementation, and outcome claims are not independently verified.

| Evidence class | Implemented? | Limitation |
|---|---|---|
| Explicit exact mention | Yes, lexical | Alias/token evidence, not claim verification. |
| Demonstrated practical evidence | Partial | Section/action/technical heuristics; no independent verification. |
| Related evidence | Yes, rule-based | Can set `matched=True`, including at required-skill gate. |
| Mentioned evidence | Partial | A skills-section mention can score without project proof. |
| No evidence | Yes | Missing/unmatched record. |
| Negated, aspirational, or outdated evidence | No robust handling found | No dependable context/tense validation. |

Job-description relevance is token and literal skill overlap, not semantic embeddings. Minimum experience, nuanced education restrictions and contextual importance are not independently modeled as requirements.

Evidence: `scoring.py:56–110, 556–564, 863–1095, 1124–1202, 1209–1364, 1478–1597, 1665–1747`. Accuracy rates cannot be claimed; no candidate resumes, providers, or labeled dataset were used.
