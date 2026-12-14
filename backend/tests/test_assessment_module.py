import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.assessment_api import (
    AnswerInput,
    ExamInput,
    QuestionInput,
    ai_generate_questions,
    create_exam,
    create_practice,
    create_question,
    exam_analytics,
    get_attempt,
    publish_exam,
    release_exam_answers,
    save_answer,
    start_exam,
    submit_attempt,
)
from app.assessment_models import AssessmentExam, AssessmentQuestion, AssessmentSubject, AssessmentTopic
from app.database import Base, User


class AssessmentModuleTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.Session()
        self.admin = User(name="Assessment Admin", email="assessment.admin@example.test", password_hash="x", role="admin")
        self.student = User(name="Assessment Student", email="assessment.student@example.test", password_hash="x", role="student", register_number="AS-1")
        self.other_student = User(name="Other Student", email="assessment.other@example.test", password_hash="x", role="student", register_number="AS-2")
        self.db.add_all([self.admin, self.student, self.other_student]); self.db.commit()
        self.subject = AssessmentSubject(name="Test Subject", category="Technical")
        self.db.add(self.subject); self.db.commit()
        self.topic = AssessmentTopic(name="Core Concepts", subject_id=self.subject.id)
        self.db.add(self.topic); self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def create_question(self, prompt="Which option is correct?", answer="A", explanation="Option A is correct."):
        return create_question(QuestionInput(
            prompt=prompt, category="Technical", subject_id=self.subject.id, topic_id=self.topic.id,
            difficulty="easy", question_type="single_choice",
            options=[{"id": "A", "text": "Correct"}, {"id": "B", "text": "Incorrect"}],
            correct_answer=answer, explanation=explanation, concept="Core concepts", marks=2, negative_marks=0.5,
        ), self.db, self.admin)

    def create_exam(self, question_id, release="immediate", attempts=1):
        return create_exam(ExamInput(
            title="Technical Fundamentals", assessment_type="technical", duration_minutes=30,
            passing_marks=1, attempt_limit=attempts, answer_release=release,
            audience="all", question_ids=[question_id],
        ), self.db, self.admin)

    def test_publish_start_save_submit_and_review_flow(self):
        question = self.create_question()
        exam = self.create_exam(question["id"])
        published = publish_exam(exam["id"], self.db, self.admin)
        self.assertEqual(published["status"], "published")

        attempt = start_exam(exam["id"], self.db, self.student)
        self.assertEqual(attempt["status"], "in_progress")
        self.assertNotIn("correct_answer", attempt["questions"][0])
        exam_question_id = attempt["questions"][0]["exam_question_id"]
        save_answer(attempt["id"], exam_question_id, AnswerInput(answer="A", seconds_spent=18), self.db, self.student)
        result = submit_attempt(attempt["id"], self.db, self.student)

        self.assertEqual(result["score"], 2)
        self.assertEqual(result["percentage"], 100)
        self.assertEqual(result["correct_count"], 1)
        self.assertTrue(result["answers_released"])
        self.assertEqual(result["questions"][0]["correct_answer"], "A")
        self.assertEqual(result["questions"][0]["explanation"], "Option A is correct.")
        self.assertEqual(result["result"]["topic_breakdown"][0]["name"], "Core Concepts")

    def test_wrong_answer_applies_negative_marks_and_counts_failed_topic(self):
        question = self.create_question()
        exam = self.create_exam(question["id"])
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        save_answer(attempt["id"], attempt["questions"][0]["exam_question_id"], AnswerInput(answer="B"), self.db, self.student)
        result = submit_attempt(attempt["id"], self.db, self.student)
        self.assertEqual(result["incorrect_count"], 1)
        self.assertEqual(result["score"], 0)
        self.assertIn("Core Concepts", result["result"]["weak_topics"])

    def test_manual_answer_release_hides_keys_until_admin_releases(self):
        question = self.create_question()
        exam = self.create_exam(question["id"], release="manual")
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        save_answer(attempt["id"], attempt["questions"][0]["exam_question_id"], AnswerInput(answer="A"), self.db, self.student)
        result = submit_attempt(attempt["id"], self.db, self.student)
        self.assertFalse(result["answers_released"])
        self.assertNotIn("correct_answer", result["questions"][0])
        released = release_exam_answers(exam["id"], self.db, self.admin)
        self.assertIn("released", released["message"])
        result = get_attempt(attempt["id"], self.db, self.student)
        self.assertTrue(result["answers_released"])
        self.assertEqual(result["questions"][0]["correct_answer"], "A")

    def test_student_cannot_read_another_students_attempt(self):
        question = self.create_question()
        exam = self.create_exam(question["id"])
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        with self.assertRaises(HTTPException) as denied:
            get_attempt(attempt["id"], self.db, self.other_student)
        self.assertEqual(denied.exception.status_code, 404)

    def test_question_edits_do_not_mutate_published_exam_snapshot(self):
        question = self.create_question()
        exam = self.create_exam(question["id"])
        publish_exam(exam["id"], self.db, self.admin)
        stored = self.db.get(AssessmentQuestion, question["id"])
        stored.prompt = "Edited question after publication?"
        stored.correct_answer_json = '"B"'
        stored.version += 1
        self.db.commit()
        attempt = start_exam(exam["id"], self.db, self.student)
        self.assertEqual(attempt["questions"][0]["prompt"], "Which option is correct?")

    def test_attempt_limit_and_analytics_use_persisted_results(self):
        question = self.create_question()
        exam = self.create_exam(question["id"], attempts=1)
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        save_answer(attempt["id"], attempt["questions"][0]["exam_question_id"], AnswerInput(answer="A"), self.db, self.student)
        submit_attempt(attempt["id"], self.db, self.student)
        with self.assertRaises(HTTPException) as limit:
            start_exam(exam["id"], self.db, self.student)
        self.assertEqual(limit.exception.status_code, 409)
        report = exam_analytics(exam["id"], self.db, self.admin)
        self.assertEqual(report["started"], 1)
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["passed"], 1)
        self.assertEqual(report["question_stats"][0]["correct"], 1)

    def test_practice_exam_is_separate_from_official_assessments(self):
        self.create_question()
        attempt = create_practice({
            "subject_id": self.subject.id, "difficulty": "easy", "question_count": 1,
            "duration_minutes": 10,
        }, self.db, self.student)
        practice_exam = self.db.get(AssessmentExam, attempt["exam_id"])
        self.assertTrue(practice_exam.is_practice)
        self.assertEqual(practice_exam.status, "published")
        self.assertEqual(self.db.query(AssessmentExam).filter_by(is_practice=False).count(), 0)

    def test_ai_generation_failure_is_explicit_when_unconfigured(self):
        question = self.create_question()
        try:
            with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
                with self.assertRaises(HTTPException) as unavailable:
                    ai_generate_questions({"subject": "Test Subject", "topic": "Core Concepts", "count": 1}, self.db, self.admin)
            self.assertEqual(unavailable.exception.status_code, 503)
        finally:
            self.db.query(AssessmentQuestion).filter_by(id=question["id"]).delete()
            self.db.commit()


if __name__ == "__main__":
    unittest.main()
