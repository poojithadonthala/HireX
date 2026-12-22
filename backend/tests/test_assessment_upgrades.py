"""Coding questions (Judge0), adaptive difficulty and test monitoring."""
import base64
import io
import json
import os
import unittest
from datetime import timedelta
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from fastapi.testclient import TestClient

from app import assessment_api, main
from app.auth import token_for
from app.assessment_api import (
    AnswerInput,
    CodeRunInput,
    ExamInput,
    ManualGradeInput,
    MonitoringEventInput,
    MonitoringEventsInput,
    QuestionInput,
    assessment_capabilities,
    create_exam,
    create_practice,
    create_question,
    get_attempt,
    grade_descriptive,
    next_adaptive_question,
    publish_exam,
    recheck_code,
    record_monitoring_events,
    run_sample_tests,
    save_answer,
    start_exam,
    submit_attempt,
)
from app.assessment_models import AssessmentAttempt, AssessmentSubject, AssessmentTopic
from app.database import Base, User, get_db
from app.services import code_runner

JUDGE0 = {"HIREX_JUDGE0_URL": "http://judge0.test:2358"}
NO_JUDGE0 = {"HIREX_JUDGE0_URL": ""}


class FakeResponse:
    def __init__(self, payload):
        self.raw = json.dumps(payload).encode("utf-8")

    def read(self, _limit=None):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def b64(value):
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


class CodeRunnerTests(unittest.TestCase):
    def test_compares_normalized_output_hides_hidden_tests_and_sends_safe_request(self):
        sent = []

        def opener(request, timeout):
            body = json.loads(request.data.decode("utf-8"))
            sent.append((request, body))
            stdin = base64.b64decode(body["stdin"]).decode("utf-8")
            output = {"1 2": "3\r\n", "5 7": "12  \n\n", "2 2": "5"}[stdin]
            return FakeResponse({"status": {"id": 3}, "stdout": b64(output), "time": "0.01"})

        tests = [
            {"input": "1 2", "expected_output": "3", "hidden": False},
            {"input": "5 7", "expected_output": "12", "hidden": True},
            {"input": "2 2", "expected_output": "4", "hidden": True},
        ]
        with patch.dict(os.environ, JUDGE0 | {"HIREX_JUDGE0_AUTH_TOKEN": "synthetic-token"}):
            result = code_runner.run_tests("python", "print(sum(map(int, input().split())))", tests, opener=opener, sleeper=lambda _s: None)
        self.assertEqual((result["passed"], result["total"]), (2, 3))
        self.assertEqual(result["results"][0]["output"], "3\r\n")
        self.assertNotIn("input", result["results"][1])
        self.assertNotIn("output", result["results"][2])
        self.assertEqual(result["results"][2]["status"], "Wrong output")
        request, body = sent[0]
        self.assertIn("/submissions?base64_encoded=true&wait=true", request.full_url)
        self.assertEqual(request.get_header("X-auth-token"), "synthetic-token")
        self.assertEqual(body["language_id"], 71)
        self.assertFalse(body["enable_network"])

    def test_compile_error_stops_remaining_tests_and_polls_queued_runs(self):
        calls = []

        def opener(request, timeout):
            calls.append(request.get_method())
            if request.get_method() == "POST":
                return FakeResponse({"status": {"id": 1}, "token": "abc"})
            return FakeResponse({"status": {"id": 6}, "compile_output": b64("error: expected ';'")})

        tests = [{"input": "", "expected_output": "1"}, {"input": "", "expected_output": "2", "hidden": True}]
        with patch.dict(os.environ, JUDGE0):
            result = code_runner.run_tests("cpp", "int main(){}", tests, opener=opener, sleeper=lambda _s: None)
        self.assertEqual(calls, ["POST", "GET"])
        self.assertEqual(result["results"][0]["status"], "Compilation error")
        self.assertIn("expected", result["results"][0]["compile_output"])
        self.assertEqual(result["results"][1]["status"], "Not run (compilation failed)")
        self.assertEqual(result["passed"], 0)

    def test_busy_runner_refuses_instead_of_queueing_forever(self):
        def never_called(request, timeout):
            raise AssertionError("Judge0 must not be called while every run slot is taken")

        taken = [code_runner._run_slots.acquire(blocking=False) for _ in range(code_runner.MAX_CONCURRENT_RUNS)]
        try:
            self.assertTrue(all(taken))
            with patch.dict(os.environ, JUDGE0), self.assertRaises(code_runner.CodeRunnerUnavailable) as busy:
                code_runner.run_tests("python", "print(1)", [{"input": "", "expected_output": "1"}], opener=never_called, wait_seconds=0)
            self.assertIn("busy", str(busy.exception))
        finally:
            for _ in taken:
                code_runner._run_slots.release()

    def test_unconfigured_or_unreachable_runner_raises_instead_of_grading(self):
        with patch.dict(os.environ, NO_JUDGE0):
            self.assertFalse(code_runner.runner_configured())
            with self.assertRaises(code_runner.CodeRunnerUnavailable):
                code_runner.run_tests("python", "print(1)", [{"input": "", "expected_output": "1"}])

        def broken(request, timeout):
            raise OSError("connection refused")

        with patch.dict(os.environ, JUDGE0), self.assertRaises(code_runner.CodeRunnerUnavailable):
            code_runner.run_tests("python", "print(1)", [{"input": "", "expected_output": "1"}], opener=broken)


class AssessmentUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)()
        self.admin = User(name="Upgrade Admin", email="upgrade.admin@example.test", password_hash="x", role="admin")
        self.student = User(name="Upgrade Student", email="upgrade.student@example.test", password_hash="x", role="student", register_number="UP-1")
        self.other = User(name="Other Student", email="upgrade.other@example.test", password_hash="x", role="student", register_number="UP-2")
        self.db.add_all([self.admin, self.student, self.other]); self.db.commit()
        self.subject = AssessmentSubject(name="Programming", category="Technical")
        self.db.add(self.subject); self.db.commit()
        self.topic = AssessmentTopic(name="Basics", subject_id=self.subject.id)
        self.db.add(self.topic); self.db.commit()
        assessment_api._last_code_run.clear()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    # ---------- helpers ----------
    def coding_question(self, prompt="Read two integers from one line and print their sum.", **changes):
        data = dict(
            prompt=prompt, category="Technical", subject_id=self.subject.id, topic_id=self.topic.id,
            difficulty="medium", question_type="coding", marks=4, explanation="Split the line, convert to integers and print a + b.",
            coding={"languages": ["python", "javascript"], "starter_code": {"python": "a, b = map(int, input().split())\n"}, "time_limit_seconds": 2},
            correct_answer={"test_cases": [
                {"input": "1 2", "expected_output": "3", "hidden": False},
                {"input": "5 7", "expected_output": "12", "hidden": True},
                {"input": "-4 4", "expected_output": "0", "hidden": True},
                {"input": "10 20", "expected_output": "30", "hidden": True},
            ]},
        )
        data.update(changes)
        return create_question(QuestionInput(**data), self.db, self.admin)

    def choice_question(self, prompt, difficulty, marks=1):
        return create_question(QuestionInput(
            prompt=prompt, category="Aptitude", subject_id=self.subject.id, topic_id=self.topic.id, difficulty=difficulty,
            question_type="single_choice", options=[{"id": "A", "text": "Right"}, {"id": "B", "text": "Wrong"}],
            correct_answer="A", explanation="A is right.", marks=marks,
        ), self.db, self.admin)

    def exam(self, question_ids, **changes):
        data = dict(title="Upgraded Test", duration_minutes=30, attempt_limit=1, answer_release="immediate", audience="all", question_ids=question_ids)
        data.update(changes)
        return create_exam(ExamInput(**data), self.db, self.admin)

    def published_coding_attempt(self):
        question = self.coding_question()
        exam = self.exam([question["id"]])
        with patch.dict(os.environ, JUDGE0):
            publish_exam(exam["id"], self.db, self.admin)
        attempt = start_exam(exam["id"], self.db, self.student)
        return exam, attempt, attempt["questions"][0]

    # ---------- coding questions ----------
    def test_coding_question_validation(self):
        with self.assertRaises(HTTPException) as no_language:
            self.coding_question(coding={"languages": []})
        self.assertIn("Choose at least one programming language for a coding question.", no_language.exception.detail["issues"])
        with self.assertRaises(HTTPException) as only_hidden:
            self.coding_question(prompt="Print the sum of two numbers given on one line.", correct_answer={"test_cases": [{"input": "1 1", "expected_output": "2", "hidden": True}]})
        self.assertIn("Add at least one sample test case that candidates can see.", only_hidden.exception.detail["issues"])
        with self.assertRaises(HTTPException) as bad:
            self.coding_question(prompt="Print the product of two numbers on one line.", negative_marks=1, coding={"languages": ["ruby"], "time_limit_seconds": 30},
                                 correct_answer={"test_cases": [{"input": "1", "expected_output": "", "hidden": False}]})
        issues = bad.exception.detail["issues"]
        self.assertIn("Unsupported programming language: ruby.", issues)
        self.assertIn("The time limit must be between 0.5 and 10 seconds.", issues)
        self.assertIn("Every test case needs an expected output.", issues)
        self.assertIn("Coding questions are marked by test cases passed and cannot use negative marks.", issues)

    def test_candidates_see_samples_and_starter_code_but_never_hidden_tests(self):
        _exam, attempt, question = self.published_coding_attempt()
        self.assertNotIn("correct_answer", question)
        self.assertEqual(question["coding"]["sample_tests"], [{"input": "1 2", "expected_output": "3"}])
        self.assertEqual(question["coding"]["test_count"], 4)
        self.assertIn("python", question["coding"]["starter_code"])
        dumped = json.dumps(attempt)
        for hidden_input in ("5 7", "-4 4", "10 20"):
            self.assertNotIn(hidden_input, dumped)

    def test_publishing_coding_test_requires_a_code_runner(self):
        exam = self.exam([self.coding_question()["id"]])
        with patch.dict(os.environ, NO_JUDGE0), self.assertRaises(HTTPException) as error:
            publish_exam(exam["id"], self.db, self.admin)
        self.assertTrue(any("HIREX_JUDGE0_URL" in issue for issue in error.exception.detail["issues"]))
        with patch.dict(os.environ, NO_JUDGE0):
            self.assertFalse(assessment_capabilities(self.student)["coding_available"])
        with patch.dict(os.environ, JUDGE0):
            self.assertTrue(assessment_capabilities(self.student)["coding_available"])
            self.assertEqual(publish_exam(exam["id"], self.db, self.admin)["status"], "published")

    def test_coding_answer_shape_is_validated(self):
        _exam, attempt, question = self.published_coding_attempt()
        with self.assertRaises(HTTPException) as wrong_language:
            save_answer(attempt["id"], question["exam_question_id"], AnswerInput(answer={"language": "java", "source": "class A{}"}), self.db, self.student)
        self.assertEqual(wrong_language.exception.status_code, 422)
        with self.assertRaises(HTTPException):
            save_answer(attempt["id"], question["exam_question_id"], AnswerInput(answer="print(1)"), self.db, self.student)
        saved = save_answer(attempt["id"], question["exam_question_id"], AnswerInput(answer={"language": "python", "source": "print(3)", "extra": 1}), self.db, self.student)
        self.assertTrue(saved["saved"])

    def test_submission_awards_marks_per_test_case_passed(self):
        _exam, attempt, question = self.published_coding_attempt()
        save_answer(attempt["id"], question["exam_question_id"], AnswerInput(answer={"language": "python", "source": "print(3)"}), self.db, self.student)
        seen = {}

        def fake_run(language, source, tests, time_limit, **_options):
            seen.update(language=language, tests=len(tests), hidden=sum(1 for test in tests if test["hidden"]))
            return {"language": language, "passed": 3, "total": 4, "results": [{"index": 1, "hidden": False, "passed": True, "status": "Ran successfully"}]}

        with patch.object(assessment_api, "run_tests", side_effect=fake_run):
            result = submit_attempt(attempt["id"], self.db, self.student)
        self.assertEqual(seen, {"language": "python", "tests": 4, "hidden": 3})
        self.assertEqual(result["status"], "submitted")
        self.assertEqual(result["score"], 3.0)
        self.assertEqual(result["questions"][0]["marks_awarded"], 3.0)
        self.assertFalse(result["questions"][0]["is_correct"])
        self.assertEqual(result["questions"][0]["evaluation"]["passed"], 3)
        # Released answers show students the sample tests only; hidden tests stay with recruiters.
        self.assertEqual(result["questions"][0]["correct_answer"], {"test_cases": [{"input": "1 2", "expected_output": "3", "hidden": False}], "hidden_count": 3})
        self.assertNotIn("5 7", json.dumps(result))
        review = get_attempt(attempt["id"], self.db, self.admin)
        self.assertEqual(len(review["questions"][0]["correct_answer"]["test_cases"]), 4)

    def test_runner_outage_leaves_answer_for_review_then_recheck_or_manual_mark(self):
        _exam, attempt, question = self.published_coding_attempt()
        save_answer(attempt["id"], question["exam_question_id"], AnswerInput(answer={"language": "python", "source": "print(3)"}), self.db, self.student)
        with patch.object(assessment_api, "run_tests", side_effect=code_runner.CodeRunnerUnavailable("The code runner could not be reached.")):
            result = submit_attempt(attempt["id"], self.db, self.student)
        self.assertEqual(result["status"], "pending_review")
        self.assertEqual(result["score"], 0)
        self.assertIn("could not be reached", result["questions"][0]["evaluation"]["error"])

        with patch.object(assessment_api, "run_tests", return_value={"language": "python", "passed": 4, "total": 4, "results": []}):
            checked = recheck_code(attempt["id"], question["exam_question_id"], self.db, self.admin)
        self.assertEqual(checked["status"], "submitted")
        self.assertEqual(checked["score"], 4.0)

        marked = grade_descriptive(attempt["id"], question["exam_question_id"], ManualGradeInput(marks_awarded=2, feedback="Edge cases missing."), self.db, self.admin)
        self.assertEqual(marked["score"], 2.0)

    def test_run_code_uses_only_visible_samples_and_is_limited(self):
        _exam, attempt, question = self.published_coding_attempt()
        eqid = question["exam_question_id"]
        captured = {}

        def fake_run(language, source, tests, time_limit, **_options):
            captured["tests"] = tests
            return {"language": language, "passed": 1, "total": 1, "results": []}

        with patch.object(assessment_api, "run_tests", side_effect=fake_run):
            run_sample_tests(attempt["id"], eqid, CodeRunInput(language="python", source="print(3)"), self.db, self.student)
            self.assertEqual(captured["tests"], [{"input": "1 2", "expected_output": "3", "hidden": False}])
            with self.assertRaises(HTTPException) as too_fast:
                run_sample_tests(attempt["id"], eqid, CodeRunInput(language="python", source="print(3)"), self.db, self.student)
            self.assertEqual(too_fast.exception.status_code, 429)
            with self.assertRaises(HTTPException) as not_allowed:
                run_sample_tests(attempt["id"], eqid, CodeRunInput(language="java", source="class A{}"), self.db, self.student)
            self.assertEqual(not_allowed.exception.status_code, 422)
            with self.assertRaises(HTTPException) as other:
                run_sample_tests(attempt["id"], eqid, CodeRunInput(language="python", source="print(3)"), self.db, self.other)
            self.assertEqual(other.exception.status_code, 404)
        assessment_api._last_code_run.clear()
        with patch.object(assessment_api, "run_tests", side_effect=code_runner.CodeRunnerUnavailable("down")), self.assertRaises(HTTPException) as down:
            run_sample_tests(attempt["id"], eqid, CodeRunInput(language="python", source="print(3)"), self.db, self.student)
        self.assertEqual(down.exception.status_code, 503)

    def test_code_runs_are_limited_per_student_across_attempts(self):
        question = self.coding_question()
        attempts = []
        for title in ("First coding test", "Second coding test"):
            exam = self.exam([question["id"]], title=title)
            with patch.dict(os.environ, JUDGE0):
                publish_exam(exam["id"], self.db, self.admin)
            attempt = start_exam(exam["id"], self.db, self.student)
            attempts.append((attempt["id"], attempt["questions"][0]["exam_question_id"]))
        with patch.object(assessment_api, "run_tests", return_value={"language": "python", "passed": 1, "total": 1, "results": []}):
            run_sample_tests(*attempts[0], CodeRunInput(language="python", source="print(3)"), self.db, self.student)
            with self.assertRaises(HTTPException) as limited:
                run_sample_tests(*attempts[1], CodeRunInput(language="python", source="print(3)"), self.db, self.student)
        self.assertEqual(limited.exception.status_code, 429)

    def test_practice_skips_coding_questions_without_a_runner(self):
        self.coding_question()
        with patch.dict(os.environ, NO_JUDGE0), self.assertRaises(HTTPException) as error:
            create_practice({"question_count": 1, "difficulty": "medium"}, self.db, self.student)
        self.assertIn("Only 0 matching questions", error.exception.detail)
        with patch.dict(os.environ, JUDGE0):
            attempt = create_practice({"question_count": 1, "difficulty": "medium"}, self.db, self.student)
        self.assertEqual(attempt["questions"][0]["question_type"], "coding")

    # ---------- adaptive difficulty ----------
    def adaptive_exam(self, count=3):
        ids = []
        for level in ("easy", "medium", "hard"):
            for index in (1, 2):
                ids.append(self.choice_question(f"{level.title()} question number {index} for the pool", level, marks={"easy": 1, "medium": 2, "hard": 3}[level])["id"])
        exam = self.exam(ids, adaptive=True, adaptive_question_count=count, passing_marks=2)
        publish_exam(exam["id"], self.db, self.admin)
        return exam

    def test_adaptive_test_steps_difficulty_with_each_answer(self):
        exam = self.adaptive_exam()
        self.assertTrue(exam["adaptive"])
        attempt = start_exam(exam["id"], self.db, self.student)
        self.assertEqual(attempt["adaptive"], {"total": 3, "delivered": 1})
        first = attempt["questions"][0]
        self.assertEqual(first["difficulty"], "medium")

        save_answer(attempt["id"], first["exam_question_id"], AnswerInput(answer="A"), self.db, self.student)
        attempt = next_adaptive_question(attempt["id"], self.db, self.student)
        second = attempt["questions"][1]
        self.assertEqual(second["difficulty"], "hard")
        with self.assertRaises(HTTPException) as locked:
            save_answer(attempt["id"], first["exam_question_id"], AnswerInput(answer="B"), self.db, self.student)
        self.assertEqual(locked.exception.status_code, 409)

        save_answer(attempt["id"], second["exam_question_id"], AnswerInput(answer="B"), self.db, self.student)
        attempt = next_adaptive_question(attempt["id"], self.db, self.student)
        self.assertEqual(attempt["questions"][2]["difficulty"], "medium")
        with self.assertRaises(HTTPException) as done:
            next_adaptive_question(attempt["id"], self.db, self.student)
        self.assertEqual(done.exception.status_code, 409)

        save_answer(attempt["id"], attempt["questions"][2]["exam_question_id"], AnswerInput(answer="A"), self.db, self.student)
        result = submit_attempt(attempt["id"], self.db, self.student)
        self.assertEqual(len(result["questions"]), 3)
        self.assertEqual((result["score"], result["max_marks"]), (4.0, 7.0))
        self.assertEqual(result["result"]["difficulty_path"], ["medium", "hard", "medium"])

    def test_skipping_moves_down_and_early_submit_counts_unreached_questions(self):
        exam = self.adaptive_exam(count=4)
        attempt = start_exam(exam["id"], self.db, self.student)
        attempt = next_adaptive_question(attempt["id"], self.db, self.student)
        self.assertEqual(attempt["questions"][1]["difficulty"], "easy")
        result = submit_attempt(attempt["id"], self.db, self.student)
        self.assertEqual(len(result["questions"]), 4)
        self.assertEqual(result["unanswered_count"], 4)
        self.assertGreater(result["max_marks"], 0)

    def test_adaptive_settings_are_validated(self):
        ids = [self.choice_question(f"Pool question {index} about basics", "easy")["id"] for index in range(2)]
        with self.assertRaises(HTTPException) as no_count:
            self.exam(ids, adaptive=True)
        self.assertEqual(no_count.exception.status_code, 422)
        with self.assertRaises(HTTPException) as too_many:
            self.exam(ids, adaptive=True, adaptive_question_count=5)
        self.assertIn("cannot be larger", too_many.exception.detail)
        with self.assertRaises(HTTPException) as variants:
            self.exam(ids, adaptive=True, adaptive_question_count=1, question_delivery="variants", variant_groups=[ids])
        self.assertIn("topic variants", variants.exception.detail)
        plain = start_exam(publish_exam(self.exam(ids)["id"], self.db, self.admin)["id"], self.db, self.student)
        with self.assertRaises(HTTPException) as not_adaptive:
            next_adaptive_question(plain["id"], self.db, self.student)
        self.assertEqual(not_adaptive.exception.status_code, 409)

    # ---------- monitoring ----------
    def monitored_attempt(self, mode):
        question = self.choice_question(f"Monitored question in {mode} mode", "easy")
        exam = self.exam([question["id"]], monitoring=mode)
        publish_exam(exam["id"], self.db, self.admin)
        return exam, start_exam(exam["id"], self.db, self.student)

    def events(self, *types):
        return MonitoringEventsInput(events=[MonitoringEventInput(type=item, duration_seconds=9 if item == "no_face" else None, seconds_ago=12 if item == "no_face" else 0) for item in types])

    def test_monitoring_mode_controls_which_events_are_kept(self):
        _exam, off = self.monitored_attempt("off")
        with self.assertRaises(HTTPException) as unmonitored:
            record_monitoring_events(off["id"], self.events("page_hidden"), self.db, self.student)
        self.assertEqual(unmonitored.exception.status_code, 409)

        _exam, browser = self.monitored_attempt("browser")
        self.assertEqual(browser["monitoring"], {"mode": "browser"})
        saved = record_monitoring_events(browser["id"], self.events("page_hidden", "large_paste", "no_face", "made_up"), self.db, self.student)
        self.assertEqual(saved["saved"], 2)

        _exam, camera = self.monitored_attempt("camera")
        row = self.db.get(AssessmentAttempt, camera["id"])
        row.started_at = row.started_at - timedelta(minutes=1)
        self.db.commit()
        saved = record_monitoring_events(camera["id"], self.events("no_face", "phone_visible", "fullscreen_exit"), self.db, self.student)
        self.assertEqual(saved["saved"], 3)
        with self.assertRaises(HTTPException) as other:
            record_monitoring_events(camera["id"], self.events("page_hidden"), self.db, self.other)
        self.assertEqual(other.exception.status_code, 404)

        submit_attempt(camera["id"], self.db, self.student)
        review = get_attempt(camera["id"], self.db, self.admin)
        self.assertEqual(review["monitoring"]["counts"], {"fullscreen_exit": 1, "no_face": 1, "phone_visible": 1})
        self.assertEqual(review["monitoring"]["events"][0]["duration_seconds"], 9)
        self.assertIn("not evidence of misconduct", review["monitoring"]["note"])
        self.assertEqual(review["monitoring"]["events"][0]["type"], "no_face")
        self.assertEqual(review["score"], 0)

    def test_events_close_after_submission_and_are_capped(self):
        _exam, attempt = self.monitored_attempt("browser")
        with patch.object(assessment_api, "MAX_EVENTS_PER_ATTEMPT", 3):
            self.assertEqual(record_monitoring_events(attempt["id"], self.events(*["window_blur"] * 5), self.db, self.student)["saved"], 3)
        submit_attempt(attempt["id"], self.db, self.student)
        self.assertEqual(record_monitoring_events(attempt["id"], self.events("page_hidden"), self.db, self.student)["saved"], 1)
        row = self.db.get(AssessmentAttempt, attempt["id"])
        row.submitted_at = row.submitted_at - timedelta(minutes=5)
        self.db.commit()
        with self.assertRaises(HTTPException) as late:
            record_monitoring_events(attempt["id"], self.events("page_hidden"), self.db, self.student)
        self.assertEqual(late.exception.status_code, 409)



class AssessmentUpgradeHttpTests(unittest.TestCase):
    """Authorization of the new endpoints, through the real FastAPI dependencies."""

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
        assessment_api._last_code_run.clear()
        with self.Session() as db:
            self.admin = User(name="Synthetic Recruiter", email="upgrade-http-admin@example.test", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Student", email="upgrade-http-student@example.test", password_hash="unused", role="student", email_verified=True)
            db.add_all([self.admin, self.student]); db.commit()
            question = create_question(QuestionInput(
                prompt="Print the sum of two integers given on one line.", category="Technical", difficulty="medium", question_type="coding",
                marks=2, explanation="Add the numbers.", coding={"languages": ["python"]},
                correct_answer={"test_cases": [{"input": "1 2", "expected_output": "3"}]},
            ), db, self.admin)
            exam = create_exam(ExamInput(title="HTTP Coding Test", audience="all", question_ids=[question["id"]], monitoring="browser"), db, self.admin)
            with patch.dict(os.environ, JUDGE0):
                publish_exam(exam["id"], db, self.admin)
            attempt = start_exam(exam["id"], db, self.student)
            self.attempt_id, self.eqid = attempt["id"], attempt["questions"][0]["exam_question_id"]

    def tearDown(self):
        main.app.dependency_overrides.clear()
        self.engine.dispose()

    def headers(self, user):
        return {"Authorization": f"Bearer {token_for(user)}"}

    def test_new_endpoints_require_sign_in_and_the_right_role(self):
        base = f"/api/assessments/attempts/{self.attempt_id}"
        self.assertEqual(self.client.get("/api/assessments/capabilities").status_code, 401)
        self.assertEqual(self.client.post(f"{base}/events", json={"events": [{"type": "page_hidden"}]}).status_code, 401)
        self.assertEqual(self.client.post(f"{base}/questions/{self.eqid}/run-code", json={"language": "python", "source": "print(3)"}).status_code, 401)
        self.assertEqual(self.client.post(f"{base}/next").status_code, 401)

        self.assertEqual(self.client.get("/api/assessments/capabilities", headers=self.headers(self.student)).status_code, 200)
        saved = self.client.post(f"{base}/events", json={"events": [{"type": "page_hidden"}]}, headers=self.headers(self.student))
        self.assertEqual(saved.json(), {"saved": 1})
        too_many = self.client.post(f"{base}/events", json={"events": [{"type": "page_hidden"}] * 21}, headers=self.headers(self.student))
        self.assertEqual(too_many.status_code, 422)
        self.assertEqual(self.client.post(f"{base}/events", json={"events": [{"type": "page_hidden"}]}, headers=self.headers(self.admin)).status_code, 404)
        self.assertEqual(self.client.post(f"{base}/questions/{self.eqid}/run-code", json={"language": "python", "source": "print(3)"}, headers=self.headers(self.admin)).status_code, 404)
        self.assertEqual(self.client.post(f"{base}/questions/{self.eqid}/check-code", headers=self.headers(self.student)).status_code, 403)

    def send_events(self, *events):
        response = self.client.post(f"/api/assessments/attempts/{self.attempt_id}/events", json={"events": list(events)}, headers=self.headers(self.student))
        self.assertEqual(response.status_code, 200, response.text)

    def recruiter_row(self, query="?status=in_progress"):
        rows = self.client.get(f"/api/assessments/admin/attempts{query}", headers=self.headers(self.admin)).json()
        return next((row for row in rows if row["attempt_id"] == self.attempt_id), None)

    def test_the_recruiter_sees_a_tab_switch_while_the_test_is_running(self):
        before = self.recruiter_row()
        self.assertEqual(before["monitoring"], {"mode": "browser", "counts": {}, "away": False, "last_event": None})
        self.assertGreater(before["expires_at"], before["started_at"])

        self.send_events({"type": "monitoring_started"}, {"type": "page_hidden"})
        left = self.recruiter_row()["monitoring"]
        self.assertEqual((left["counts"]["page_hidden"], left["away"], left["last_event"]["type"]), (1, True, "page_hidden"))
        self.assertTrue(left["last_event"]["occurred_at"].endswith("Z"))

        self.send_events({"type": "page_visible", "duration_seconds": 7})
        back = self.recruiter_row()["monitoring"]
        self.assertEqual((back["away"], back["last_event"]["type"]), (False, "page_visible"))
        # Both arriving in one request, then leaving again.
        self.send_events({"type": "page_hidden"}, {"type": "page_visible", "duration_seconds": 1})
        self.assertFalse(self.recruiter_row()["monitoring"]["away"])
        self.send_events({"type": "window_blur"}, {"type": "copy_attempt"})
        again = self.recruiter_row()["monitoring"]
        self.assertEqual((again["away"], again["last_event"]["type"], again["counts"]["page_hidden"]), (True, "copy_attempt", 2))

    def test_an_opened_attempt_names_the_student_for_the_recruiter_only(self):
        path = f"/api/assessments/attempts/{self.attempt_id}"
        self.assertEqual(self.client.get(path, headers=self.headers(self.admin)).json()["student_name"], "Synthetic Student")
        self.assertNotIn("student_name", self.client.get(path, headers=self.headers(self.student)).json())

    def test_older_events_that_were_saved_on_return_do_not_look_like_being_away(self):
        self.send_events({"type": "page_hidden", "duration_seconds": 12}, {"type": "window_blur", "duration_seconds": 4})
        self.assertFalse(self.recruiter_row()["monitoring"]["away"])

    def test_live_monitoring_is_for_recruiters_and_the_submit_notice_counts_tab_switches(self):
        self.assertEqual(self.client.get("/api/assessments/admin/attempts", headers=self.headers(self.student)).status_code, 403)
        self.send_events({"type": "page_hidden"}, {"type": "page_visible", "duration_seconds": 3}, {"type": "page_hidden"}, {"type": "page_visible", "duration_seconds": 2})
        mine = self.client.get("/api/assessments/attempts", headers=self.headers(self.student)).json()
        self.assertNotIn("monitoring", next(row for row in mine if row["attempt_id"] == self.attempt_id))
        self.assertEqual(self.client.post(f"/api/assessments/attempts/{self.attempt_id}/submit", headers=self.headers(self.student)).status_code, 200)
        notices = self.client.get("/api/notifications", headers=self.headers(self.admin)).json()["items"]
        self.assertIn("Left the test tab 2 times", next(item for item in notices if item["title"] == "Assessment submitted")["body"])
        self.assertIsNone(self.recruiter_row())
        self.assertEqual(self.recruiter_row("")["monitoring"]["counts"]["page_hidden"], 2)


if __name__ == "__main__":
    unittest.main()
