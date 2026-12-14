# Phase 2 — Authentication and Account Security Audit

## Current findings

| ID | Classification / priority | Verified behavior and source |
|---|---|---|
| AU-01 | SECURITY RISK · HIGH | Registration uses `EmailStr` syntax validation only and immediately inserts an active `student`; no verification state, challenge table, verification link/OTP route or protected-login check exists (`main.py:32–36, 59–81`; `database.py:17–42`). A fabricated but syntactically valid address can register. |
| AU-02 | SECURITY RISK · HIGH | Login has no rate limiting, failure counter, account lockout, CAPTCHA/adaptive controls or audit event (`main.py:83–87`). No 429 behavior was found. |
| AU-03 | SECURITY RISK · MEDIUM | Invalid login response text is the same for unknown email and bad password (positive), but unknown email skips bcrypt verification while known email verifies it, leaving a possible timing side channel (`main.py:84–87`). No timing test was run. |
| AU-04 | VERIFIED / PARTIAL | Passwords use Passlib `CryptContext(schemes=['bcrypt'])`, with no app-configured rounds/parameters; `Registration` and reset/change request require length ≥8 and at most 128 for new password. There is no composition/compromised-password policy (`auth.py:13–16`, `main.py:32,46–48`). |
| AU-05 | VERIFIED / PARTIAL | JWT uses HS256 with `HIREX_SECRET` required at import and 12-hour expiration; `current_user` decodes allowed algorithm and loads subject user (`auth.py:10–25`). No issuer/audience, token ID, rotation/version, revocation store, or refresh token appears. |
| AU-06 | SECURITY RISK · MEDIUM | Logout only removes token in browser localStorage; no server logout/revocation route. Password change/reset does not revoke other active 12-hour bearer tokens. Stolen token can remain valid until expiry/user removal (`App.jsx` sign-out handlers; `auth.py:17–25`; `main.py:109–163`). |
| AU-07 | VERIFIED / STRENGTH | Public signup hardcodes `role='student'`; role is not accepted by `Registration`; tests include an ignored extra role case. Admin/professor/recruiter is provisioned via shell command (`main.py:77`, `bootstrap_admin.py`). |
| AU-08 | PARTIALLY VERIFIED | Admin authorization checks DB-loaded role, not JWT role claim, which means current privilege reflects DB role on subsequent requests. `admin_type` is informational. Candidate/application/assessment ownership checks exist, with interview turn-role gap separately flagged in `API_AUDIT.md`. |
| AU-09 | SECURITY RISK · MEDIUM | Password-reset request uses generic success for known/unknown addresses on success and 60-second per-email cooldown; code is six digits, HMAC-SHA256 under same `HIREX_SECRET`, expiry 10 minutes, attempts max 5 (`main.py:115–163`). No global/IP rate limit. SMTP failure response occurs only for known users and is 503, while unknown users receive generic success, leaking account existence during configured-mail outage (`main.py:139–149`). |
| AU-10 | BUG / SECURITY RISK · MEDIUM | Password reset codes have no unique email constraint; concurrent request calls can race through cooldown and create multiple active code rows. Confirm reads `.first()` with no explicit ordering (`database.py:55–62`, `main.py:135–161`). No concurrency test ran. |
| AU-11 | VERIFIED | Reset code comparison uses `hmac.compare_digest`; code stored as HMAC digest rather than plaintext; failed attempts increment; expired/locked row is deleted when confirm is attempted (`main.py:115–116, 151–163`). No scheduled cleanup. |
| AU-12 | SECURITY RISK · HIGH for real identity requirement | No account `email_verified`/`is_verified` field, email verification endpoint, sign-in gate, provider identity or verification audit record. Password reset email is not signup verification and only exists when SMTP configured. |
| AU-13 | NOT IMPLEMENTED | Google OAuth / OpenID Connect: no authorize/callback route, OAuth state/nonce handling, provider discovery/JWKS validation, issuer/audience checks, Google subject field, account-linking flow, client config or dependency discovered. |
| AU-14 | SECURITY RISK · MEDIUM | Bearer token is stored in `localStorage` by frontend; no HTTP-only cookie/session or CSP configuration found. This increases impact if a same-origin XSS issue is introduced; no active XSS was confirmed in this audit. |
| AU-15 | VERIFIED | No credentials or provider keys are hard-coded in the reviewed auth service; secret values are read from environment. Secret entropy/rotation and deployment secret-store operation remain UNKNOWN. |

## Verified authentication flow today

1. `POST /api/auth/register` accepts a Pydantic-valid email/password and profile fields, normalizes email, checks existing email/register number, hashes password and writes a student account. A bearer token is immediately issued; there is no mailbox challenge.
2. `POST /api/auth/login` casefolds email, queries user, verifies bcrypt hash, returns bearer JWT with 12-hour expiry.
3. Protected routes validate JWT then re-read account by `sub`. Admin routes check DB role. Most resource routes add application/attempt/session ownership checks.
4. In-browser logout deletes localStorage token only. There is no server invalidation endpoint.
5. Current-password change and email OTP reset update password hash. Existing issued JWTs remain usable until expiry so long as account remains.

## Mandatory product requirements assessment — real mailbox verification

| Requirement | Existing support | Classification |
|---|---|---|
| Syntax validation | `EmailStr` on registration/login/reset | VERIFIED, syntax only |
| Deliver signup verification link/OTP | None; SMTP only used for reset | NOT IMPLEMENTED |
| Verify user proves mailbox ownership before active login | No verification flag/route/gate | NOT IMPLEMENTED · HIGH |
| Single-use, expiring verification token | No signup token model/route | NOT IMPLEMENTED |
| Brute-force/replay/request abuse protection | Reset attempt limit/cooldown only; no signup verification or IP limit | NOT IMPLEMENTED for verification; reset partial |
| Avoid email existence leakage | Registration returns conflict for duplicate and login body generic; reset SMTP failure path can reveal known account | PARTIALLY IMPLEMENTED |
| Never log token/password | No app logger found; no evidence of current token logging; operational log policy unknown | PARTIALLY VERIFIED |
| Delivery failure reported honestly | Reset path returns 503 if SMTP missing/fails; no signup delivery capability | VERIFIED for reset only |
| Do not activate unverified account | No verified state; signup activates immediately | NOT IMPLEMENTED |

### Email provider readiness

Current email delivery is generic SMTP using Python standard library `smtplib`; it is a protocol client rather than a selected delivery vendor. Required environment configuration is `HIREX_SMTP_HOST`, `HIREX_SMTP_PORT`, `HIREX_SMTP_USER`, `HIREX_SMTP_PASSWORD`, and `HIREX_SMTP_FROM`; STARTTLS is on by default unless SSL is selected. Socket timeout is 12 seconds.

Missing for verified registration: template/link generation, single-use verification-token persistence, token confirmation route, expiry and abuse controls, account activation state, resend/error policy, delivery metrics, provider retry/backoff and integration tests. Provider evaluation should compare project-approved transactional-email options (existing SMTP relay versus an authenticated HTTPS email API) for deliverability, domain authentication, suppression/bounce events, retry/idempotency, data region, retention, cost, secrets handling and local test support. **No provider is selected or configured in this audit.**

## Mandatory product requirements assessment — Google OAuth

Current readiness is low: JWT signing support exists for HireX sessions, but provider identity verification and account linking do not. The database has no `(provider, subject)` identity record. Do not trust a frontend-supplied email to establish identity.

Required future checks before implementation: validate provider signature against trusted keys; issuer, audience/client ID, expiry and nonce; use provider subject as stable identity; protect authorization flow with one-time state and exact allowlisted redirect URIs; keep client secret server-side; link only after a safe verified-identity/account-ownership flow; prevent OAuth input from assigning `admin`; define duplicate identity/email handling and token storage/revocation. Current code has none of these OAuth flow protections because no OAuth flow exists. No Google credentials or provider config were found.

## Proposed authentication acceptance matrix (not executed)

| Proposed case | Current implementation expectation/status | Classification |
|---|---|---|
| Valid syntax email; successful signup verification | No signup verification; account currently activates immediately | NOT IMPLEMENTED |
| Invalid email syntax | Pydantic `EmailStr` should reject with 422 | Existing behavior source-verified; not runtime-tested |
| Existing registered email | Registration duplicate check/IntegrityError maps to 409; leaks that address is registered through status | Existing behavior; privacy concern |
| Unverified account login attempt | No verified state; no way to represent or reject | NOT IMPLEMENTED |
| Expired verification token | No signup token exists | NOT IMPLEMENTED |
| Reused verification token | No signup token exists | NOT IMPLEMENTED |
| Incorrect password-reset OTP | 400; increments `attempts`; max 5 per record | Existing source behavior; no test |
| Repeated OTP attempts | Fifth-failure lock behavior applies on later confirm; no IP/global request throttling | Partial; concurrency untested |
| Email delivery failure on signup | Signup delivery absent | NOT IMPLEMENTED |
| Email delivery failure on password reset | 503 for known user; generic success for unknown user (enumeration gap) | Existing behavior; no SMTP test |
| Google OAuth success | No route/provider config | NOT IMPLEMENTED |
| Invalid Google token | No OAuth token validation path | NOT IMPLEMENTED |
| Expired Google token | No OAuth path | NOT IMPLEMENTED |
| Incorrect OAuth audience | No OAuth path | NOT IMPLEMENTED |
| OAuth state mismatch | No OAuth path/state storage | NOT IMPLEMENTED |
| Duplicate identity linking | No provider identity model/link workflow | NOT IMPLEMENTED |
| OAuth registration attempts Admin | Public student signup is forced to student; no OAuth registration | Existing signup restriction source-verified; OAuth case NOT IMPLEMENTED |

## Clarification needed before implementation

Requirements identify email verification and Google OAuth as future product requirements, but no provider, callback domain/redirect URI, account-link policy, email sender/domain, delivery region, retention policy or recovery process was provided. These decisions are not required to document the current audit; they are blockers for safe implementation planning in a later approved phase.
