"""The upper limit on request size.

Only synthetic bytes are sent. The database is in memory: even a refused sign-in counts an attempt in it.
"""

import asyncio
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("HIREX_SECRET", "request-limit-test-secret-only")

from fastapi import FastAPI, Request, params
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, request_limits
from app.database import Base, get_db
from app.request_limits import DEFAULT_LIMIT, MB, RECORDING_LIMIT, TOO_LARGE, UPLOAD_LIMIT, RequestSizeLimit, limit_for

ORIGIN = main.cors_origins[0]


class LimitChoiceTests(unittest.TestCase):
    def test_every_upload_endpoint_has_room_for_its_file(self):
        uploads = [
            route.path for route in main.app.routes
            if any(isinstance(field.field_info, params.File) for field in getattr(getattr(route, "dependant", None), "body_params", []))
        ]
        self.assertGreaterEqual(len(uploads), 5)
        for path in uploads:
            self.assertGreaterEqual(limit_for(path.replace("{session_id}", "a1b2")), UPLOAD_LIMIT, path)

    def test_listed_paths_exist(self):
        paths = {route.path for route in main.app.routes}
        self.assertEqual(request_limits.UPLOAD_PATHS - paths, set())

    def test_only_the_recording_endpoint_gets_the_largest_limit(self):
        self.assertEqual(limit_for("/api/interviews/a1b2/recording"), RECORDING_LIMIT)
        for path in ("/api/auth/login", "/api/interviews/a1b2/recording/x", "/api/interviews/a/b/recording", "/x/api/interviews/a/recording", "/api/interviews/recording"):
            self.assertEqual(limit_for(path), DEFAULT_LIMIT, path)


class HireXAnswerTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        def override_get_db():
            db = Session()
            try:
                yield db
            finally:
                db.close()

        main.app.dependency_overrides[get_db] = override_get_db
        self.addCleanup(main.app.dependency_overrides.clear)
        self.addCleanup(engine.dispose)
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def assert_too_large(self, response):
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json(), {"detail": TOO_LARGE})
        self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN)

    def test_sign_in_refuses_a_huge_body(self):
        body = b'{"email":"' + b"a" * (DEFAULT_LIMIT + 1) + b'"}'
        headers = {"Origin": ORIGIN, "Content-Type": "application/json"}
        self.assert_too_large(self.client.post("/api/auth/login", content=body, headers=headers))

    def test_a_body_without_a_declared_length_is_counted(self):
        def chunks():
            for _ in range(3):
                yield b"a" * MB
        headers = {"Origin": ORIGIN, "Content-Type": "application/json"}
        self.assert_too_large(self.client.post("/api/auth/login", content=chunks(), headers=headers))

    def test_calling_a_sign_in_body_a_file_does_not_raise_its_limit(self):
        response = self.client.post("/api/auth/login", files={"file": ("a.bin", b"a" * (3 * MB))}, headers={"Origin": ORIGIN})
        self.assert_too_large(response)

    def test_an_upload_over_its_limit_is_refused(self):
        response = self.client.post("/api/resumes/upload", files={"file": ("a.pdf", b"a" * (UPLOAD_LIMIT + 1))}, headers={"Origin": ORIGIN})
        self.assert_too_large(response)

    def test_ordinary_requests_still_reach_the_endpoint(self):
        self.assertEqual(self.client.post("/api/auth/login", json={}).status_code, 422)
        # 5 MB is under the upload limit, so the endpoint itself answers: nobody is signed in.
        response = self.client.post("/api/resumes/upload", data={"application_id": "1"}, files={"file": ("a.pdf", b"a" * (5 * MB))})
        self.assertEqual(response.status_code, 401)


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()

        @app.post("/echo")
        async def echo(request: Request):
            return len(await request.body())

        self.app = RequestSizeLimit(app)
        limit = patch.object(request_limits, "DEFAULT_LIMIT", 10)
        limit.start()
        self.addCleanup(limit.stop)

    def test_exactly_the_limit_is_allowed(self):
        client = TestClient(self.app)
        self.assertEqual(client.post("/echo", content=b"a" * 10).json(), 10)
        self.assertEqual(client.post("/echo", content=b"a" * 11).status_code, 413)
        self.assertEqual(client.post("/echo", content=iter([b"a" * 5, b"a" * 5])).json(), 10)
        self.assertEqual(client.post("/echo", content=iter([b"a" * 5, b"a" * 6])).status_code, 413)

    def send_raw(self, headers):
        """Runs one request whose body never ends; returns the status and how many parts the server took."""
        taken, sent = [], []

        async def receive():
            taken.append(1)
            return {"type": "http.request", "body": b"aaaa", "more_body": True}

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http", "path": "/echo",
                 "raw_path": b"/echo", "query_string": b"", "root_path": "", "headers": headers, "client": ("test", 1), "server": ("test", 80)}
        asyncio.run(asyncio.wait_for(self.app(scope, receive, send), 5))
        return sent[0]["status"], len(taken)

    def test_reading_stops_at_the_limit(self):
        self.assertEqual(self.send_raw([]), (413, 3))

    def test_a_declared_length_over_the_limit_is_refused_without_reading(self):
        self.assertEqual(self.send_raw([(b"content-length", b"11")]), (413, 0))


if __name__ == "__main__":
    unittest.main()
