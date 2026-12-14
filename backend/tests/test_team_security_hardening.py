"""Synthetic HTTP regressions for shared auth throttles and token revocation."""

import os
import unittest
from unittest.mock import patch

os.environ["HIREX_SECRET"] = "team-hardening-test-secret-only"

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import token_for
from app.config import validate_runtime_config
from app.database import AuthRateLimit, Base, PasswordResetCode, User, get_db


class TeamSecurityHardeningTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        main.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(main.app)
        self.smtp_config = patch.object(main, "smtp_configured", return_value=True)
        self.smtp_config.start()
        self.mail = patch.object(main, "send_auth_email", return_value=None)
        self.mail.start()

    def tearDown(self):
        self.mail.stop()
        self.smtp_config.stop()
        main.app.dependency_overrides.pop(get_db, None)
        self.client.close()
        self.engine.dispose()

    def make_user(self, email="person@example.com", password="CurrentPassword1!"):
        with self.Session() as db:
            user = User(name="Synthetic Person", email=email, password_hash=main.hash_password(password), role="student", email_verified=True)
            db.add(user)
            db.commit()
            return user.id

    def test_login_ip_and_account_throttles_return_retry_after_without_email_storage(self):
        for index in range(10):
            response = self.client.post("/api/auth/login", json={"email": "unknown@example.com", "password": "wrong"})
            self.assertEqual(response.status_code, 401, response.text)
        blocked = self.client.post("/api/auth/login", json={"email": "unknown@example.com", "password": "wrong"})
        self.assertEqual(blocked.status_code, 429)
        self.assertTrue(int(blocked.headers["retry-after"]) > 0)
        with self.Session() as db:
            stored = " ".join(row.subject_hash for row in db.query(AuthRateLimit).all())
        self.assertNotIn("unknown@example.com", stored)

    def test_login_ip_ceiling_is_enforced(self):
        for index in range(30):
            response = self.client.post("/api/auth/login", json={"email": f"unknown-{index}@example.com", "password": "wrong"})
            self.assertEqual(response.status_code, 401, response.text)
        blocked = self.client.post("/api/auth/login", json={"email": "another@example.com", "password": "wrong"})
        self.assertEqual(blocked.status_code, 429)

    def test_duplicate_signup_and_mail_failure_have_same_public_response(self):
        self.make_user("existing@example.com")
        payload = {"name": "New Person", "email": "existing@example.com", "password": "SecurePassword1!", "department": "CSE", "register_number": "NEW-1"}
        duplicate = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        with patch.object(main, "send_auth_email", side_effect=RuntimeError("synthetic mail outage")):
            failed_delivery = self.client.post("/api/auth/register", json={**payload, "email": "new@example.com", "register_number": "NEW-2"})
        self.assertEqual(failed_delivery.status_code, 200, failed_delivery.text)
        self.assertEqual(duplicate.json().get('message'), failed_delivery.json().get('message'))
        self.assertEqual(duplicate.json().get('verification_required'), failed_delivery.json().get('verification_required'))
        self.assertNotIn("synthetic mail outage", failed_delivery.text)

    def test_password_reset_missing_or_failed_mail_uses_neutral_public_response(self):
        known_id = self.make_user("known@example.com")
        with patch.dict(os.environ, {key: "synthetic" for key in ("HIREX_SMTP_HOST", "HIREX_SMTP_FROM", "HIREX_SMTP_USER", "HIREX_SMTP_PASSWORD")}):
            with patch.object(main, "send_password_reset_email", side_effect=RuntimeError("synthetic mail outage")):
                known = self.client.post("/api/auth/password-reset/request", json={"email": "known@example.com"})
            unknown = self.client.post("/api/auth/password-reset/request", json={"email": "unknown-reset@example.com"})
        self.assertEqual(known.status_code, 200)
        self.assertEqual(known.json(), unknown.json())
        self.assertNotIn("synthetic mail outage", known.text)
        self.assertIsNotNone(known_id)

    def test_logout_invalidates_existing_token(self):
        user_id = self.make_user()
        with self.Session() as db:
            token = token_for(db.get(User, user_id))
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 401)

    def test_password_change_and_reset_revoke_old_tokens(self):
        user_id = self.make_user()
        with self.Session() as db:
            token = token_for(db.get(User, user_id))
        headers = {"Authorization": f"Bearer {token}"}
        changed = self.client.post("/api/profile/password", headers=headers, json={
            "current_password": "CurrentPassword1!", "new_password": "NewPassword1!", "confirm_password": "NewPassword1!",
        })
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 401)

        reset_id = self.make_user("reset@example.com")
        code = "482913"
        with self.Session() as db:
            user = db.get(User, reset_id)
            reset_token = token_for(user)
            db.add(PasswordResetCode(email=user.email, code_hash=main.password_reset_hash(user.email, code), expires_at=main.datetime.utcnow()+main.timedelta(minutes=10), attempts=0))
            db.commit()
        reset = self.client.post("/api/auth/password-reset/confirm", json={
            "email": "reset@example.com", "otp": code, "new_password": "ResetPassword2!", "confirm_password": "ResetPassword2!",
        })
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {reset_token}"}).status_code, 401)

    def test_production_config_rejects_weak_secret_and_insecure_origins(self):
        base = {
            "HIREX_ENV": "production",
            "HIREX_SECRET": "synthetic-production-secret-that-is-long-enough",
            "HIREX_CORS_ORIGINS": "https://hirex.example.test",
            "HIREX_SMTP_HOST": "smtp.example.test",
            "HIREX_SMTP_USER": "synthetic-user",
            "HIREX_SMTP_PASSWORD": "synthetic-password",
            "HIREX_SMTP_FROM": "HireX <no-reply@example.com>",
        }
        self.assertEqual(validate_runtime_config(base), "production")
        for updates in ({"HIREX_SECRET": "placeholder" * 4}, {"HIREX_CORS_ORIGINS": "http://hirex.example.test"},
                        {"HIREX_SMTP_PASSWORD": ""}, {"HIREX_LLM_BASE_URL": "http://provider.example.test"}):
            with self.subTest(updates=updates), self.assertRaises(RuntimeError):
                validate_runtime_config({**base, **updates})


if __name__ == "__main__":
    unittest.main()
