"""Runtime settings validation for development and production profiles."""

from __future__ import annotations

import os
from urllib.parse import urlparse


def validate_runtime_config(env=None) -> str:
    values = env if env is not None else os.environ
    mode = values.get("HIREX_ENV", "development").strip().lower()
    if mode not in {"development", "test", "production"}:
        raise RuntimeError("HIREX_ENV must be development, test, or production.")
    if mode != "production":
        return mode

    secret = values.get("HIREX_SECRET", "")
    if len(secret) < 32 or any(marker in secret.casefold() for marker in ("replace-with", "change-me", "placeholder", "example")):
        raise RuntimeError("Production requires a unique HIREX_SECRET with at least 32 characters.")

    origins = [value.strip().rstrip("/") for value in values.get("HIREX_CORS_ORIGINS", "").split(",") if value.strip()]
    if not origins:
        raise RuntimeError("Production requires an explicit HTTPS HIREX_CORS_ORIGINS allowlist.")
    for origin in origins:
        parsed = urlparse(origin)
        if parsed.scheme != "https" or not parsed.netloc or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise RuntimeError("Production CORS entries must be exact HTTPS origins without credentials or paths.")

    smtp_keys = ("HIREX_SMTP_HOST", "HIREX_SMTP_USER", "HIREX_SMTP_PASSWORD", "HIREX_SMTP_FROM")
    if not all(values.get(key, "").strip() for key in smtp_keys):
        raise RuntimeError("Production email verification requires all SMTP settings to be configured.")
    try:
        port = int(values.get("HIREX_SMTP_PORT", "587"))
    except ValueError:
        raise RuntimeError("HIREX_SMTP_PORT must be a valid TCP port.") from None
    if not 1 <= port <= 65535:
        raise RuntimeError("HIREX_SMTP_PORT must be a valid TCP port.")
    google_keys = ("HIREX_GOOGLE_CLIENT_ID", "HIREX_GOOGLE_CLIENT_SECRET", "HIREX_GOOGLE_REDIRECT_URI")
    configured_google = [bool(values.get(key, "").strip()) for key in google_keys]
    if any(configured_google) and not all(configured_google):
        raise RuntimeError("Configure all Google OAuth settings or leave Google sign-in disabled.")
    if all(configured_google):
        redirect = urlparse(values["HIREX_GOOGLE_REDIRECT_URI"])
        frontend = urlparse(values.get("HIREX_FRONTEND_URL", ""))
        if redirect.scheme != "https" or redirect.path != "/api/auth/google/callback" or not redirect.netloc or redirect.username or redirect.password:
            raise RuntimeError("Production Google redirect must be HTTPS and use /api/auth/google/callback.")
        if frontend.scheme != "https" or not frontend.netloc or frontend.path or frontend.query or frontend.fragment:
            raise RuntimeError("Production HIREX_FRONTEND_URL must be an HTTPS origin.")

    base_url = urlparse(values.get("HIREX_LLM_BASE_URL", "https://api.openai.com/v1"))
    if base_url.scheme != "https" or not base_url.netloc or base_url.username or base_url.password:
        raise RuntimeError("Production AI provider base URL must use HTTPS and must not embed credentials.")
    return mode
