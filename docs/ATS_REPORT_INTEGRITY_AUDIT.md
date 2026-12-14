# ATS report integrity audit — Phase 5

## Stored result and read paths

`POST /api/ats/analyze/{aid}` calculates and upserts a result for an application. ATS result GET, candidate details, student/admin displays, screening metrics, and exports read persisted score/detail; no separate scorer was found in these surfaces. Analytics aggregate persisted data. Application JSON includes live job title plus stored score/status.

## Findings

1. **Stale results after job edits — High.** Job edits change title, description, minimum and skill lists without invalidating/recalculating stored results. Until reanalysis, candidate detail and analytics can reflect old requirements.
2. **Mixed-version export — High.** Report overview uses live `application.job.title`, while score/status/threshold/details come from stored analysis. Stored `job_context` has title/minimum/skills but no full description/version/hash.
3. **Status/stage disagreement — High.** Status requires score plus required-skill evidence; stage uses score threshold only. A NOT QUALIFIED candidate can be advanced to “Aptitude Assessment”.
4. **Zero-threshold mismatch — Medium.** Scorer converts configured zero to 60; job API may still show zero.
5. **Truncated export detail — Medium.** `_ats_export_pages` caps skills, projects, experience, certifications and feedback and compacts text; it is a summary, not a complete representation of stored details.
6. **PDF overflow/encoding — Medium.** PDF is limited to four logical sections and labels pages “of 4”; when vertical space runs out, drawing stops silently. Latin-1 replacement loses unsupported Unicode.
7. **DOCX physical page count — Medium.** Four logical sections receive manual page breaks, but long content may flow onto extra pages; no rendered page count enforces a four-page maximum.
8. **Cross-section deduplication — Low/Medium.** Identical text is suppressed globally even if its meaning differs by section; an emptied list gets a generic placeholder.

## Surfaces

| Surface | Data source | Integrity note |
|---|---|---|
| Analysis response | New scorer output and persisted upsert | Single active formula. |
| Result GET / UI | Persisted ATSResult | Can become stale after job changes. |
| Analytics/charts | Persisted score/status/components | No separate recalculation found; can also be stale. |
| PDF/DOCX | Stored analysis with live identity/job labels | Mixed-version risk, compacted evidence and pagination limits. |

Report retrieval uses application ID and ownership helper. Static review did not find report identity fields supplied by the client; no cross-account runtime probe was run. Broader authorization findings are in prior audit docs.

Evidence: `backend/app/main.py:56, 205–217, 265–278, 332–380, 385–580`; `backend/app/services/scoring.py:3014–3129`; `frontend/src/App.jsx`. No database, candidate records, API/browser calls, or real exports were used.
