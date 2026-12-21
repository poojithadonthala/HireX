"""Tests for the gaps and improvements found in the December 2026 manual test pass.

Every test runs against an in-memory SQLite database with synthetic accounts only.
"""

import os
import unittest
from datetime import date, datetime, timedelta

os.environ.setdefault("HIREX_SECRET", "qa-gaps-test-secret-only")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import hash_password, token_for
from app.database import Application, Base, Job, Resume, User, get_db
from app.interview_models import InterviewSession

PASSWORD_RULE = "Use at least 8 characters, including a letter and a number."


def iso(value):
    return value.replace(microsecond=0).isoformat() + "Z"


def years_ago(years, days=0):
    today = date.today()
    try:
        then = today.replace(year=today.year - years)
    except ValueError:  # 29 February
        then = today.replace(year=today.year - years, day=28)
    return (then - timedelta(days=days)).isoformat()


class QaGapTests(unittest.TestCase):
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
        with self.Session() as db:
            self.admin = User(name="Synthetic Recruiter", email="qa-gap-admin@example.com", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Student", email="qa-gap-student@example.com", password_hash=hash_password("CurrentPassword1"),
                                role="student", email_verified=True, department="CSE", register_number="QA-GAP-1")
            self.other = User(name="Other Learner", email="qa-gap-other@example.com", password_hash="unused", role="student",
                              email_verified=True, department="ECE", register_number="QA-GAP-2")
            db.add_all([self.admin, self.student, self.other])
            db.commit()
            self.job = Job(title="Synthetic Analyst", description="Synthetic description", minimum_score=60,
                           required_skills="Python", optional_skills="", active=True, created_by=self.admin.id)
            db.add(self.job)
            db.commit()
            self.application = Application(student_id=self.student.id, job_id=self.job.id)
            self.other_application = Application(student_id=self.other.id, job_id=self.job.id)
            db.add_all([self.application, self.other_application])
            db.commit()
            db.add(Resume(student_id=self.student.id, application_id=self.application.id, filename="resume.pdf",
                          file_path="unused.pdf", extracted_text="Python developer with SQL projects."))
            db.commit()

    def tearDown(self):
        main.app.dependency_overrides.clear()
        self.engine.dispose()

    def headers(self, user):
        return {"Authorization": f"Bearer {token_for(user)}"}

    def registration(self, **overrides):
        body = {"name": "New Person", "email": "qa-gap-new@example.com", "password": "Password123",
                "department": "CSE", "register_number": "QA-GAP-NEW"}
        body.update(overrides)
        return body

    def profile(self, **overrides):
        body = {"name": "Synthetic Student", "department": "CSE", "register_number": "QA-GAP-1"}
        body.update(overrides)
        return body

    # Passwords (I1) -------------------------------------------------------------

    def test_new_passwords_need_a_letter_and_a_number(self):
        for weak in ("aaaaaaaa", "12345678"):
            response = self.client.post("/api/auth/register", json=self.registration(password=weak))
            self.assertEqual(response.status_code, 422, weak)
            self.assertEqual(response.json()["detail"], PASSWORD_RULE)
        reset = self.client.post("/api/auth/password-reset/confirm", json={
            "email": "qa-gap-student@example.com", "otp": "123456", "new_password": "aaaaaaaa", "confirm_password": "aaaaaaaa"})
        self.assertEqual(reset.status_code, 422)
        self.assertEqual(reset.json()["detail"], PASSWORD_RULE)
        change = self.client.post("/api/profile/password", headers=self.headers(self.student), json={
            "current_password": "CurrentPassword1", "new_password": "bbbbbbbb", "confirm_password": "bbbbbbbb"})
        self.assertEqual(change.status_code, 422)
        self.assertEqual(change.json()["detail"], PASSWORD_RULE)
        strong = self.client.post("/api/profile/password", headers=self.headers(self.student), json={
            "current_password": "CurrentPassword1", "new_password": "NewPassword2", "confirm_password": "NewPassword2"})
        self.assertEqual(strong.status_code, 200, strong.text)

    # Date of birth and academic year (G2, G3) ------------------------------------

    def test_sign_up_needs_a_minimum_age_and_a_real_academic_year(self):
        too_young = self.client.post("/api/auth/register", json=self.registration(date_of_birth=years_ago(10)))
        self.assertEqual(too_young.status_code, 422)
        self.assertEqual(too_young.json()["detail"], "You must be at least 16 years old.")
        for year in ("2028-2024", "0000-9999", "2024-2024"):
            response = self.client.post("/api/auth/register", json=self.registration(academic_year=year))
            self.assertEqual(response.status_code, 422, year)
            self.assertIn("Academic year must end after it starts", response.json()["detail"])

    def test_profile_checks_age_academic_year_and_additional_email(self):
        student = self.headers(self.student)
        self.assertEqual(self.client.put("/api/profile", headers=student, json=self.profile(date_of_birth=years_ago(15, days=-1))).status_code, 422)
        self.assertEqual(self.client.put("/api/profile", headers=student, json=self.profile(academic_year="2027-2023")).status_code, 422)
        self.assertEqual(self.client.put("/api/profile", headers=student, json=self.profile(additional_email="QA-GAP-STUDENT@example.com")).status_code, 422)
        valid = self.client.put("/api/profile", headers=student, json=self.profile(date_of_birth=years_ago(16), academic_year="2023-2027"))
        self.assertEqual(valid.status_code, 200, valid.text)
        self.assertEqual(valid.json()["academic_year"], "2023-2027")
        # Another account's address is not refused: refusing it would reveal which emails are registered.
        other_address = self.client.put("/api/profile", headers=student, json=self.profile(additional_email="qa-gap-other@example.com"))
        self.assertEqual(other_address.status_code, 200, other_address.text)

    # Job roles open / closed (G5) -------------------------------------------------

    def test_recruiters_can_list_close_and_reopen_job_roles(self):
        admin, student = self.headers(self.admin), self.headers(self.student)
        self.assertEqual(self.client.delete(f"/api/jobs/{self.job.id}", headers=admin).status_code, 200)
        self.assertEqual(self.client.get("/api/jobs", headers=admin).json(), [])
        closed = self.client.get("/api/jobs", headers=admin, params={"include_closed": "true"}).json()
        self.assertEqual([(row["id"], row["active"]) for row in closed], [(self.job.id, False)])
        self.assertEqual(self.client.get("/api/jobs", headers=student, params={"include_closed": "true"}).json(), [])
        body = {"title": "Synthetic Analyst", "description": "Synthetic description", "minimum_score": 60, "required_skills": ["Python"], "optional_skills": []}
        replacement = self.client.post("/api/jobs", headers=admin, json=body)
        self.assertEqual(replacement.status_code, 200, replacement.text)
        clash = self.client.put(f"/api/jobs/{self.job.id}", headers=admin, json={**body, "active": True})
        self.assertEqual(clash.status_code, 409)
        self.client.delete(f"/api/jobs/{replacement.json()['id']}", headers=admin)
        reopened = self.client.put(f"/api/jobs/{self.job.id}", headers=admin, json={**body, "active": True})
        self.assertEqual(reopened.status_code, 200, reopened.text)
        self.assertTrue(reopened.json()["active"])
        self.assertEqual([row["id"] for row in self.client.get("/api/jobs", headers=student).json()], [self.job.id])

    # AI interviews: cancel and reschedule (G6) ------------------------------------

    def interview(self, when, status="scheduled", application=None, candidate=None):
        with self.Session() as db:
            row = InterviewSession(application_id=(application or self.application).id, candidate_id=(candidate or self.student).id,
                                   created_by=self.admin.id, scheduled_at=when, status=status, context_json="{}")
            db.add(row)
            db.commit()
            return row.id

    def test_recruiter_can_cancel_an_interview_that_has_not_started(self):
        missed = self.interview(datetime.utcnow() - timedelta(days=2))
        self.assertEqual(self.client.post(f"/api/interviews/{missed}/cancel", headers=self.headers(self.student)).status_code, 403)
        cancelled = self.client.post(f"/api/interviews/{missed}/cancel", headers=self.headers(self.admin))
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        again = self.client.post(f"/api/interviews/{missed}/cancel", headers=self.headers(self.admin))
        self.assertEqual(again.status_code, 409)
        done = self.interview(datetime.utcnow() - timedelta(days=1), status="completed")
        self.assertEqual(self.client.post(f"/api/interviews/{done}/cancel", headers=self.headers(self.admin)).status_code, 409)
        notes = self.client.get("/api/notifications", headers=self.headers(self.student)).json()["items"]
        self.assertIn("AI interview cancelled", [item["title"] for item in notes])
        self.assertEqual(self.client.post("/api/interviews/not-a-session/cancel", headers=self.headers(self.admin)).status_code, 404)

    def test_recruiter_can_reschedule_an_interview_that_has_not_started(self):
        admin = self.headers(self.admin)
        session_id = self.interview(datetime.utcnow() - timedelta(days=1))
        new_time = datetime.utcnow() + timedelta(days=3)
        moved = self.client.put(f"/api/interviews/{session_id}/schedule", headers=admin,
                                json={"scheduled_at": iso(new_time), "duration_minutes": 45, "grace_minutes": 5})
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual((moved.json()["scheduled_at"], moved.json()["duration_minutes"]), (iso(new_time), 45))
        past = self.client.put(f"/api/interviews/{session_id}/schedule", headers=admin, json={"scheduled_at": iso(datetime.utcnow() - timedelta(hours=2))})
        self.assertEqual(past.status_code, 422)
        busy_time = datetime.utcnow() + timedelta(days=5)
        self.interview(busy_time)
        clash = self.client.put(f"/api/interviews/{session_id}/schedule", headers=admin, json={"scheduled_at": iso(busy_time + timedelta(minutes=10))})
        self.assertEqual(clash.status_code, 409)
        same_slot = self.client.put(f"/api/interviews/{session_id}/schedule", headers=admin, json={"scheduled_at": iso(new_time + timedelta(minutes=5))})
        self.assertEqual(same_slot.status_code, 200, same_slot.text)  # its own old slot does not count as a clash
        self.assertEqual(self.client.put(f"/api/interviews/{session_id}/schedule", headers=self.headers(self.student),
                                         json={"scheduled_at": iso(new_time)}).status_code, 403)
        self.client.post(f"/api/interviews/{session_id}/cancel", headers=admin)
        self.assertEqual(self.client.put(f"/api/interviews/{session_id}/schedule", headers=admin, json={"scheduled_at": iso(new_time)}).status_code, 409)

    def test_closed_applications_are_left_out_of_the_schedule_list(self):
        admin = self.headers(self.admin)
        before = {row["application_id"] for row in self.client.get("/api/interviews/options", headers=admin).json()}
        self.assertEqual(before, {self.application.id, self.other_application.id})
        self.client.post(f"/api/applications/{self.other_application.id}/decision", headers=admin, json={"decision": "rejected"})
        after = {row["application_id"] for row in self.client.get("/api/interviews/options", headers=admin).json()}
        self.assertEqual(after, {self.application.id})

    # Student search (I8) -----------------------------------------------------------

    def test_search_wildcards_match_literally(self):
        admin = self.headers(self.admin)

        def total(term):
            response = self.client.get("/api/admin/candidates", headers=admin, params={"search": term})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["total"]

        self.assertEqual(total("%"), 0)
        self.assertEqual(total("_"), 0)
        self.assertEqual(total("learner"), 1)
        self.assertEqual(total("analyst"), 2)  # both applied for the same role
        self.assertEqual(total("QA-GAP"), 2)

    # Ranking marks closed candidates (I16) -----------------------------------------

    def test_ranking_shows_each_students_decision(self):
        admin = self.headers(self.admin)
        self.client.post(f"/api/applications/{self.application.id}/decision", headers=admin, json={"decision": "hired"})
        rows = {row["student_id"]: row for row in self.client.get("/api/admin/ranking", headers=admin).json()["rows"]}
        self.assertEqual(rows[self.student.id]["decision"], "hired")
        self.assertIsNone(rows[self.other.id]["decision"])


if __name__ == "__main__":
    unittest.main()
