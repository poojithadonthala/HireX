"""Failures no endpoint handled, the maintenance switch and Google sign-in errors.

Every test runs against an in-memory SQLite database with synthetic accounts only.
"""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("HIREX_SECRET", "error-handling-test-secret-only")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import token_for
from app.database import Base, User, get_db
from app.error_handling import MAINTENANCE, NUMBER_TOO_LARGE, SERVER_BUSY, SERVER_ERROR

ORIGIN = main.cors_origins[0]
SECRET_TEXT = "synthetic-internal-detail C:/private/path"
TOO_LARGE_ID = 99999999999999999999


class ErrorHandlingTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        self.failure = None

        def override_get_db():
            if self.failure:
                raise self.failure
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        main.app.dependency_overrides[get_db] = override_get_db
        self.addCleanup(main.app.dependency_overrides.clear)
        self.addCleanup(engine.dispose)
        # The server re-raises unexpected errors so they reach its log; the client only sees the answer.
        self.client = TestClient(main.app, raise_server_exceptions=False)
        with self.Session() as db:
            admin = User(name="Synthetic Recruiter", email="errors-admin@example.com", password_hash="unused", role="admin", email_verified=True)
            student = User(name="Synthetic Student", email="errors-student@example.com", password_hash="unused", role="student", email_verified=True)
            db.add_all([admin, student])
            db.commit()
            self.admin = {"Authorization": f"Bearer {token_for(admin)}", "Origin": ORIGIN}
            self.student = {"Authorization": f"Bearer {token_for(student)}", "Origin": ORIGIN}

    def assert_readable_by_browser(self, response):
        self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN)
        self.assertEqual(response.headers["content-type"], "application/json")

    def test_unexpected_error_gives_a_plain_500_without_internal_details(self):
        self.failure = RuntimeError(SECRET_TEXT)
        response = self.client.get("/api/jobs", headers=self.admin)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": SERVER_ERROR})
        self.assertNotIn("synthetic-internal-detail", response.text)
        self.assert_readable_by_browser(response)

    def test_unexpected_error_still_reaches_the_server_log(self):
        self.failure = RuntimeError(SECRET_TEXT)
        with self.assertRaisesRegex(RuntimeError, "synthetic-internal-detail"):
            TestClient(main.app).get("/api/jobs", headers=self.admin)

    def test_locked_database_is_a_temporary_503(self):
        self.failure = OperationalError("SELECT synthetic", {}, Exception("database is locked"))
        response = self.client.get("/api/jobs", headers=self.admin)
        self.assertEqual((response.status_code, response.json()["detail"]), (503, SERVER_BUSY))
        self.assertGreater(int(response.headers["retry-after"]), 0)
        self.assertIn("Retry-After", response.headers["access-control-expose-headers"])

    def test_other_database_errors_are_not_called_temporary(self):
        self.failure = OperationalError("SELECT synthetic", {}, Exception("no such table: synthetic"))
        response = self.client.get("/api/jobs", headers=self.admin)
        self.assertEqual((response.status_code, response.json()["detail"]), (500, SERVER_ERROR))
        self.assertNotIn("no such table", response.text)

    def test_id_too_large_for_the_database_is_a_bad_request(self):
        for path in (f"/api/ats/{TOO_LARGE_ID}", f"/api/admin/candidates/{TOO_LARGE_ID}", f"/api/jobs/{TOO_LARGE_ID}"):
            with self.subTest(path=path):
                response = self.client.get(path, headers=self.admin)
                self.assertEqual((response.status_code, response.json()["detail"]), (400, NUMBER_TOO_LARGE))
                self.assert_readable_by_browser(response)

    def test_existing_answers_are_unchanged(self):
        self.assertEqual(self.client.get("/api/not-a-route").status_code, 404)
        self.assertEqual(self.client.get("/api/jobs").status_code, 401)
        self.assertEqual(self.client.get("/api/admin/candidates", headers=self.student).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/candidates/4242", headers=self.admin).status_code, 404)
        invalid = self.client.get("/api/ats/abc", headers=self.admin)
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["detail"][0]["loc"], ["path", "aid"])
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})

    def test_maintenance_answers_every_api_route_but_health(self):
        with patch.dict(os.environ, {"HIREX_MAINTENANCE": "true"}):
            for method, path in (("GET", "/api/jobs"), ("POST", "/api/auth/login"), ("GET", "/api/not-a-route")):
                with self.subTest(path=path):
                    response = self.client.request(method, path, headers=self.admin)
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.json(), {"detail": MAINTENANCE, "code": "maintenance"})
                    self.assertGreater(int(response.headers["retry-after"]), 0)
                    self.assert_readable_by_browser(response)
            health = self.client.get("/api/health")
            self.assertEqual((health.status_code, health.json()), (200, {"status": "maintenance"}))
        for value in ("", "false", "0"):
            with patch.dict(os.environ, {"HIREX_MAINTENANCE": value}):
                self.assertEqual(self.client.get("/api/jobs", headers=self.admin).status_code, 200)

    def test_failed_google_sign_in_returns_the_browser_to_the_sign_in_page(self):
        google = {"HIREX_GOOGLE_CLIENT_ID": "synthetic", "HIREX_GOOGLE_CLIENT_SECRET": "synthetic",
                  "HIREX_GOOGLE_REDIRECT_URI": "http://localhost:8000/api/auth/google/callback", "HIREX_FRONTEND_URL": "http://localhost:5173"}
        cancelled = "/api/auth/google/callback?error=access_denied&state=synthetic-state-value-123"
        expired = "/api/auth/google/callback?code=synthetic&state=synthetic-state-value-123"
        browser = {"Accept": "text/html,application/xhtml+xml"}
        with patch.dict(os.environ, google):
            for path in (cancelled, expired):
                with self.subTest(path=path):
                    response = self.client.get(path, headers=browser, follow_redirects=False)
                    self.assertEqual((response.status_code, response.headers["location"]), (303, "http://localhost:5173/#google_error=400"))
            # Callers that do not ask for a page keep the JSON answers.
            self.assertEqual(self.client.get(cancelled, follow_redirects=False).status_code, 422)
            self.assertEqual(self.client.get(expired, follow_redirects=False).status_code, 400)
            # Other routes never redirect, whatever the browser accepts.
            self.assertEqual(self.client.get("/api/jobs", headers=browser, follow_redirects=False).status_code, 401)

    def test_failed_google_sign_in_does_not_redirect_to_an_unsafe_address(self):
        with patch.dict(os.environ, {"HIREX_FRONTEND_URL": "http://evil.example"}):
            response = self.client.get("/api/auth/google/callback", headers={"Accept": "text/html"}, follow_redirects=False)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("location", response.headers)


if __name__ == "__main__":
    unittest.main()
