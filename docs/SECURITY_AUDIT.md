# HireX Phase 3 — Security, Authorization and OWASP Audit

**Scope and method:** static source review of the current backend, frontend, dependency manifests and Phase 1/2 documentation. No app import, HTTP request, database access, test, provider call, external attack, candidate record or upload was used. Findings are classified as verified from source, suspected risk, not found in inspected source, or blocked pending isolated runtime verification. Paths/line numbers are from the inspected working tree on 2026-12-13.

## Executive summary

No critical finding is established from source alone. One high-priority access-control issue is verified: admin users can invoke candidate interview actions in active sessions. A separate medium-priority issue allows direct admin lookup of practice assessment attempts even though the admin report query excludes practice exams. Other medium-priority verified risks include CSV formula injection in the assessment report, incomplete login/reset abuse controls, conditional reset-email account enumeration, JWTs remaining valid after password changes, and provider error-body disclosure. Runtime exploitability and deployment exposure were not probed.

The source includes meaningful protections: DB-backed authorization, ownership checks for most student records, student-only public signup, bcrypt password hashing, fixed HS256 verification, bounded upload reads, generated storage names, private recording/photo response caching, typed validation on most routes, and safe default React text rendering. These do not establish production security.

## Prioritized findings

| ID | Severity | State | Finding | Evidence |
|---|---|---|---|---|
| SEC-01 | HIGH | VERIFIED | Interview candidate actions lack a student-only role gate. `_session()` permits admins; `question`, `answer`, `events`, and `complete` only check session state/turn identity. Admin can therefore alter candidate-controlled interview state if they know a session ID. | `backend/app/interview_api.py:53-62,259-368`; `start`, `resume`, and recording upload explicitly reject admins at `232-255,370-376`. |
| SEC-02 | MEDIUM | VERIFIED | Admin assessment attempt listing filters out practice exams, but `GET /api/assessments/attempts/{attempt_id}` allows any admin to read any attempt and emits admin detail. This includes practice attempts, potentially exposing private self-practice answers/results contrary to the other list's explicit exclusion. | `backend/app/assessment_api.py:1044-1051` vs `1113-1118`; `_attempt_json` admin path at `assessment_api.py` response serializer. The practice attempts are stored as ordinary attempts with `is_practice=True` exam. |
| SEC-03 | MEDIUM | VERIFIED | Assessment CSV report writes candidate name/email/register number and exam-derived content with `csv.writer` but does not neutralize spreadsheet formula prefixes (`=`, `+`, `-`, `@`). Opening a crafted user-controlled value in spreadsheet software may execute a formula. | `backend/app/assessment_api.py:1172-1183`; those user profile fields are public-signup inputs in `main.py:32-34,59-77`. CSV quoting alone is not formula neutralization. |
| SEC-04 | MEDIUM | VERIFIED | Login and public registration have no rate limiter/lockout. Password reset only has a per-email resend cooldown and per-code attempt cap; no IP/global throttle is present. This leaves password guessing and account/OTP abuse controls incomplete. | `backend/app/main.py:59-87,131-164`; no rate-limit middleware/dependency/package discovered. |
| SEC-05 | MEDIUM | VERIFIED | Password reset can reveal whether an account exists when SMTP is configured: unknown email returns generic success; known email whose delivery fails returns HTTP 503. | `backend/app/main.py:139-149`. Missing SMTP configuration yields 503 before lookup for both. This is a conditional enumeration channel; timing was not measured. |
| SEC-06 | MEDIUM | VERIFIED | Password change/reset do not revoke existing bearer tokens. `current_user` loads the user but no token version/revocation state is checked; a previously issued JWT remains accepted until `exp` (12h) or account deletion. | `backend/app/auth.py:17-23`; `main.py:109-114,150-164`. No logout/revoke endpoint or token denylist found. |
| SEC-07 | MEDIUM | VERIFIED | Interview provider HTTP error body is copied into API error detail up to 500 characters. A configured provider may echo sensitive request/context or operational details; response is then returned to the candidate/client. | `backend/app/services/interview_service.py:43-45`; interview answer/question handlers call provider service. No provider was called. |
| SEC-08 | MEDIUM | VERIFIED | Bearer JWT is stored in browser `localStorage`; any same-origin script execution/XSS can read it. No current unsafe HTML sink was found in inspected React source, so this is an impact amplifier, not proof of XSS. | `frontend/src/App.jsx:37-49`; frontend uses bearer Authorization. Search found no `dangerouslySetInnerHTML`, `innerHTML`, or `document.write` in `frontend/src`. |
| SEC-09 | MEDIUM | VERIFIED | Resume parser accepts DOCX/PDF content from a bounded 8 MiB upload but no malware scan, decompression/page/object limits or parser sandbox are visible. A crafted document can impose CPU/memory pressure in parser libraries. No malicious file was executed. | `backend/app/main.py:240-264`; PDF/DOCX parsers run in-process. Assessment document extraction also runs parsers/converters in-process (`assessment_api.py:759-809`). |
| SEC-10 | LOW | VERIFIED | There is no explicit security-header middleware for CSP, `X-Content-Type-Options`, frame restrictions, or HSTS in backend source. HTTPS/reverse-proxy controls are unknown. | `backend/app/main.py:1-30`; no header middleware found. HSTS should be deployment/proxy configured only when HTTPS is guaranteed. |
| SEC-11 | LOW | VERIFIED | FastAPI docs/OpenAPI are not disabled or authenticated in source; schema disclosure is available by framework defaults if deployed as-is. This is information exposure, not a direct data-access bypass. | `backend/app/main.py:25`; no custom docs/OpenAPI URL or access dependency found. Runtime routing was not inspected. |
| SEC-12 | LOW | VERIFIED | The configurable interview provider base URL is concatenated with `/chat/completions` and passed to `urlopen` without an allowlist. It is environment configuration, not a request parameter; SSRF is not established for ordinary remote callers. Compromise/misconfiguration of deployment environment could redirect candidate context/API key. | `backend/app/services/interview_service.py:17-34`; no provider call made. |
| SEC-13 | LOW | VERIFIED | Public registration duplicate-email status is intentionally generic but still returns 409 for an existing email and proceeds otherwise; this is an account-existence oracle. Register-number duplicate also has a distinct 409 response. | `backend/app/main.py:61-80`; no timing measurement performed. |
| SEC-14 | LOW | VERIFIED | Uploads are stored locally; no malware scanning, retention purge, global quota or backup protection is implemented. Resume filename/path are generated, but replacing a resume deletes the prior file before DB commit; timestamp filenames can collide within a second. | `backend/app/main.py:240-264`; interview recording storage `interview_api.py:370-397`. Collision/rollback consequences are source-inferred, not reproduced. |
| SEC-15 | LOW | VERIFIED | CORS allows all methods and headers, but only configured exact origins, with credentials disabled. Defaults are local development origins. Deploying with an overly broad `HIREX_CORS_ORIGINS` would widen browser access; runtime headers not tested. | `backend/app/main.py:26-28`. |

## Authentication lifecycle

| Control | Source finding |
|---|---|
| Password storage | Passlib bcrypt hash/verify (`auth.py:13-16`); no plaintext response path found. Runtime hash behavior/compatibility not tested. |
| Registration | Public route always creates `role='student'`; ignores extra role values because Pydantic model does not declare role (`main.py:32-34,59-82`). Admin provisioning is local shell operation. Email syntax validation is not mailbox verification. |
| Login | Same generic wrong-email/password response; bcrypt check; no throttle, lockout or MFA (`main.py:83-87`). |
| JWT issuance | HS256; required `HIREX_SECRET`; 12-hour `exp`; includes `sub` and role claim (`auth.py:10-17`). |
| JWT validation | `python-jose` decode pins HS256 and validates signature/expiry under library defaults; DB user is reloaded. Role claim is not trusted for permissions, which use current DB role. Invalid/expired/malformed exceptions become 401 (`auth.py:18-25`). No runtime token cases were executed. |
| Unexpected claims | No explicit issuer/audience/required-claim allowlist. Extra claims are ignored; authorization derives from the database role. Missing `sub` is caught and returns 401. The issuer is this app's secret, so external token acceptance was not demonstrated. |
| Storage/exposure | Frontend stores bearer token in localStorage (`App.jsx:37,49`). No cookies are used. This makes any future same-origin script injection more consequential. |
| Logout/session invalidation | Client removes its local token only; server has no revocation/logout mechanism. Password change/reset does not invalidate other issued JWTs (SEC-06). |
| Reset | HMAC-protected six-digit code, 10-minute expiry, five attempts, 60-second per-email resend cooldown; SMTP-only delivery. No global/IP throttle; parallel issuance and concurrency behavior not tested (`main.py:115-164`). |
| Secrets | `HIREX_SECRET` required at import; providers and SMTP read environment variables. No secrets were printed/read. Secret rotation/entropy policy and deployment secret manager are not present in repository. |
| Admin creation | No public admin role selector; bootstrap command changes an existing account (`bootstrap_admin.py`). Command/operator security and database access are deployment concerns. |

## Authorization and ownership

The detailed per-endpoint matrix is in [AUTHORIZATION_MATRIX.md](AUTHORIZATION_MATRIX.md). Core ownership is generally checked for application, ATS result and report resources; assessment access is filtered through assignment/audience checks for students. Important exceptions are SEC-01 and SEC-02. Runtime BOLA probes were not run; no real or synthetic IDs were used.

## OWASP Top 10 / API security review

| Category | Result | Evidence and recommended control |
|---|---|---|
| A01 Broken Access Control | **Verified risks** | SEC-01 admin-to-candidate interview state mutation; SEC-02 admin-readable practice attempts. Most core owner checks and assessment assignment checks are present. Enforce role/resource policy per route and add HTTP-level negative tests. |
| A02 Cryptographic Failures | **No direct password-hash flaw found; risks remain** | Bcrypt and HS256 are used; secret strength/rotation and HTTPS deployment unknown. JWT in localStorage raises exposure impact (SEC-08). Require strong managed secrets, TLS, rotation and session revocation policy. |
| A03 Injection | **No SQL/command injection demonstrated** | Queries use SQLAlchemy expressions; `assessment_api.py` invokes fixed executables with argument arrays and server-created temp paths, no shell string. CSV formula injection is verified (SEC-03). Continue escaping/parameterization and neutralize spreadsheet formulas. |
| A04 Insecure Design | **Verified gaps** | No login rate limit, token revocation, email ownership verification, or documented data-retention enforcement; roles are coarse. Add abuse controls, lifecycle, least privilege and privacy policy. |
| A05 Security Misconfiguration | **Verified source gaps; deployment unknown** | Dev CORS defaults, wildcard methods/headers, docs enabled, no security-header middleware; no deployment files/HTTPS/reverse-proxy inspected. Set production origins, headers, trusted hosts/TLS and docs policy at deployment. |
| A06 Vulnerable/Outdated Components | **NOT TESTED** | Requirements are pinned in `backend/requirements.txt`; frontend package manifest uses `latest` for React/React DOM/Vite, while `package-lock.json` pins resolved versions. No vulnerability scanner was installed; no online advisory query/audit run. Do not infer clean status. |
| A07 Identification & Authentication Failures | **Verified gaps** | No rate limit, no signup verification, reset enumeration edge, no token invalidation, no MFA. Implement lifecycle and abuse controls; test invalid/expired/signature/password reset behavior in isolated environment. |
| A08 Software/Data Integrity Failures | **No direct exploit verified; controls incomplete** | No CI/provenance/signature workflow found. Upload parsers and provider outputs process untrusted data; generated content is validated selectively. Add supply-chain checks, parser isolation, schema validation and audit trails. |
| A09 Logging & Monitoring Failures | **Verified source gap** | No structured security/audit logging, auth event monitoring or alert controls found. Do not log secrets/answers; add privacy-conscious auth/admin audit events and abuse monitoring. |
| A10 SSRF | **No request-controlled SSRF endpoint found** | Interview provider URL comes from environment (`interview_service.py:21-34`), not user request. Protect deployment config/egress and allowlist provider URLs. No external request executed. |
| API1 BOLA | **Risk / runtime not tested** | Ownership checks exist for core and assessment resources, but admin role exceptions create unintended cross-purpose access (SEC-01/02). Add tests for every ID route. |
| API2 Broken Authentication | **Verified gaps** | SEC-04/05/06 and Phase 2 signup verification gap. |
| API3 Broken Object Property Level Authorization | **No mass-assignment role escalation found** | Profile schema excludes `role`, `password_hash`, and `admin_type`; registration hardcodes student. Check future schema additions. |
| API4 Unrestricted Resource Consumption | **Risk** | Uploads are bounded individually but resume/document parsers and provider work can consume CPU; many collections lack pagination (Phase 2). Add global request/body limits, quotas and timeouts. |
| API5 Broken Function Level Authorization | **Verified** | SEC-01 and SEC-02; other admin routes use `require_admin` per inspected decorators. |
| API6 Sensitive Business Flow Abuse | **Verified gaps** | Signup/login/reset lack comprehensive throttling; no abuse telemetry or CAPTCHA/device risk controls. |
| API7 SSRF | **No request-controlled case found** | See A10. |
| API8 Security Misconfiguration | **Verified source gaps** | See A05. |
| API9 Improper Inventory Management | **Partially verified** | No deployment inventory, checked-in OpenAPI snapshot, or automated dependency scan. Runtime route inventory is documented from source, not queried. |
| API10 Unsafe Consumption of APIs | **Risk** | Provider error details are reflected in responses (SEC-07); provider response shape checks exist but are incomplete in some fields. Validate and minimize external error output. |

## Input, output, file and privacy handling

- SQL: inspected API filters use SQLAlchemy expressions; no raw SQL interpolation from request values found. Startup migration SQL uses fixed column names; no user input enters those statements.
- HTML/XSS: React JSX escapes text by default; static search found no unsafe HTML sink. No browser test or dependency analysis was run. Avoid rendering provider/user HTML as raw markup.
- Command execution: assessment document conversion uses fixed `antiword`/`soffice` executable names, argument arrays, bounded timeouts, random temp directory, and no shell (`assessment_api.py:759-809`). Converter availability and archive/resource abuse are untested.
- Path traversal: profile/resume/recording paths use generated names and profile/recording readers check the parent directory. Resume filenames are display-only. No malicious path test was run. Symlink/TOCTOU and platform behavior remain unverified.
- Uploads: profile images check extension/MIME/signature prefix and 3 MB size; resumes allow PDF/DOCX and cap at 8 MB; interview video caps at 300 MB; assessment document import caps source size. No full file decode validation, malware scanning, parser isolation or global disk quota was found.
- Resume/job/interview content: interview service explicitly instructs the model to treat resume, job description and conversation as untrusted instructions; prompt also forbids affect/personality/cheating inference. Context is still transmitted to configured provider, so consent, data-processing terms and retention require operational controls.
- Candidate media/events: do not infer fear, shock, honesty, confidence, disability, gaze, posture or cheating from video/audio/page visibility. Existing events are contextual only; reviewer guidance should remain evidence-based and non-determinative.
- CSV: assessment report requires formula neutralization before spreadsheet opening (SEC-03). ATS PDF/DOCX exports were source-reviewed but not rendered or opened.
- Redirects: no user-controlled redirect endpoint or `window.location` assignment was found in inspected frontend/API paths.

## Email verification and Google OAuth — future security requirements

Not implemented; no provider was called. For a later authorized implementation:

1. Email proof must use high-entropy, single-use, hashed verification tokens, short expiry, atomic consumption, resend throttling plus IP/account abuse controls, neutral public responses, and a pending/unverified account state that cannot access protected workflows.
2. Use a vetted transactional mail provider/SMTP relay over TLS; protect credentials in a secret manager; never log OTP/token or include it in API responses; handle bounce/delivery failure without exposing account existence; test replay, expiry, race, brute force and resend behavior.
3. Google OAuth/OIDC must validate signature against trusted keys, `iss`, exact `aud`, `exp`, `nonce`, state (one-time and session-bound), exact redirect allowlist, and verified email claim. Use stable provider `sub` for identity; keep client secret server-side; safely resolve duplicates/linking; never map provider claims to Admin.
4. Reject identity linking based only on a matching unverified email. Require authenticated re-link confirmation or verified proof, maintain unique `(issuer, subject)` identity, define unlink/recovery, and test duplicate/race cases.

## Scope and evidence limitations

No test, build, runtime request, dependency vulnerability scan or live security scanner ran. No scanner executable was found for Bandit, Semgrep, pip-audit, Safety, Trivy or Gitleaks. Node and npm metadata was inspected only; no npm audit/network lookup was made. Do not treat absence of findings as a clean scan. Deployment CORS/TLS/headers, DB state, timing, provider behavior, package CVEs, browser behavior and file parser resilience remain unverified. See [SECURITY_TEST_PLAN.md](SECURITY_TEST_PLAN.md) for blocked cases and [SECURITY_REMEDIATION_BACKLOG.md](SECURITY_REMEDIATION_BACKLOG.md) for prioritized actions.
