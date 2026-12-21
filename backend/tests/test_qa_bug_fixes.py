"""Regression tests for the bugs found in the December 2026 manual test pass.

Every test runs against an in-memory SQLite database with synthetic accounts only.
"""

import os
import unittest
from datetime import datetime, timedelta

os.environ["HIREX_SECRET"] = "qa-bug-fixes-test-secret-only"

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import token_for
from app.database import Application, Base, Job, User, get_db


def iso(value):
    return value.replace(microsecond=0).isoformat() + "Z"


class QaBugFixTests(unittest.TestCase):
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
            self.admin = User(name="Synthetic Recruiter", email="qa-fix-admin@example.test", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Student", email="qa-fix-student@example.test", password_hash="unused", role="student",
                                email_verified=True, department="CSE", register_number="QA-FIX-1")
            db.add_all([self.admin, self.student])
            db.commit()
            self.job = Job(title="Synthetic Analyst", description="Synthetic description", minimum_score=60,
                           required_skills="Python", optional_skills="", active=True, created_by=self.admin.id)
            db.add(self.job)
            db.commit()
            self.application = Application(student_id=self.student.id, job_id=self.job.id)
            db.add(self.application)
            db.commit()

    def tearDown(self):
        main.app.dependency_overrides.clear()
        self.engine.dispose()

    def headers(self, user):
        return {"Authorization": f"Bearer {token_for(user)}"}

    def job_body(self, **overrides):
        body = {"title": "Platform Engineer", "description": "Builds the platform", "minimum_score": 70,
                "required_skills": ["Python"], "optional_skills": []}
        body.update(overrides)
        return body

    # Phone numbers (B2) ----------------------------------------------------

    def test_profile_rejects_phone_numbers_without_enough_digits(self):
        base = {"name": "Synthetic Student", "department": "CSE", "register_number": "QA-FIX-1"}
        for phone in ("-------", "call me", "12345", "+1 (234) 567-890-123-456"):
            response = self.client.put("/api/profile", headers=self.headers(self.student), json={**base, "phone_number": phone})
            self.assertEqual(response.status_code, 422, phone)
            self.assertEqual(response.json()["detail"], "Enter a valid phone number (6 to 15 digits).")
        for phone in ("+91 98765 43210", "(040) 123-4567", ""):
            response = self.client.put("/api/profile", headers=self.headers(self.student), json={**base, "phone_number": phone})
            self.assertEqual(response.status_code, 200, response.text)

    def test_sign_up_rejects_a_phone_number_without_digits(self):
        payload = {"name": "New Person", "email": "qa-fix-new@example.com", "password": "SecurePassword1!",
                   "department": "CSE", "register_number": "QA-FIX-NEW", "phone_number": "-------"}
        response = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"], "Enter a valid phone number (6 to 15 digits).")

    # UTC times (B4) --------------------------------------------------------

    def test_dates_are_sent_as_utc(self):
        jobs = self.client.get("/api/jobs", headers=self.headers(self.student)).json()
        self.assertTrue(jobs[0]["created_at"].endswith("Z"))
        apps = self.client.get("/api/applications/my", headers=self.headers(self.admin)).json()
        self.assertTrue(apps[0]["created_at"].endswith("Z"))
        self.client.post(f"/api/applications/{self.application.id}/decision", headers=self.headers(self.admin), json={"decision": "shortlisted"})
        notes = self.client.get("/api/notifications", headers=self.headers(self.student)).json()["items"]
        self.assertTrue(notes and all(item["created_at"].endswith("Z") for item in notes))

    # Job roles (B5, B6) ----------------------------------------------------

    def test_job_title_and_skills_are_cleaned_and_checked(self):
        admin = self.headers(self.admin)
        self.assertEqual(self.client.post("/api/jobs", headers=admin, json=self.job_body(title="   ")).status_code, 400)
        long_title = self.client.post("/api/jobs", headers=admin, json=self.job_body(title="x" * 161))
        self.assertEqual(long_title.status_code, 422)
        self.assertEqual(self.client.post("/api/jobs", headers=admin, json=self.job_body(required_skills=["  ", ""])).status_code, 400)
        self.assertEqual(self.client.post("/api/jobs", headers=admin, json=self.job_body(minimum_score=101)).status_code, 422)
        created = self.client.post("/api/jobs", headers=admin, json=self.job_body(
            title="  Platform   Engineer ", required_skills=[" Python ", "python", "", "SQL"], optional_skills=["sql", "Docker", "docker"]))
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()
        self.assertEqual(body["title"], "Platform Engineer")
        self.assertEqual(body["required_skills"], ["Python", "SQL"])
        self.assertEqual(body["optional_skills"], ["Docker"])

    def test_duplicate_active_job_titles_are_refused(self):
        admin = self.headers(self.admin)
        duplicate = self.client.post("/api/jobs", headers=admin, json=self.job_body(title="synthetic ANALYST"))
        self.assertEqual(duplicate.status_code, 409)
        other = self.client.post("/api/jobs", headers=admin, json=self.job_body()).json()
        renamed = self.client.put(f"/api/jobs/{other['id']}", headers=admin, json=self.job_body(title="Synthetic Analyst"))
        self.assertEqual(renamed.status_code, 409)
        same_title = self.client.put(f"/api/jobs/{self.job.id}", headers=admin, json=self.job_body(title="Synthetic Analyst", minimum_score=65))
        self.assertEqual(same_title.status_code, 200, same_title.text)
        self.assertEqual(self.client.delete(f"/api/jobs/{other['id']}", headers=admin).status_code, 200)
        reused = self.client.post("/api/jobs", headers=admin, json=self.job_body())
        self.assertEqual(reused.status_code, 200, reused.text)

    def test_job_changes_stay_admin_only(self):
        response = self.client.post("/api/jobs", headers=self.headers(self.student), json=self.job_body())
        self.assertEqual(response.status_code, 403)

    # ATS filter (B14) ------------------------------------------------------

    def test_ats_job_filter_hides_closed_roles_without_applications(self):
        with self.Session() as db:
            closed_empty = Job(title="Old Empty Role", description="d", minimum_score=60, required_skills="Python", active=False, created_by=self.admin.id)
            closed_used = Job(title="Old Used Role", description="d", minimum_score=60, required_skills="Python", active=False, created_by=self.admin.id)
            db.add_all([closed_empty, closed_used]); db.commit()
            db.add(Application(student_id=self.student.id, job_id=closed_used.id)); db.commit()
        options = self.client.get("/api/admin/analytics", headers=self.headers(self.admin)).json()["filter_options"]["jobs"]
        titles = [item["title"] for item in options]
        self.assertIn("Synthetic Analyst", titles)
        self.assertIn("Old Used Role (closed)", titles)
        self.assertNotIn("Old Empty Role", " ".join(titles))

    # Application stage (B15) -----------------------------------------------

    def test_application_stage_follows_the_recruiter_decision(self):
        admin = self.headers(self.admin)

        def stage():
            return next(row for row in self.client.get("/api/applications/my", headers=admin).json() if row["id"] == self.application.id)["current_stage"]

        self.assertEqual(stage(), "ATS Screening")
        self.client.post(f"/api/applications/{self.application.id}/decision", headers=admin, json={"decision": "shortlisted"})
        self.assertEqual(stage(), "Shortlisted")
        start = datetime.utcnow() + timedelta(days=2)
        invite = self.client.put(f"/api/applications/{self.application.id}/hr-interview", headers=admin, json={
            "starts_at": iso(start), "ends_at": iso(start + timedelta(minutes=30)), "meeting_url": "https://meet.google.com/abc-defg-hij", "note": ""})
        self.assertEqual(invite.status_code, 200, invite.text)
        self.assertEqual(stage(), "HR interview")
        self.client.post(f"/api/applications/{self.application.id}/decision", headers=admin, json={"decision": "hired"})
        self.assertEqual(stage(), "Hired")

    # AI interview scheduling (B17) -----------------------------------------

    def test_ai_interview_cannot_be_scheduled_in_the_past(self):
        past = self.client.post("/api/interviews", headers=self.headers(self.admin), json={
            "application_id": self.application.id, "interview_type": "technical", "scheduled_at": iso(datetime.utcnow() - timedelta(days=3))})
        self.assertEqual(past.status_code, 422)
        self.assertIn("not in the past", past.json()["detail"])

    # Assessment builder (B10, B12) -----------------------------------------

    def question_body(self, **overrides):
        body = {"prompt": "What is two plus two?", "question_type": "single_choice",
                "options": [{"id": "A", "text": "3"}, {"id": "B", "text": "4"}], "correct_answer": "B",
                "explanation": "Two plus two is four.", "marks": 2, "negative_marks": 0}
        body.update(overrides)
        return body

    def test_negative_marks_cannot_exceed_question_marks(self):
        admin = self.headers(self.admin)
        too_negative = self.client.post("/api/assessments/questions", headers=admin, json=self.question_body(marks=1, negative_marks=5))
        self.assertEqual(too_negative.status_code, 422)
        self.assertIn("Negative marks cannot be more than the marks for a correct answer.", str(too_negative.json()["detail"]))
        allowed = self.client.post("/api/assessments/questions", headers=admin, json=self.question_body(prompt="What is three plus three?", marks=1, negative_marks=1))
        self.assertEqual(allowed.status_code, 200, allowed.text)

    def test_draft_passing_marks_cannot_exceed_total_marks(self):
        admin = self.headers(self.admin)
        question = self.client.post("/api/assessments/questions", headers=admin, json=self.question_body()).json()
        exam = {"title": "Synthetic quiz", "duration_minutes": 10, "question_ids": [question["id"]], "passing_marks": 9999}
        refused = self.client.post("/api/assessments/exams", headers=admin, json=exam)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("Passing marks cannot be more than the total marks (2)", refused.json()["detail"])
        created = self.client.post("/api/assessments/exams", headers=admin, json={**exam, "passing_marks": 2})
        self.assertEqual(created.status_code, 200, created.text)
        self.assertTrue(created.json()["created_at"].endswith("Z"))
        updated = self.client.put(f"/api/assessments/exams/{created.json()['id']}", headers=admin, json={**exam, "passing_marks": 3})
        self.assertEqual(updated.status_code, 422)


if __name__ == "__main__":
    unittest.main()
