# Stage 2 — CSV export security remediation

**Status:** Formula-leading text is escaped in every CSV export found in the backend. Synthetic endpoint and regression tests passed. Import behavior in spreadsheet applications remains unverified.

## Export inventory and data fields

Source inspection found two CSV export endpoints, both in `backend/app/assessment_api.py`:

| Endpoint | Authorization | Exported fields that can contain user/admin-controlled text |
|---|---|---|
| `GET /api/assessments/reports/attempts.csv?exam_id=...` | Admin | Student name, email, register number. Status is also treated as text defensively. Other columns are timestamp/numeric or generated pass/fail labels. |
| `GET /api/assessments/reports/my-attempts.csv` | Signed-in user, own attempts | Assessment title (admin-authored). Status is also treated as text defensively. Other columns are timestamp/numeric. |

No other backend or frontend CSV writer/export endpoint was found. ATS report downloads are PDF/DOCX and were left unchanged.

## Implementation

`backend/app/assessment_api.py` now applies `_safe_csv_cell` to all values written by both exports. Text beginning with `=`, `+`, `-`, `@`, tab, carriage return or line feed receives a leading apostrophe. The helper also detects a formula marker after leading whitespace/control characters and prefixes the original value. This keeps the remaining source text intact while making the spreadsheet text marker the first cell character. Non-string numeric values, ordinary strings, empty strings, Unicode, CSV headings, column order, filenames and route contracts are preserved.

## Test evidence and isolation

`backend/tests/test_assessment_csv_security.py` adds synthetic HTTP tests for the cell helper and both actual export routes. It covers all specified formula prefixes, leading whitespace/control bypasses, ordinary text, empty fields, numeric cells, Unicode, candidate profile fields, admin-authored assessment title, and existing header/column structure.

Passed in a disposable copy of `backend/`:

- `tests.test_assessment_csv_security`: 3 tests.
- `tests.test_assessment_module`: 8 tests.

The two export requests ran through FastAPI `TestClient`, with their DB dependency overridden by in-memory SQLite containing synthetic users, attempts and exams. App import initialized a separate SQLite database and upload directory only inside the disposable copy. The workspace database, uploads and secrets were excluded; the temporary tree was verified under the system temp directory and removed. The project's virtual environment lacks `httpx`; the host's already-installed HTTP test packages were copied to the temporary test tree only. No project dependency was installed or changed, and no real spreadsheet application, external service or real candidate data was used.

`git diff --check` completed with no whitespace errors (Git printed only line-ending conversion warnings for pre-existing modified files).

## Remaining risk and scope

The tests inspect parsed CSV cells and prove the application emits a leading apostrophe, but do not open the exports in Excel or LibreOffice. Spreadsheet import behavior can vary by application/version and import workflow; validate those clients in a disposable spreadsheet sandbox before claiming client-level formula execution is experimentally ruled out. This change does not address report size limits, retention or other security findings. No ATS scoring, authentication, OAuth, UI, dependency, unrelated export, commit, push or Stage 3 work was performed.
