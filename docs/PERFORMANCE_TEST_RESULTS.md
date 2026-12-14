# Performance test results — Phase 7

## Measurements actually performed

Only static file-size measurement was performed against the existing `frontend/dist/assets` directory. Method: PowerShell `Get-ChildItem` file metadata; no content parsing, build, network request or browser execution. Environment: Windows workspace; dataset/concurrency/iterations are not applicable to file-size stat. These are raw bytes on disk.

| Artifact | Bytes | Measurement |
|---|---:|---|
| `frontend/dist/assets/index-T--sVV_R.js` | 454,145 | file length |
| `frontend/dist/assets/index-COIztmUF.css` | 98,708 | file length |
| Total | 552,853 | sum of file lengths |

This does not represent compressed transfer size, current source build, browser parse/execute time, first contentful paint, or user-perceived performance. Existing dist snapshot timestamp was 2026-11-17.

## Not executed / blocked

| Test | Status | Reason |
|---|---|---|
| Frontend production build | NOT EXECUTED | Would regenerate tracked/untracked build output; audit brief did not require a build and existing uncommitted output is preserved. |
| Browser loading/performance profile | BLOCKED | Safe backend/API isolation from hard-coded valuable SQLite and uploads not established; no browser run requested/executed. |
| API latency/concurrency/load test | BLOCKED | Would hit application service and potentially initialize/mutate workspace DB; no disposable DB override exists in source. |
| Database query latency/EXPLAIN | BLOCKED | Requires opening the protected workspace DB or establishing safe disposable schema/app initialization. |
| Synthetic ATS processing benchmark | NOT EXECUTED | No isolated benchmark environment/harness established; no performance claims inferred from prior scorer probes. |
| PDF/DOCX generation benchmark | NOT EXECUTED | Would require importing app/report dependencies and synthetic persistence setup; no safe isolated DB harness established. |
| External AI latency/throughput | NOT EXECUTED | Provider calls expressly prohibited; no mock transport run. |
| CPU/memory profiling | NOT EXECUTED | No isolated runtime profile performed. |

No benchmark, stress test, app test, or build result should be inferred from the source audit or asset stat.
