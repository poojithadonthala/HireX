"""Hiring pipeline: application details, recruiter decisions, live HR interview invites and notifications.

Every test runs against an in-memory SQLite database with synthetic accounts only.
"""

import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ["HIREX_SECRET"] = "hiring-pipeline-test-secret-only"

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import assessment_api, main
from app.assessment_models import AssessmentAssignment, AssessmentAttempt, AssessmentExam
from app.auth import token_for
from app.database import Application, Base, HRInterview, Job, Notification, Resume, User, get_db
from app.interview_models import InterviewSession

MEET = "https://meet.google.com/abc-defg-hij"


def iso(value):
    return value.replace(microsecond=0).isoformat() + "Z"


class HiringPipelineTests(unittest.TestCase):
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
            self.admin = User(name="Synthetic Recruiter", email="pipeline-admin@example.test", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Student", email="pipeline-student@example.test", password_hash="unused", role="student", email_verified=True)
            self.other = User(name="Synthetic Other", email="pipeline-other@example.test", password_hash="unused", role="student", email_verified=True)
            db.add_all([self.admin, self.student, self.other])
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

    def notifications_for(self, user):
        with self.Session() as db:
            return db.query(Notification).filter_by(user_id=user.id).order_by(Notification.id).all()

    def future_invite(self, **overrides):
        start = datetime.utcnow() + timedelta(days=2)
        body = {"starts_at": iso(start), "ends_at": iso(start + timedelta(minutes=45)), "meeting_url": MEET, "note": "Bring your portfolio"}
        body.update(overrides)
        return body

    # Application details -------------------------------------------------

    def test_apply_with_details_stores_them_and_notifies_job_owner(self):
        with self.Session() as db:
            job = Job(title="Second role", description="d", minimum_score=50, required_skills="SQL", optional_skills="", active=True, created_by=self.admin.id)
            db.add(job)
            db.commit()
            job_id = job.id
        response = self.client.post(f"/api/applications?job_id={job_id}", headers=self.headers(self.other), json={
            "phone": " +91 98765 43210 ", "experience_summary": "Built reporting tools", "cover_letter": "I would like to join",
            "portfolio_url": "https://portfolio.example.test/me", "availability": "Two weeks", })
        self.assertEqual(response.status_code, 200, response.text)
        detail = self.client.get(f"/api/applications/{response.json()['id']}", headers=self.headers(self.other)).json()
        self.assertEqual(detail["details"]["phone"], "+91 98765 43210")
        self.assertEqual(detail["details"]["portfolio_url"], "https://portfolio.example.test/me")
        self.assertIsNone(detail["decision"])
        self.assertFalse(detail["closed"])
        notices = self.notifications_for(self.admin)
        self.assertEqual([n.title for n in notices], ["New application"])
        self.assertIn("Synthetic Other", notices[0].body)

    def test_apply_without_body_still_works_and_blank_details_are_empty(self):
        with self.Session() as db:
            job = Job(title="Third role", description="d", minimum_score=50, required_skills="SQL", optional_skills="", active=True, created_by=self.admin.id)
            db.add(job)
            db.commit()
            job_id = job.id
        self.assertEqual(self.client.post(f"/api/applications?job_id={job_id}", headers=self.headers(self.other)).status_code, 200)
        response = self.client.post(f"/api/applications?job_id={self.job.id}", headers=self.headers(self.other), json={"phone": "  ", "cover_letter": ""})
        self.assertEqual(response.status_code, 200, response.text)
        with self.Session() as db:
            row = db.get(Application, response.json()["id"])
            self.assertIsNone(row.phone)
            self.assertIsNone(row.cover_letter)

    def test_apply_rejects_invalid_phone_and_unsafe_portfolio_link(self):
        for body in ({"phone": "call me"}, {"phone": "12345"}, {"portfolio_url": "javascript:alert(1)"},
                     {"portfolio_url": "https://user:pass@example.test"}, {"portfolio_url": "example.test"}):
            response = self.client.post(f"/api/applications?job_id={self.job.id}", headers=self.headers(self.other), json=body)
            self.assertEqual(response.status_code, 422, body)
        with self.Session() as db:
            self.assertEqual(db.query(Application).filter_by(student_id=self.other.id).count(), 0)

    def test_admin_cannot_apply(self):
        response = self.client.post(f"/api/applications?job_id={self.job.id}", headers=self.headers(self.admin), json={})
        self.assertEqual(response.status_code, 403)

    # Decisions ------------------------------------------------------------

    def test_shortlist_is_visible_to_student_and_notifies_them(self):
        response = self.client.post(f"/api/applications/{self.application.id}/decision", headers=self.headers(self.admin), json={"decision": "shortlisted"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["decision"], "shortlisted")
        self.assertEqual(response.json()["decision_label"], "Shortlisted")
        mine = self.client.get("/api/applications/my", headers=self.headers(self.student)).json()
        self.assertEqual(mine[0]["decision"], "shortlisted")
        self.assertEqual([n.title for n in self.notifications_for(self.student)], ["Application update"])
        again = self.client.post(f"/api/applications/{self.application.id}/decision", headers=self.headers(self.admin), json={"decision": "shortlisted"})
        self.assertEqual(again.status_code, 200)
        self.assertEqual(len(self.notifications_for(self.student)), 1, "repeating the same decision must not notify twice")

    def test_decision_requires_admin_valid_value_and_existing_application(self):
        url = f"/api/applications/{self.application.id}/decision"
        self.assertEqual(self.client.post(url, headers=self.headers(self.student), json={"decision": "hired"}).status_code, 403)
        self.assertEqual(self.client.post(url, json={"decision": "hired"}).status_code, 401)
        self.assertEqual(self.client.post(url, headers=self.headers(self.admin), json={"decision": "maybe"}).status_code, 422)
        self.assertEqual(self.client.post("/api/applications/99999/decision", headers=self.headers(self.admin), json={"decision": "hired"}).status_code, 404)
        with self.Session() as db:
            self.assertIsNone(db.get(Application, self.application.id).decision)

    def test_reject_cancels_pending_interviews_and_closes_the_application(self):
        now = datetime.utcnow()
        with self.Session() as db:
            scheduled = InterviewSession(application_id=self.application.id, candidate_id=self.student.id, created_by=self.admin.id,
                                         interview_type="technical", scheduled_at=now + timedelta(days=1), status="scheduled", context_json="{}")
            finished = InterviewSession(application_id=self.application.id, candidate_id=self.student.id, created_by=self.admin.id,
                                        interview_type="hr", scheduled_at=now - timedelta(days=1), status="completed", context_json="{}")
            db.add_all([scheduled, finished])
            db.commit()
            scheduled_id, finished_id = scheduled.id, finished.id
        self.assertEqual(self.client.put(f"/api/applications/{self.application.id}/hr-interview", headers=self.headers(self.admin), json=self.future_invite()).status_code, 200)

        response = self.client.post(f"/api/applications/{self.application.id}/decision", headers=self.headers(self.admin), json={"decision": "rejected"})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["closed"])
        self.assertEqual(body["decision_label"], "Not selected")
        self.assertTrue(body["hr_interview"]["cancelled"])
        with self.Session() as db:
            self.assertEqual(db.get(InterviewSession, scheduled_id).status, "cancelled")
            self.assertEqual(db.get(InterviewSession, finished_id).status, "completed")

        admin = self.headers(self.admin)
        self.assertEqual(self.client.post(f"/api/applications/{self.application.id}/decision", headers=admin, json={"decision": "hired"}).status_code, 409)
        self.assertEqual(self.client.put(f"/api/applications/{self.application.id}/hr-interview", headers=admin, json=self.future_invite()).status_code, 409)
        self.assertEqual(self.client.post(f"/api/ats/analyze/{self.application.id}", headers=self.headers(self.student)).status_code, 409)
        upload = self.client.post("/api/resumes/upload", headers=self.headers(self.student), data={"application_id": str(self.application.id)},
                                  files={"file": ("resume.pdf", b"%PDF-1.4 synthetic", "application/pdf")})
        self.assertEqual(upload.status_code, 409)

    def test_closed_application_cannot_get_an_ai_interview(self):
        with self.Session() as db:
            db.add(Resume(student_id=self.student.id, application_id=self.application.id, filename="r.pdf", file_path="unused", extracted_text="Python developer resume text"))
            db.commit()
        self.client.post(f"/api/applications/{self.application.id}/decision", headers=self.headers(self.admin), json={"decision": "hired"})
        response = self.client.post("/api/interviews", headers=self.headers(self.admin), json={
            "application_id": self.application.id, "interview_type": "technical", "scheduled_at": iso(datetime.utcnow() + timedelta(days=1))})
        self.assertEqual(response.status_code, 409)

    # Live HR interview ----------------------------------------------------

    def test_hr_invite_create_update_and_cancel(self):
        url = f"/api/applications/{self.application.id}/hr-interview"
        created = self.client.put(url, headers=self.headers(self.admin), json=self.future_invite())
        self.assertEqual(created.status_code, 200, created.text)
        invite = created.json()["hr_interview"]
        self.assertEqual(invite["meeting_url"], MEET)
        self.assertEqual(invite["note"], "Bring your portfolio")
        self.assertTrue(invite["starts_at"].endswith("Z"))
        self.assertFalse(invite["cancelled"])
        # The candidate sees the invitation on their own application.
        mine = self.client.get(f"/api/applications/{self.application.id}", headers=self.headers(self.student)).json()
        self.assertEqual(mine["hr_interview"]["meeting_url"], MEET)

        updated = self.client.put(url, headers=self.headers(self.admin), json=self.future_invite(note=""))
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["hr_interview"]["note"], "")
        with self.Session() as db:
            self.assertEqual(db.query(HRInterview).count(), 1)

        cancelled = self.client.delete(url, headers=self.headers(self.admin))
        self.assertEqual(cancelled.status_code, 200)
        self.assertTrue(cancelled.json()["hr_interview"]["cancelled"])
        self.assertEqual(self.client.delete(url, headers=self.headers(self.admin)).status_code, 404)
        titles = [n.title for n in self.notifications_for(self.student)]
        self.assertEqual(titles, ["HR interview invitation", "HR interview updated", "HR interview cancelled"])

    def test_hr_invite_converts_offset_times_to_utc(self):
        start_local = (datetime.utcnow() + timedelta(days=3)).replace(microsecond=0)
        body = {"starts_at": (start_local + timedelta(hours=5, minutes=30)).isoformat() + "+05:30",
                "ends_at": (start_local + timedelta(hours=6, minutes=30)).isoformat() + "+05:30", "meeting_url": MEET}
        response = self.client.put(f"/api/applications/{self.application.id}/hr-interview", headers=self.headers(self.admin), json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["hr_interview"]["starts_at"], start_local.isoformat() + "Z")

    def test_hr_invite_rejects_non_meet_links(self):
        url = f"/api/applications/{self.application.id}/hr-interview"
        for link in ("http://meet.google.com/abc-defg-hij", "https://evil.example/meet.google.com/abc",
                     "https://meet.google.com.evil.example/abc-defg-hij", "https://user@meet.google.com/abc-defg-hij",
                     "https://meet.google.com/", "https://meet.google.com:8443/abc-defg-hij", "javascript:alert(1)"):
            response = self.client.put(url, headers=self.headers(self.admin), json=self.future_invite(meeting_url=link))
            self.assertEqual(response.status_code, 422, link)
        with self.Session() as db:
            self.assertEqual(db.query(HRInterview).count(), 0)

    def test_hr_invite_time_rules(self):
        url = f"/api/applications/{self.application.id}/hr-interview"
        now = datetime.utcnow()
        cases = [
            (now - timedelta(hours=1), now + timedelta(hours=1)),                       # starts in the past
            (now + timedelta(days=2), now + timedelta(days=2) - timedelta(minutes=5)),  # ends before start
            (now + timedelta(days=2), now + timedelta(days=2, hours=9)),                # longer than 8 hours
            (now + timedelta(days=400), now + timedelta(days=400, hours=1)),            # more than a year ahead
        ]
        for start, end in cases:
            response = self.client.put(url, headers=self.headers(self.admin), json=self.future_invite(starts_at=iso(start), ends_at=iso(end)))
            self.assertEqual(response.status_code, 422, (start, end))

    def test_students_cannot_manage_hr_invites(self):
        url = f"/api/applications/{self.application.id}/hr-interview"
        self.assertEqual(self.client.put(url, headers=self.headers(self.student), json=self.future_invite()).status_code, 403)
        self.assertEqual(self.client.delete(url, headers=self.headers(self.student)).status_code, 403)
        self.assertEqual(self.client.put("/api/applications/99999/hr-interview", headers=self.headers(self.admin), json=self.future_invite()).status_code, 404)

    # Notifications inbox ---------------------------------------------------

    def test_inbox_lists_only_own_notices_and_marks_them_read(self):
        with self.Session() as db:
            db.add_all([
                Notification(user_id=self.student.id, title="First", body="a", link="applications"),
                Notification(user_id=self.student.id, title="Second", body="b", link="unknown-area"),
                Notification(user_id=self.other.id, title="Not yours", body="c", link="applications"),
            ])
            db.commit()
            others = db.query(Notification).filter_by(user_id=self.other.id).one().id
        inbox = self.client.get("/api/notifications", headers=self.headers(self.student)).json()
        self.assertEqual(inbox["unread"], 2)
        self.assertEqual([item["title"] for item in inbox["items"]], ["Second", "First"])
        self.assertEqual(self.client.post(f"/api/notifications/{others}/read", headers=self.headers(self.student)).status_code, 404)
        first = inbox["items"][1]
        marked = self.client.post(f"/api/notifications/{first['id']}/read", headers=self.headers(self.student))
        self.assertEqual(marked.status_code, 200)
        self.assertTrue(marked.json()["read"])
        self.assertEqual(self.client.get("/api/notifications", headers=self.headers(self.student)).json()["unread"], 1)
        self.assertEqual(self.client.post("/api/notifications/read-all", headers=self.headers(self.student)).json()["updated"], 1)
        self.assertEqual(self.client.get("/api/notifications", headers=self.headers(self.student)).json()["unread"], 0)
        self.assertEqual(self.client.get("/api/notifications", headers=self.headers(self.other)).json()["unread"], 1)
        self.assertEqual(self.client.get("/api/notifications").status_code, 401)

    def test_notify_drops_unknown_links(self):
        with self.Session() as db:
            assessment_api.notify(db, self.student.id, "Title", "Body", "https://example.test/phish")
            db.commit()
        self.assertEqual(self.notifications_for(self.student)[0].link, "")

    # Interview and assessment triggers -------------------------------------

    def test_ai_interview_schedule_and_completion_notify(self):
        with self.Session() as db:
            db.add(Resume(student_id=self.student.id, application_id=self.application.id, filename="r.pdf", file_path="unused", extracted_text="Python developer resume text"))
            db.commit()
        scheduled = self.client.post("/api/interviews", headers=self.headers(self.admin), json={
            "application_id": self.application.id, "interview_type": "hr", "scheduled_at": iso(datetime.utcnow() + timedelta(days=1))})
        self.assertEqual(scheduled.status_code, 200, scheduled.text)
        self.assertEqual([n.title for n in self.notifications_for(self.student)], ["AI interview scheduled"])
        self.assertEqual(self.notifications_for(self.student)[0].link, "interviews")

        with self.Session() as db:
            row = db.get(InterviewSession, scheduled.json()["id"])
            row.status = "in_progress"
            row.started_at = datetime.utcnow() - timedelta(hours=2)
            db.commit()
        completed = self.client.post(f"/api/interviews/{scheduled.json()['id']}/complete", headers=self.headers(self.student))
        self.assertEqual(completed.status_code, 200, completed.text)
        notices = self.notifications_for(self.admin)
        self.assertEqual(notices[-1].title, "Interview completed")
        self.assertIn("Synthetic Student", notices[-1].body)

    def _exam(self, **values):
        defaults = dict(title="Synthetic exam", description="", assessment_type="technical", status="draft", duration_minutes=30,
                        passing_marks=0, attempt_limit=1, answer_release="manual", audience="selected", audience_data="{}",
                        is_practice=False, created_by=self.admin.id)
        defaults.update(values)
        with self.Session() as db:
            exam = AssessmentExam(**defaults)
            db.add(exam)
            db.commit()
            return exam

    def test_publishing_notifies_only_the_exam_audience(self):
        exam = self._exam()
        with self.Session() as db:
            db.add(AssessmentAssignment(exam_id=exam.id, user_id=self.student.id, assigned_by=self.admin.id))
            db.commit()
        with patch.object(assessment_api, "_publish_validation", return_value=[]):
            response = self.client.post(f"/api/assessments/exams/{exam.id}/publish", headers=self.headers(self.admin))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([n.title for n in self.notifications_for(self.student)], ["New assessment available"])
        self.assertEqual(self.notifications_for(self.other), [])

        job_exam = self._exam(title="Job exam", audience="job", job_id=self.job.id)
        with patch.object(assessment_api, "_publish_validation", return_value=[]):
            self.client.post(f"/api/assessments/exams/{job_exam.id}/publish", headers=self.headers(self.admin))
        self.assertEqual(len(self.notifications_for(self.student)), 2)
        self.assertEqual(self.notifications_for(self.other), [], "only applicants to the job are notified")

    def test_submission_notifies_exam_owner_but_practice_does_not(self):
        exam = self._exam(status="published")
        practice = self._exam(title="Practice", status="published", is_practice=True, audience="all", created_by=self.student.id)
        with self.Session() as db:
            for item in (exam, practice):
                db.add(AssessmentAttempt(exam_id=item.id, user_id=self.student.id, status="in_progress", started_at=datetime.utcnow()))
            db.commit()
            attempts = {row.exam_id: row for row in db.query(AssessmentAttempt).all()}
            with patch.object(assessment_api, "_calculate_attempt", side_effect=lambda _db, attempt, _exam: setattr(attempt, "status", "submitted")):
                assessment_api._submit_attempt(db, attempts[exam.id], db.get(AssessmentExam, exam.id))
                assessment_api._submit_attempt(db, attempts[practice.id], db.get(AssessmentExam, practice.id))
        self.assertEqual([n.title for n in self.notifications_for(self.admin)], ["Assessment submitted"])
        self.assertEqual(self.notifications_for(self.student), [])

    def test_releasing_solutions_notifies_finishers_once(self):
        exam = self._exam(status="published")
        with self.Session() as db:
            db.add(AssessmentAttempt(exam_id=exam.id, user_id=self.student.id, status="submitted", started_at=datetime.utcnow(), submitted_at=datetime.utcnow()))
            db.add(AssessmentAttempt(exam_id=exam.id, user_id=self.other.id, status="in_progress", started_at=datetime.utcnow()))
            db.commit()
        url = f"/api/assessments/exams/{exam.id}/release-answers"
        self.assertEqual(self.client.post(url, headers=self.headers(self.admin)).status_code, 200)
        self.assertEqual(self.client.post(url, headers=self.headers(self.admin)).status_code, 200)
        self.assertEqual([n.title for n in self.notifications_for(self.student)], ["Assessment solutions released"])
        self.assertEqual(self.notifications_for(self.other), [])


if __name__ == "__main__":
    unittest.main()
