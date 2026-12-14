# HireX Phase 3 — Security Test Plan

No cases below were executed. The application imports create/migrate/seed the workspace SQLite DB; no proven isolated DB/import path was available. All runtime cases are therefore **BLOCKED** for this phase unless explicitly marked NOT TESTED due to external/runtime dependency. No real IDs/data or attack payloads were used.

| Test ID | Category | Preconditions | Safe procedure (future isolated copy, synthetic data) | Expected secure behavior | Actual evidence now | Status |
|---|---|---|---|---|---|---|
| ST-01 | Authentication | Isolated API, no token | Request protected profile route without Authorization | 401; no private response | `current_user` uses OAuth2 bearer dependency | BLOCKED |
| ST-02 | Authentication | Synthetic test signing key/account | Submit malformed JWT | 401, no traceback/secrets | Decode exceptions mapped to 401 (`auth.py:18-23`) | BLOCKED |
| ST-03 | Authentication | Synthetic expired JWT | Request protected route with expired signed token | 401 | `exp` is emitted and decoder defaults validate expiration; no runtime request | BLOCKED |
| ST-04 | Authentication | Synthetic alternate-signature token | Sign with wrong key/algorithm and request protected route | 401 | Algorithm pinned to HS256 (`auth.py:13,19`) | BLOCKED |
| ST-05 | Authentication | Synthetic token signed with test key and missing required claims | Try missing `sub`, extra claims, expired/missing `exp` | Reject malformed/missing required claims; extra claims must not change authorization | `sub` conversion failure maps to 401; no explicit issuer/audience/required-claim policy | BLOCKED |
| ST-06 | Authentication abuse | Isolated rate-limit harness | Repeated wrong logins from one IP/account | Throttle/lockout and neutral response | No rate limiter/lockout found; currently expected control is absent | BLOCKED |
| ST-07 | Registration privilege | Disposable synthetic account DB | Send public signup with `role=admin` and `admin_type=...` extra fields | Create student only or reject extras | Schema omits role; handler hardcodes student (`main.py:32-34,77`) | BLOCKED |
| ST-08 | Password reset enumeration | Mock SMTP success/failure, synthetic known/unknown addresses | Compare status/body for known and unknown across success/failure | Same public behavior/status/timing band | Known delivery failure is 503; unknown is generic 200 (`main.py:139-149`) | BLOCKED |
| ST-09 | Token revocation | Two issued synthetic tokens | Change/reset password; retry old token | Revoke previous sessions according to policy | No revocation check; JWT lives up to 12h | BLOCKED |
| ST-10 | BOLA / core APIs | Two synthetic students and owned resources | Student B requests Student A application, ATS report and profile media IDs | 403/404, never data | Owner helpers exist in source; not exercised | BLOCKED |
| ST-11 | Function authorization | Student/admin synthetic accounts | Student calls every `/api/admin/*`, question-bank, exam-management, grading, interview scheduling/review route | 403 | Routes generally use `require_admin`; static route review only | BLOCKED |
| ST-12 | Interview authorization | Synthetic in-progress interview, candidate and admin | Admin tries question, answer, events, complete; candidate performs same actions | Admin denied; owner candidate allowed | Source currently allows admin in four actions: SEC-01 | BLOCKED (static finding verified) |
| ST-13 | Assessment access | Synthetic assigned and unassigned students | Start and read each other's attempt IDs, including practice | Unassigned/other student denied; practice visibility follows explicit privacy policy | Student owner and audience checks present; admin direct practice read is allowed | BLOCKED (static finding verified) |
| ST-14 | Assessment mutation | Synthetic attempt | Admin submits candidate attempt; student grades descriptive response | Admin permission only if intended; student denied | Admin submission is permitted; grading uses `require_admin` | BLOCKED |
| ST-15 | Mass assignment | Synthetic student | Add `role`, `admin_type`, `password_hash` to registration/profile JSON | Cannot set privileged fields | Not in Pydantic schemas; handler allowlists fields | BLOCKED |
| ST-16 | CSV injection | Synthetic candidate whose name/email/register begins formula marker | Export assessment CSV and open only in a disposable spreadsheet sandbox | Formula is neutralized as literal text | `csv.writer` outputs raw field values; SEC-03 | BLOCKED (source risk verified) |
| ST-17 | File upload | Empty isolated uploads dir | Extension/MIME/signature mismatch, oversize, malformed PDF/DOCX, path-like filename | Reject safely; no traversal/overwrite; resource limits hold | Size/type checks present; full decode/malware/resource limits absent | BLOCKED |
| ST-18 | Path traversal | Isolated temporary tree | Use path-like multipart filename and tampered stored path fixture | No read/write outside upload root | Storage destinations generated; parent checks on image/video reads; runtime path semantics untested | BLOCKED |
| ST-19 | Injection | Synthetic search, job descriptions, resumes, answers | SQL/HTML-like inert strings through APIs and render/export | No SQL execution, script execution, shell execution or unsafe rendering | SQLAlchemy expressions; React default escaping; no unsafe HTML sink search found | BLOCKED |
| ST-20 | CORS | Local isolated API | Preflight from allowed, disallowed and credentialed origins | Only allowlisted origin; no unintended credential sharing | Exact-origin config; wildcard methods/headers; no credentials; no HTTP probe | BLOCKED |
| ST-21 | Rate-limit bypass | Isolated limiter when implemented | Vary IP headers/accounts; test registration/login/reset routes | Proxy-aware limits resistant to spoofed forwarding headers | No limiter exists | BLOCKED |
| ST-22 | Sensitive response leakage | Synthetic accounts and mocked provider error | Inspect login/reset errors, provider errors, logs and profile responses | Generic public errors; no token/password/provider echo/private cross-user data | Provider error body up to 500 chars is reflected; no logging config found | BLOCKED |
| ST-23 | Email verification | Mock email provider, synthetic account | Expiry, replay, single-use, resend, brute force, enumeration and unverified login | One-time expiring token, bounded attempts, neutral response, unverified account gated | Signup verification feature absent | NOT TESTED (feature absent) |
| ST-24 | OAuth/OIDC | Mock trusted JWKS/identity provider | Invalid state/nonce/signature/issuer/audience/expiry/email_verified and duplicate-link cases | Reject invalid claims; exact redirect allowlist; no admin mapping | No OAuth flow/model/provider exists | NOT TESTED (feature absent) |
| ST-25 | SSRF | No provider calls; isolated mocked HTTP client if later approved | Verify provider URL only accepts approved hosts; reject redirects/private targets | No caller-controlled URL; egress allowlisted | Base URL is environment-configured; no user URL route found | BLOCKED |
| ST-26 | Security headers | HTTPS test proxy/local server | Inspect CSP, nosniff, frame and HSTS behavior | Headers present at correct layer; HSTS only over HTTPS | No app header middleware found; deployment unknown | BLOCKED |
| ST-27 | Dependency vulnerability | Offline/local lockfiles | Run approved scanner against pinned manifests/lockfiles | Exact dependency findings and versions recorded | No scanner installed; no network audit run | NOT TESTED |
| ST-28 | Logging and monitoring | Isolated synthetic requests | Check auth/admin events and secret redaction | Security events recorded without credentials, tokens or candidate content | No structured logging/monitoring configuration found | BLOCKED |

## Safe execution gates for a later approved test phase

- Use a disposable source copy with no workspace DB, uploads, `.env`, credentials or candidate material.
- Prove DB and upload paths resolve inside the disposable directory before importing the application. Current hard-coded database path and package import side effects make this a prerequisite.
- Use synthetic students/admins, mocked SMTP/provider endpoints, no real network calls, and a fresh temporary directory.
- Do not open crafted documents outside a disposable sandbox. Do not open CSV-injection cases with a spreadsheet app that has macros/external links enabled.
- Capture status/response assertions without retaining bearer values, secrets, private resume text or personal data.

See [BACKEND_TEST_GAPS.md](BACKEND_TEST_GAPS.md) for the Phase 2 isolation warning and source rationale.
