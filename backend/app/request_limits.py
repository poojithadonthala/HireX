"""An upper limit on the size of every request.

FastAPI reads a whole request body before it checks who is signed in, so without a limit anyone
could fill the server's memory or disk. Endpoints still apply their own smaller limits to each
file; this one only stops requests that no HireX page would send. A new upload endpoint must be
added to UPLOAD_PATHS (tests/test_request_limits.py checks that none is missing).
"""

from __future__ import annotations

import re

from fastapi import HTTPException
from fastapi.responses import JSONResponse

MB = 1024 * 1024
DEFAULT_LIMIT = 2 * MB
UPLOAD_LIMIT = 16 * MB  # the largest is a 15 MB question document
RECORDING_LIMIT = 310 * MB  # the endpoint accepts recordings up to 300 MB

UPLOAD_PATHS = frozenset({
    "/api/assessments/questions/extract-document",
    "/api/assessments/questions/import-extracted",  # JSON, but up to 200 questions read from such a document
    "/api/profile/photo",
    "/api/resumes/upload",
    "/api/student-tools/job-match",
})
RECORDING_PATH = re.compile(r"/api/interviews/[^/]+/recording")


def limit_for(path: str) -> int:
    if path in UPLOAD_PATHS:
        return UPLOAD_LIMIT
    return RECORDING_LIMIT if RECORDING_PATH.fullmatch(path) else DEFAULT_LIMIT


# No number here: an endpoint's own limit for a file can be smaller than the one that was passed.
TOO_LARGE = "That is too large to send. Choose a smaller file or shorten the text."


class RequestSizeLimit:
    """ASGI middleware. It answers 413 from the declared length, or as soon as the body itself passes the limit."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = limit_for(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            await JSONResponse({"detail": TOO_LARGE}, 413)(scope, receive, send)
            return

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, TOO_LARGE)  # FastAPI passes this on as the answer
            return message

        await self.app(scope, limited_receive, send)
