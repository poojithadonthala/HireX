"""Responses for failures no endpoint handled, plus the maintenance switch.

Endpoints keep raising HTTPException with their own messages. This layer only covers what they
do not: unexpected errors, a busy database and planned maintenance. It sits inside the CORS
middleware, so a browser on another origin can read these answers too, and it never puts
exception text in a response. Unexpected errors are raised again after the answer is sent, so
the server still writes the traceback to its own log.
"""

from __future__ import annotations

import os

from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

SERVER_ERROR = "Something went wrong on our side. Please try again in a moment."
SERVER_BUSY = "HireX is busy right now. Please try again in a moment."
NUMBER_TOO_LARGE = "The request contains a number that is too large."
MAINTENANCE = "HireX is under maintenance. Please check back shortly."

BUSY_RETRY_SECONDS = 5
MAINTENANCE_RETRY_SECONDS = 120


def maintenance_enabled() -> bool:
    return os.getenv("HIREX_MAINTENANCE", "").strip().lower() in {"1", "true", "yes"}


def describe_failure(error: Exception) -> tuple[int, str, dict[str, str]]:
    """The status, message and headers for an error no endpoint handled."""
    if isinstance(error, OverflowError) and "SQLite INTEGER" in str(error):
        return 400, NUMBER_TOO_LARGE, {}
    locked = isinstance(error, OperationalError) and "locked" in str(error.orig).lower()
    if locked or isinstance(error, PoolTimeout):
        return 503, SERVER_BUSY, {"Retry-After": str(BUSY_RETRY_SECONDS)}
    return 500, SERVER_ERROR, {}


class ErrorResponses:
    """ASGI middleware; add it before CORSMiddleware so that one wraps it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        if maintenance_enabled() and path.startswith("/api/") and path != "/api/health":
            response = JSONResponse(
                {"detail": MAINTENANCE, "code": "maintenance"}, 503,
                headers={"Retry-After": str(MAINTENANCE_RETRY_SECONDS)},
            )
            await response(scope, receive, send)
            return

        started = False

        async def tracked_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as error:
            status, detail, headers = describe_failure(error)
            if not started:
                await JSONResponse({"detail": detail}, status, headers=headers)(scope, receive, send)
            if started or status >= 500:
                raise
