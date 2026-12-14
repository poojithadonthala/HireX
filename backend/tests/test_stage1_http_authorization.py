"""HTTP authorization regression tests.

Run only from an isolated backend copy because importing app.main initializes
the SQLite database and creates the local interview upload directory.
"""

import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ["HIREX_SECRET"] = "stage1-http-test-secret-only"

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import token_for
from app.database import Application, Base, Job, User, get_db
from app.assessment_models import AssessmentAttempt, AssessmentExam, AssessmentExamQuestion
from app.interview_models import InterviewEvent, InterviewSession, InterviewTurn


class Stage1HttpAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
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
            self.admin = User(name="Synthetic Admin", email="http-admin@example.test", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Student", email="http-student@example.test", password_hash="unused", role="student", email_verified=True)
            self.other = User(name="Synthetic Other", email="http-other@example.test", password_hash="unused", role="student", email_verified=True)
            db.add_all([self.admin, self.student, self.other])
            db.commit()

            self.job = Job(
                title="Synthetic role", description="Synthetic description", minimum_score=60,
                required_skills="Python", optional_skills="", active=True, created_by=self.admin.id,
            )
            db.add(self.job)
            db.commit()
            self.application = Application(student_id=self.student.id, job_id=self.job.id)
            db.add(self.application)
            db.commit()

            self.interview = InterviewSession(
                application_id=self.application.id,
                candidate_id=self.student.id,
                created_by=self.admin.id,
                interview_type="technical",
                scheduled_at=datetime.utcnow(),
                duration_minutes=30,
                grace_minutes=3,
                status="in_progress",
                started_at=datetime.utcnow(),
                video_consent_at=datetime.utcnow(),
                context_json=json.dumps({"coverage_targets": []}),
            )
            db.add(self.interview)
            db.commit()
            self.turn = InterviewTurn(
                session_id=self.interview.id,
                sequence=1,
                question="Explain a synthetic project.",
                competency="Reasoning",
                coverage_json="[]",
            )
            db.add(self.turn)
            db.commit()

            self.practice_exam, self.practice_attempt, self.practice_question = self._make_attempt(
                db, is_practice=True, title="Synthetic practice"
            )
            self.assigned_exam, self.assigned_attempt, _ = self._make_attempt(
                db, is_practice=False, title="Synthetic assigned assessment"
            )

        self.admin_headers = self._headers(self.admin)
        self.student_headers = self._headers(self.student)
        self.other_headers = self._headers(self.other)

    def tearDown(self):
        main.app.dependency_overrides.pop(get_db, None)
        self.client.close()
        self.engine.dispose()

    @staticmethod
    def _headers(user):
        return {"Authorization": f"Bearer {token_for(user)}"}

    def _make_attempt(self, db, *, is_practice, title):
        exam = AssessmentExam(
            title=title,
            description="Synthetic assessment",
            assessment_type="practice" if is_practice else "technical",
            status="published",
            duration_minutes=30,
            passing_marks=0,
            attempt_limit=1,
            answer_release="immediate",
            audience="all",
            audience_data="{}",
            is_practice=is_practice,
            created_by=self.admin.id,
        )
        db.add(exam)
        db.commit()
        mapping = AssessmentExamQuestion(
            exam_id=exam.id,
            question_id=None,
            position=1,
            snapshot_json=json.dumps({
                "prompt": "Synthetic question",
                "question_type": "short_answer",
                "correct_answer": "A",
                "explanation": "Synthetic explanation",
                "concept": "Synthetic concept",
                "marks": 1,
                "negative_marks": 0,
                "tolerance": 0,
            }),
        )
        db.add(mapping)
        db.commit()
        attempt = AssessmentAttempt(
            exam_id=exam.id,
            user_id=self.student.id,
            status="in_progress",
            started_at=datetime.utcnow(),
            max_marks=1,
            result_json="{}",
        )
        db.add(attempt)
        db.commit()
        return exam, attempt, mapping

    def test_missing_authentication_is_denied(self):
        self.assertEqual(self.client.get(f"/api/interviews/{self.interview.id}").status_code, 401)
        self.assertEqual(self.client.get(f"/api/assessments/attempts/{self.practice_attempt.id}").status_code, 401)
        self.assertEqual(self.client.get("/api/assessments/exams").status_code, 401)

    def test_student_can_access_own_interview_but_other_student_is_denied(self):
        own = self.client.get(f"/api/interviews/{self.interview.id}", headers=self.student_headers)
        self.assertEqual(own.status_code, 200, own.text)
        self.assertEqual(own.json()["candidate_id"], self.student.id)

        denied = self.client.get(f"/api/interviews/{self.interview.id}", headers=self.other_headers)
        self.assertEqual(denied.status_code, 403, denied.text)

    def test_admin_candidate_interview_actions_are_denied(self):
        session_path = f"/api/interviews/{self.interview.id}"
        requests = [
            self.client.post(f"{session_path}/start", headers=self.admin_headers, json={"video_consent": True}),
            self.client.post(f"{session_path}/resume", headers=self.admin_headers),
            self.client.post(f"{session_path}/question", headers=self.admin_headers),
            self.client.post(f"{session_path}/answer", headers=self.admin_headers, json={"question_id": self.turn.id, "answer": "Synthetic"}),
            self.client.post(f"{session_path}/events", headers=self.admin_headers, json={"events": ["page_hidden"]}),
            self.client.post(f"{session_path}/complete", headers=self.admin_headers),
            self.client.post(f"{session_path}/recording", headers=self.admin_headers, files={"file": ("synthetic.webm", b"synthetic", "video/webm")}),
        ]
        self.assertEqual([response.status_code for response in requests], [403] * len(requests))
        with self.Session() as db:
            self.assertIsNone(db.get(InterviewTurn, self.turn.id).answer)
            self.assertEqual(db.query(InterviewEvent).filter_by(session_id=self.interview.id).count(), 0)

    def test_student_can_use_own_candidate_question_and_answer_actions(self):
        question = self.client.post(f"/api/interviews/{self.interview.id}/question", headers=self.student_headers)
        self.assertEqual(question.status_code, 200, question.text)
        self.assertEqual(question.json()["question_id"], self.turn.id)
        with patch("app.interview_api.evaluate_answer", return_value={
            "score": 80, "confidence": "medium", "evidence": [], "strengths": [],
            "improvements": [], "follow_up_needed": False, "follow_up_reason": "", "human_review": False,
        }):
            answer = self.client.post(
                f"/api/interviews/{self.interview.id}/answer",
                headers=self.student_headers,
                json={"question_id": self.turn.id, "answer": "Synthetic answer"},
            )
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertTrue(answer.json()["saved"])

    def test_admin_can_review_interview_but_other_student_cannot_mutate_it(self):
        detail = self.client.get(f"/api/interviews/{self.interview.id}", headers=self.admin_headers)
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertIn("turns", detail.json())

        review = self.client.put(
            f"/api/interviews/{self.interview.id}/review",
            headers=self.admin_headers,
            json={"notes": "Synthetic review note"},
        )
        self.assertEqual(review.status_code, 200, review.text)

        denied = self.client.post(
            f"/api/interviews/{self.interview.id}/answer",
            headers=self.other_headers,
            json={"question_id": self.turn.id, "answer": "Synthetic forged answer"},
        )
        self.assertEqual(denied.status_code, 403, denied.text)

    def test_student_can_read_own_practice_attempt_but_other_student_cannot(self):
        own = self.client.get(f"/api/assessments/attempts/{self.practice_attempt.id}", headers=self.student_headers)
        self.assertEqual(own.status_code, 200, own.text)
        self.assertEqual(own.json()["id"], self.practice_attempt.id)

        denied = self.client.get(f"/api/assessments/attempts/{self.practice_attempt.id}", headers=self.other_headers)
        self.assertEqual(denied.status_code, 404, denied.text)

    def test_admin_cannot_access_practice_attempt_or_analytics(self):
        attempt = self.client.get(f"/api/assessments/attempts/{self.practice_attempt.id}", headers=self.admin_headers)
        analytics = self.client.get(
            f"/api/assessments/admin/exams/{self.practice_exam.id}/analytics",
            headers=self.admin_headers,
        )
        self.assertEqual(attempt.status_code, 404, attempt.text)
        self.assertEqual(analytics.status_code, 404, analytics.text)

        listed = self.client.get("/api/assessments/admin/attempts", headers=self.admin_headers)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertNotIn(self.practice_attempt.id, [row["attempt_id"] for row in listed.json()])

    def test_admin_retains_assessment_management_and_assigned_attempt_review(self):
        exams = self.client.get("/api/assessments/exams", headers=self.admin_headers)
        self.assertEqual(exams.status_code, 200, exams.text)
        created = self.client.post(
            "/api/assessments/subjects",
            headers=self.admin_headers,
            json={"name": "Synthetic subject", "category": "Technical", "description": "HTTP test"},
        )
        self.assertEqual(created.status_code, 200, created.text)

        review = self.client.get(
            f"/api/assessments/attempts/{self.assigned_attempt.id}",
            headers=self.admin_headers,
        )
        self.assertEqual(review.status_code, 200, review.text)

    def test_request_body_cannot_forge_attempt_or_interview_ownership(self):
        forged_answer = self.client.put(
            f"/api/assessments/attempts/{self.practice_attempt.id}/questions/{self.practice_question.id}",
            headers=self.other_headers,
            json={"answer": "A", "user_id": self.student.id},
        )
        self.assertEqual(forged_answer.status_code, 404, forged_answer.text)

        forged_interview = self.client.post(
            f"/api/interviews/{self.interview.id}/answer",
            headers=self.other_headers,
            json={"question_id": self.turn.id, "answer": "Forged", "candidate_id": self.student.id},
        )
        self.assertEqual(forged_interview.status_code, 403, forged_interview.text)


if __name__ == "__main__":
    unittest.main()
