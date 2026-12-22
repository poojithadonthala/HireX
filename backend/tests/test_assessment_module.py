import asyncio
import csv
import io
import json
import unittest
from datetime import datetime, timedelta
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
    download_assessment_report,
    exam_analytics,
    get_attempt,
    publish_exam,
    release_exam_answers,
    save_answer,
    start_exam,
    submit_attempt,
)
from app.assessment_models import AssessmentAttempt, AssessmentExam, AssessmentQuestion, AssessmentSubject, AssessmentTopic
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

    def create_exam(self, question_id, release="immediate", attempts=1, passing_marks=1, ends_at=None):
        return create_exam(ExamInput(
            title="Technical Fundamentals", assessment_type="technical", duration_minutes=30,
            passing_marks=passing_marks, attempt_limit=attempts, answer_release=release, ends_at=ends_at,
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

    def finish(self, exam, answer, student=None):
        student = student or self.student
        attempt = start_exam(exam["id"], self.db, student)
        save_answer(attempt["id"], attempt["questions"][0]["exam_question_id"], AnswerInput(answer=answer), self.db, student)
        return submit_attempt(attempt["id"], self.db, student)

    def test_a_test_without_a_passing_mark_is_neither_passed_nor_failed(self):
        exam = self.create_exam(self.create_question()["id"], passing_marks=0)
        publish_exam(exam["id"], self.db, self.admin)
        result = self.finish(exam, "B")
        self.assertEqual((result["score"], result["result"]["passed"]), (0, None))
        report = exam_analytics(exam["id"], self.db, self.admin)
        self.assertEqual((report["completed"], report["passed"], report["failed"], report["pass_percentage"]), (1, 0, 0, None))
        self.assertIsNone(report["attempts"][0]["passed"])

    def test_a_passing_mark_still_decides_pass_and_fail(self):
        exam = self.create_exam(self.create_question()["id"], passing_marks=2)
        publish_exam(exam["id"], self.db, self.admin)
        self.assertIs(self.finish(exam, "A")["result"]["passed"], True)
        self.assertIs(self.finish(exam, "B", self.other_student)["result"]["passed"], False)
        report = exam_analytics(exam["id"], self.db, self.admin)
        self.assertEqual((report["passed"], report["failed"], report["pass_percentage"]), (1, 1, 50.0))

    def test_an_attempt_closed_late_counts_only_the_time_the_test_allowed(self):
        exam = self.create_exam(self.create_question()["id"])
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        row = self.db.get(AssessmentAttempt, attempt["id"])
        row.started_at = datetime.utcnow() - timedelta(minutes=1358)
        self.db.commit()
        late = get_attempt(attempt["id"], self.db, self.student)
        self.assertEqual((late["status"], late["time_taken_seconds"], late["result"]["time_taken_seconds"]), ("submitted", 1800, 1800))

    def test_the_closing_time_limits_the_time_used_too(self):
        exam = self.create_exam(self.create_question()["id"], ends_at=(datetime.utcnow() + timedelta(hours=1)).isoformat())
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        started = datetime.utcnow() - timedelta(minutes=50)
        self.db.get(AssessmentAttempt, attempt["id"]).started_at = started
        self.db.get(AssessmentExam, exam["id"]).ends_at = started + timedelta(minutes=10)
        self.db.commit()
        self.assertEqual(get_attempt(attempt["id"], self.db, self.student)["time_taken_seconds"], 600)

    def test_a_normal_attempt_keeps_its_real_time(self):
        exam = self.create_exam(self.create_question()["id"])
        publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        self.db.get(AssessmentAttempt, attempt["id"]).started_at = datetime.utcnow() - timedelta(minutes=12)
        self.db.commit()
        self.assertAlmostEqual(submit_attempt(attempt["id"], self.db, self.student)["time_taken_seconds"], 720, delta=5)

    def test_results_saved_with_the_old_rules_are_corrected_when_shown(self):
        exam = self.create_exam(self.create_question()["id"], passing_marks=0)
        publish_exam(exam["id"], self.db, self.admin)
        attempt = self.finish(exam, "B")
        row = self.db.get(AssessmentAttempt, attempt["id"])
        saved = json.loads(row.result_json) | {"passed": True, "time_taken_seconds": 81480}
        row.time_taken_seconds, row.result_json = 81480, json.dumps(saved)
        self.db.commit()
        for viewer in (self.student, self.admin):
            shown = get_attempt(attempt["id"], self.db, viewer)
            self.assertEqual((shown["time_taken_seconds"], shown["result"]["time_taken_seconds"], shown["result"]["passed"]), (1800, 1800, None))
            self.assertFalse([key for key in shown["result"] if key.startswith("_")])
        self.assertEqual(exam_analytics(exam["id"], self.db, self.admin)["attempts"][0]["time_taken_seconds"], 1800)
        self.db.refresh(row)
        self.assertEqual(row.time_taken_seconds, 81480)

    def test_the_results_file_leaves_pass_or_fail_empty_when_there_is_no_result(self):
        for passing_marks, expected in ((0, ""), (2, "Fail")):
            exam = self.create_exam(self.create_question(prompt=f"Synthetic question for mark {passing_marks}?")["id"], passing_marks=passing_marks)
            publish_exam(exam["id"], self.db, self.admin)
            self.finish(exam, "B")
            start_exam(exam["id"], self.db, self.other_student)
            rows = list(csv.reader(io.StringIO(self.read(download_assessment_report(exam["id"], self.db, self.admin)))))
            self.assertEqual({row[4]: row[-1] for row in rows[1:]}, {"submitted": expected, "in_progress": ""})

    @staticmethod
    def read(response):
        async def collect():
            return "".join([part if isinstance(part, str) else part.decode() async for part in response.body_iterator])
        return asyncio.run(collect())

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
