"""Persistent, privacy-preserving throttles for public authentication routes."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .database import AuthRateLimit, get_db

_last_cleanup = 0.0


def _digest(scope: str, subject: str) -> str:
    secret = os.getenv("HIREX_SECRET", "").encode("utf-8")
    if not secret:
        raise HTTPException(503, "Authentication protection is not configured.")
    value = f"auth-rate:{scope}:{subject}".encode("utf-8")
    return hmac.new(secret, value, hashlib.sha256).hexdigest()


def _record(db: Session, scope: str, subject: str, *, window_seconds: int, now: int) -> int:
    bucket = now // window_seconds * window_seconds
    statement = sqlite_insert(AuthRateLimit).values(
        scope=scope,
        subject_hash=_digest(scope, subject),
        window_started_at=bucket,
        attempts=1,
    )
    statement = statement.on_conflict_do_update(
        index_elements=["scope", "subject_hash", "window_started_at"],
        set_={"attempts": AuthRateLimit.attempts + 1},
    ).returning(AuthRateLimit.attempts)
    return int(db.execute(statement).scalar_one())


async def _read_email(request: Request) -> str | None:
    try:
        body = await request.json()
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(body, dict):
        return None
    value = body.get("email")
    return value.strip().casefold()[:255] if isinstance(value, str) and value.strip() else None


def auth_rate_limit(
    scope: str,
    *,
    ip_limit: int,
    window_seconds: int,
    account_limit: int | None = None,
) -> Callable:
    """Build an ASGI dependency; never trust X-Forwarded-For directly.

    The account key is HMAC-digested before persistence. IP interpretation is
    delegated to the ASGI server's configured trusted-proxy policy.
    """
    async def dependency(request: Request, db: Session = Depends(get_db)) -> None:
        client = request.client.host if request.client else "unknown"
        now = int(time.time())
        global _last_cleanup
        try:
            if time.monotonic() - _last_cleanup >= 3600:
                db.execute(delete(AuthRateLimit).where(AuthRateLimit.window_started_at < now - 86400))
                _last_cleanup = time.monotonic()
            ip_count = _record(db, f"{scope}:ip", client, window_seconds=window_seconds, now=now)
            retry_after = max(1, window_seconds - (now % window_seconds))
            if ip_count > ip_limit:
                db.commit()
                raise HTTPException(429, "Too many authentication attempts. Wait and try again.", headers={"Retry-After": str(retry_after)})
            email = await _read_email(request) if account_limit is not None else None
            if email:
                account_count = _record(db, f"{scope}:account", email, window_seconds=window_seconds, now=now)
                if account_count > account_limit:
                    db.commit()
                    raise HTTPException(429, "Too many authentication attempts. Wait and try again.", headers={"Retry-After": str(retry_after)})
            db.commit()
        except HTTPException:
            raise
        except Exception:
            db.rollback()
            raise HTTPException(503, "Authentication protection is temporarily unavailable. Retry later.") from None

    return dependency
