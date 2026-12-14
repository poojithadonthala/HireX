"""Route-level authorization regression tests for Stage 1.

Importing ``app`` creates/migrates/seeds the SQLite DB beside the source. Run
this module only from a disposable backend copy, never from the workspace.
"""

import asyncio
import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ.setdefault("HIREX_SECRET", "stage1-isolated-test-secret")

from fastapi import HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from app.assessment_api import (
    AnswerInput as AssessmentAnswerInput,
    admin_attempts,
    exam_analytics,
    get_attempt,
    save_answer,
    submit_attempt,
)
from app.assessment_models import AssessmentAttempt, AssessmentExam, AssessmentExamQuestion
from app.auth import current_user, oauth
from app.database import Application, Base, Job, User
from app.interview_api import (
    AnswerInput as InterviewAnswerInput,
    EventsInput,
    answer,
    complete,
    get_interview,
    question,
    record_events,
)
from app.interview_models import InterviewEvent, InterviewSession, InterviewTurn


class Stage1AuthorizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(cls.engine)
        cls.TestSession = sessionmaker(bind=cls.engine, autoflush=False, autocommit=False)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        self.db = self.TestSession()
        self.admin = User(name="Stage Admin", email="admin@example.test", password_hash="x", role="admin")
        self.student = User(name="Stage Student", email="student@example.test", password_hash="x", role="student")
        self.other = User(name="Other Student", email="other@example.test", password_hash="x", role="student")
        self.db.add_all([self.admin, self.student, self.other])
        self.db.commit()

        self.job = Job(
            title="Synthetic role", description="Synthetic description", minimum_score=60,
            required_skills="Python", optional_skills="", active=True, created_by=self.admin.id,
        )
        self.db.add(self.job)
        self.db.commit()
        self.application = Application(student_id=self.student.id, job_id=self.job.id)
        self.db.add(self.application)
        self.db.commit()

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
            context_json="{}",
        )
        self.db.add(self.interview)
        self.db.commit()
        self.turn = InterviewTurn(
            session_id=self.interview.id,
            sequence=1,
            question="Explain a synthetic project.",
            competency="Reasoning",
            coverage_json="[]",
        )
        self.db.add(self.turn)
        self.db.commit()

        self.practice_exam, self.practice_attempt, self.practice_mapping = self._make_attempt(
            is_practice=True, owner_id=self.student.id, title="Practice"
        )
        self.assigned_exam, self.assigned_attempt, _ = self._make_attempt(
            is_practice=False, owner_id=self.student.id, title="Assigned"
        )

    def tearDown(self):
        self.db.query(InterviewSession).delete()
        self.db.query(AssessmentAttempt).delete()
        self.db.query(AssessmentExamQuestion).delete()
        self.db.query(AssessmentExam).delete()
        self.db.query(InterviewTurn).delete()
        self.db.query(InterviewEvent).delete()
        self.db.query(Application).delete()
        self.db.query(Job).delete()
        self.db.query(User).delete()
        self.db.commit()
        self.db.close()

    def _make_attempt(self, *, is_practice: bool, owner_id: int, title: str):
        exam = AssessmentExam(
            title=title,
            description="Synthetic test assessment",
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
        self.db.add(exam)
        self.db.commit()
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
        self.db.add(mapping)
        self.db.commit()
        attempt = AssessmentAttempt(
            exam_id=exam.id,
            user_id=owner_id,
            status="in_progress",
            started_at=datetime.utcnow(),
            max_marks=1,
            result_json="{}",
        )
        self.db.add(attempt)
        self.db.commit()
        return exam, attempt, mapping

    def test_missing_and_invalid_authentication_are_rejected(self):
        request = Request({
            "type": "http", "method": "GET", "scheme": "http", "path": "/private",
            "headers": [], "query_string": b"", "server": ("test", 80),
            "client": ("test", 1234),
        })
        with self.assertRaises(HTTPException) as missing:
            asyncio.run(oauth(request))
        self.assertEqual(missing.exception.status_code, 401)
        with self.assertRaises(HTTPException) as invalid:
            current_user(token="invalid-token", db=self.db)
        self.assertEqual(invalid.exception.status_code, 401)

    def test_interview_owner_can_read_and_complete_own_session(self):
        own = get_interview(self.interview.id, self.db, self.student)
        self.assertEqual(own["candidate_id"], self.student.id)

        self.assertEqual(record_events(
            self.interview.id, EventsInput(events=["page_hidden"]), self.db, self.student,
        )["saved"], True)
        self.assertEqual(self.db.query(InterviewEvent).filter_by(session_id=self.interview.id).count(), 1)

        with patch("app.interview_api.evaluate_answer", return_value={
            "score": 80, "confidence": "medium", "evidence": [], "strengths": [],
            "improvements": [], "follow_up_needed": False, "follow_up_reason": "", "human_review": False,
        }) as evaluate:
            saved = answer(
                self.interview.id,
                InterviewAnswerInput(question_id=self.turn.id, answer="A synthetic answer"),
                self.db,
                self.student,
            )
        self.assertTrue(saved["saved"])
        evaluate.assert_called_once()

        completed = complete(self.interview.id, self.db, self.student)
        self.assertEqual(completed["status"], "completed")

    def test_interview_owner_can_generate_question(self):
        self.turn.answer = "A completed synthetic answer"
        self.db.commit()
        with patch("app.interview_api.next_question", return_value={
            "question": "Describe your synthetic approach.",
            "competency": "Reasoning",
            "rationale": "Synthetic test",
            "coverage": [],
        }) as generate:
            response = question(self.interview.id, self.db, self.student)
        self.assertEqual(response["question"], "Describe your synthetic approach.")
        generate.assert_called_once()

    def test_other_student_cannot_read_or_mutate_interview(self):
        with self.assertRaises(HTTPException) as denied_read:
            get_interview(self.interview.id, self.db, self.other)
        self.assertEqual(denied_read.exception.status_code, 403)

        with patch("app.interview_api.next_question") as generate:
            with self.assertRaises(HTTPException) as denied_question:
                question(self.interview.id, self.db, self.other)
            generate.assert_not_called()
        self.assertEqual(denied_question.exception.status_code, 403)

        for action in (
            lambda: answer(self.interview.id, InterviewAnswerInput(question_id=self.turn.id, answer="forged"), self.db, self.other),
            lambda: record_events(self.interview.id, EventsInput(events=["page_hidden"]), self.db, self.other),
            lambda: complete(self.interview.id, self.db, self.other),
        ):
            with self.assertRaises(HTTPException) as denied:
                action()
            self.assertEqual(denied.exception.status_code, 403)
        self.assertIsNone(self.db.get(InterviewTurn, self.turn.id).answer)
        self.assertEqual(self.db.query(InterviewEvent).filter_by(session_id=self.interview.id).count(), 0)

    def test_admin_cannot_invoke_candidate_interview_actions_but_can_review(self):
        detail = get_interview(self.interview.id, self.db, self.admin)
        self.assertIn("turns", detail)

        with patch("app.interview_api.next_question") as generate:
            with self.assertRaises(HTTPException) as denied_question:
                question(self.interview.id, self.db, self.admin)
            generate.assert_not_called()
        self.assertEqual(denied_question.exception.status_code, 403)

        actions = (
            lambda: answer(self.interview.id, InterviewAnswerInput(question_id=self.turn.id, answer="admin supplied"), self.db, self.admin),
            lambda: record_events(self.interview.id, EventsInput(events=["page_hidden"]), self.db, self.admin),
            lambda: complete(self.interview.id, self.db, self.admin),
        )
        for action in actions:
            with self.assertRaises(HTTPException) as denied:
                action()
            self.assertEqual(denied.exception.status_code, 403)
        self.assertIsNone(self.db.get(InterviewTurn, self.turn.id).answer)
        self.assertEqual(self.db.query(InterviewEvent).filter_by(session_id=self.interview.id).count(), 0)

    def test_nonexistent_interview_is_not_found_for_student(self):
        with self.assertRaises(HTTPException) as missing:
            get_interview("not-a-real-session", self.db, self.student)
        self.assertEqual(missing.exception.status_code, 404)

    def test_practice_attempt_is_student_owner_only_and_body_cannot_change_owner(self):
        own = get_attempt(self.practice_attempt.id, self.db, self.student)
        self.assertEqual(own["id"], self.practice_attempt.id)

        with self.assertRaises(HTTPException) as denied_read:
            get_attempt(self.practice_attempt.id, self.db, self.other)
        self.assertEqual(denied_read.exception.status_code, 404)

        # Pydantic ignores the extra user_id; the authenticated user remains authoritative.
        forged = AssessmentAnswerInput(answer="forged", user_id=self.student.id)
        with self.assertRaises(HTTPException) as denied_write:
            save_answer(self.practice_attempt.id, self.practice_mapping.id, forged, self.db, self.other)
        self.assertEqual(denied_write.exception.status_code, 404)

        owned = AssessmentAnswerInput(answer="A", user_id=self.other.id)
        self.assertTrue(save_answer(
            self.practice_attempt.id, self.practice_mapping.id, owned, self.db, self.student,
        )["saved"])

    def test_admin_cannot_read_practice_attempt_or_analytics(self):
        with self.assertRaises(HTTPException) as denied_attempt:
            get_attempt(self.practice_attempt.id, self.db, self.admin)
        self.assertEqual(denied_attempt.exception.status_code, 404)
        with self.assertRaises(HTTPException) as denied_analytics:
            exam_analytics(self.practice_exam.id, self.db, self.admin)
        self.assertEqual(denied_analytics.exception.status_code, 404)
        rows = admin_attempts(db=self.db, user=self.admin)
        self.assertTrue(all(row["exam_id"] != self.practice_exam.id for row in rows))

    def test_admin_can_review_assigned_attempt_but_cannot_submit_for_student(self):
        detail = get_attempt(self.assigned_attempt.id, self.db, self.admin)
        self.assertEqual(detail["id"], self.assigned_attempt.id)
        rows = admin_attempts(exam_id=self.assigned_exam.id, db=self.db, user=self.admin)
        self.assertEqual(len(rows), 1)
        with self.assertRaises(HTTPException) as denied_submit:
            submit_attempt(self.assigned_attempt.id, self.db, self.admin)
        self.assertEqual(denied_submit.exception.status_code, 403)

    def test_student_cannot_submit_another_students_attempt(self):
        with self.assertRaises(HTTPException) as denied:
            submit_attempt(self.assigned_attempt.id, self.db, self.other)
        self.assertEqual(denied.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
