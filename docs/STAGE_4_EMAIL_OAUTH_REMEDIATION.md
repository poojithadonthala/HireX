# Stage 4 — Email verification and Google OAuth

**Date:** 2026-12-13
**Scope:** Authentication findings F-01/F-02 and roadmap items R-05/R-06. Existing Stage 1 authorization and Stage 2/3 work was preserved.

## Implemented

### Email ownership verification

- Public registration always creates a `student` with `email_verified=false`; it returns no bearer token. It sends a six-digit OTP through the existing SMTP transport.
- OTPs are stored as HMAC-SHA256 digests keyed by `HIREX_SECRET`; the raw value is only passed to the mail transport. It is never returned in API responses or logged by this implementation.
- `POST /api/auth/verify-email` validates the email/code pair, expiry (10 minutes), and a five-failure attempt limit. Success marks the account verified, deletes the challenge, and returns a HireX session. Reuse fails.
- `POST /api/auth/verify-email/resend` has a 60-second per-email cooldown and a generic response for addresses that do not need verification.
- Login rejects valid credentials for an unverified account. `current_user` also checks the persisted verification flag, so manually or previously issued bearer tokens cannot access protected features before verification.
- Profile photo upload in signup happens only after OTP verification and session issuance.

### Google sign-in

- `GET /api/auth/google/start` starts the Google authorization-code flow. It creates a random state, nonce and PKCE verifier; state is stored as a digest. The browser receives a 10-minute HttpOnly, SameSite=Lax state cookie, Secure when the configured callback is HTTPS.
- Google token exchange happens server-side. The Google ID token is verified against Google JWKS with RS256 and checks issuer, audience, expiry, issued-at, subject, nonce and `email_verified` claim. The expected Google endpoints are fixed in source; client id, secret and callback are environment configuration.
- The provider subject links only to an existing matching HireX account whose email is already verified. A subject/email mismatch or different existing Google link is rejected. Google sign-in does not create accounts and cannot set or change a role.
- A successful callback redirects only to the configured and validated frontend origin with a short-lived handoff code in the URL fragment. The frontend exchanges that one-use code for the HireX session; provider tokens and HireX JWTs are not placed in the redirect URL.

## Configuration required

Email registration requires the existing SMTP settings: `HIREX_SMTP_HOST`, `HIREX_SMTP_PORT`, `HIREX_SMTP_USER`, `HIREX_SMTP_PASSWORD`, `HIREX_SMTP_FROM`, and `HIREX_SECRET`. Existing STARTTLS/SSL controls are unchanged.

Google sign-in requires server-side `HIREX_GOOGLE_CLIENT_ID`, `HIREX_GOOGLE_CLIENT_SECRET`, `HIREX_GOOGLE_REDIRECT_URI`, and `HIREX_FRONTEND_URL`. The redirect URI must exactly match the Google Cloud Console OAuth web-client setting and route to `/api/auth/google/callback`. HTTPS should be used outside local development. A presence-only environment check found none of the SMTP or Google settings configured in this workspace; their values were not printed. No real credentials were present or added.

The tests deliberately mock mail delivery, token exchange and JWKS retrieval. No real email or Google login was attempted. Live SMTP deliverability, Google project setup, callback-domain/TLS/proxy behavior and production browser cookies therefore remain unverified.

## Schema and existing accounts

`User.email_verified` defaults false. The local SQLite compatibility migration adds the column with false for existing rows; it does not assert that older addresses were verified. Existing students and admins must complete the mailbox verification flow before login or protected API access. Existing admins can request a verification resend; public registration and Google sign-in do not grant admin roles. The repository has no formal migration framework, so back up the database before deploying the schema change and verify the migration against a disposable copy first.

## Verification evidence

All tests ran from a disposable backend copy with the workspace database, every database file, uploads, `.env` files, virtual environment and bytecode excluded. FastAPI `TestClient` used an in-memory SQLite override and synthetic users. SMTP and Google services were mocked; Google signing tests used an ephemeral RSA test key. The temporary copy and HTTPX compatibility bridge were removed. No dependency was installed.

- `tests.test_stage4_email_oauth`: **11 passed**. Covers pending student signup/no session/no OTP leak, login/protected-route denial, success and single-use verification, expiry, resend cooldown, absent configuration fail-closed, signed token signature/issuer/audience/expiry/nonce/email verification, state cookie/tamper/replay, PKCE, existing verified account link/role preservation, unverified account rejection, no account creation, and one-time handoff, HTTPS cookie flags, and legacy SQLite schema migration.
- Existing regression suites passed: Stage 1 HTTP authorization **9**, Stage 1 route authorization **10**, CSV security **3**, assessment module **8**, ATS correctness **6**, project-aware scoring **6**, account/admin API **7**.
- Total final relevant backend tests: **60 passed, 0 failed**. The eleven Stage 4 tests passed in the final run after the HTTPS state-cookie and legacy-schema checks were added.
- Frontend production build passed using the existing local Vite installation, writing only to and removing a disposable temporary output directory; no dependencies were installed. `git diff --check` passed after source/docs edits (Git emitted LF/CRLF notices only).

## Remaining risks and limits

- SMTP delivery and Google OAuth configuration are not available in this workspace; this is implemented source with mocked integration evidence, not a live provider integration.
- No global or IP-based throttling was added. Verification enforces a per-email resend delay and per-code attempt cap; login and OAuth start remain without global abuse controls.
- Existing duplicate-registration behavior can still distinguish an existing email by status. SMTP failure responses for a known account can differ from unknown-address responses in the resend/password-reset paths; enumeration/timing hardening remains tracked separately.
- Existing users become unverified on schema upgrade and will be blocked until mailbox verification. No real database migration was run.
- Email change/re-verification is not supported; profile email remains immutable. Google account unlink/recovery and provider-key rotation procedures are not implemented.
- UI was adjusted only to enter a verification code and start Google login. Browser cookie behavior across deployment proxies/domains was not tested.

No ATS, CSV security, or authorization implementation was changed. No commit or push was made. Work stopped after Stage 4.
