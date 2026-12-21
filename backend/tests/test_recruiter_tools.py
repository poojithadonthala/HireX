"""Recruiter tools: candidate ranking with weights, suspending student accounts, pausing an AI interview.

All data is synthetic and no AI provider is called.
"""
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import interview_api, main
from app.assessment_models import AssessmentAttempt, AssessmentExam, AssessmentExamQuestion, AssessmentResponse
from app.auth import hash_password, token_for
from app.database import ATSResult, Application, Base, Job, Resume, User, get_db
from app.interview_api import MAX_PAUSES, PAUSE_LIMIT_SECONDS
from app.interview_models import InterviewEvent, InterviewSession, InterviewTurn
from app.services import ranking

PASSWORD = "Synthetic-pass-123"


class RankingServiceTests(unittest.TestCase):
    def test_aptitude_share_comes_from_the_category_breakdown(self):
        result = {"category_breakdown": [{"name": "Technical", "score": 9, "max_marks": 10},
                                         {"name": " aptitude ", "score": 6, "max_marks": 8}]}
        self.assertEqual(ranking.aptitude_percentage(result), 75.0)
        self.assertIsNone(ranking.aptitude_percentage({"category_breakdown": [{"name": "Aptitude", "score": 0, "max_marks": 0}]}))
        self.assertIsNone(ranking.aptitude_percentage({}))
        self.assertEqual(ranking.aptitude_percentage({"category_breakdown": [{"name": "Aptitude", "score": 12, "max_marks": 10}]}), 100.0)

    def test_coding_share_counts_only_coding_questions(self):
        questions = [({"question_type": "coding", "marks": 10}, 7), ({"question_type": "single_choice", "marks": 5}, 5),
                     ({"question_type": "coding", "marks": 10}, None), ({"question_type": "coding", "marks": 0}, 3)]
        self.assertEqual(ranking.coding_percentage(questions), 35.0)
        self.assertIsNone(ranking.coding_percentage([({"question_type": "single_choice", "marks": 1}, 1)]))

    def test_weights_must_include_one_positive_value(self):
        with self.assertRaises(ValueError):
            ranking.normalized_weights({"ats": 0, "aptitude": 0, "coding": 0, "interview": 0})
        self.assertEqual(ranking.normalized_weights({"ats": 50, "aptitude": 50, "coding": 0, "interview": 0}),
                         {"ats": 50.0, "aptitude": 50.0, "coding": 0.0, "interview": 0.0})

    def test_combine_uses_only_present_weighted_scores(self):
        weights = {"ats": 50, "aptitude": 25, "coding": 25, "interview": 0}
        result = ranking.combine({"ats": 80, "aptitude": None, "coding": 50, "interview": 10}, weights)
        self.assertEqual(result["score"], 70.0)  # (80*50 + 50*25) / 75
        self.assertEqual((result["used"], result["missing"], result["coverage"], result["weighted"]), (["ats", "coding"], ["aptitude"], 2, 3))
        empty = ranking.combine({"ats": None, "aptitude": None, "coding": None, "interview": 90}, weights)
        self.assertIsNone(empty["score"])

    def test_rank_shares_places_on_ties_and_puts_unscored_last(self):
        def row(name, score, coverage=2, weighted=2):
            return {"student_id": len(name), "name": name, "score": score, "coverage": coverage, "weighted": weighted}
        ranked = ranking.rank([row("Cara", 70), row("Abe", 90), row("Ben", 70), row("Dee", None, 0), row("Eve", 70, 1)])
        self.assertEqual([(item["name"], item["rank"]) for item in ranked],
                         [("Abe", 1), ("Ben", 2), ("Cara", 2), ("Eve", 4), ("Dee", None)])
        complete = ranking.rank([row("Abe", 90), row("Eve", 70, 1)], complete_only=True)
        self.assertEqual([item["name"] for item in complete], ["Abe"])

    def test_rank_puts_fuller_records_before_a_single_high_score(self):
        rows = [{"student_id": 1, "name": "Meera", "score": 80, "coverage": 1, "weighted": 4},
                {"student_id": 2, "name": "Asha", "score": 73, "coverage": 3, "weighted": 4},
                {"student_id": 3, "name": "Ravi", "score": 60, "coverage": 4, "weighted": 4}]
        self.assertEqual([(item["name"], item["rank"]) for item in ranking.rank(rows)], [("Ravi", 1), ("Asha", 2), ("Meera", 3)])

    def test_group_averages_by_department_and_batch(self):
        rows = [
            {"department": "CSE", "batch": "2022-2026", "score": 80, "components": {"ats": 80, "aptitude": None, "coding": None, "interview": None}},
            {"department": "CSE", "batch": "2022-2026", "score": 60, "components": {"ats": 40, "aptitude": 80, "coding": None, "interview": None}},
            {"department": None, "batch": None, "score": None, "components": {"ats": None, "aptitude": None, "coding": None, "interview": None}},
        ]
        groups = ranking.group_averages(rows)
        self.assertEqual(groups[0]["department"], "CSE")
        self.assertEqual((groups[0]["candidates"], groups[0]["scored"], groups[0]["average_score"]), (2, 2, 70.0))
        self.assertEqual(groups[0]["averages"], {"ats": 60.0, "aptitude": 80.0, "coding": None, "interview": None})
        self.assertEqual((groups[1]["department"], groups[1]["batch"], groups[1]["average_score"]), ("Not provided", "Not provided", None))


class RecruiterToolsHttpBase(unittest.TestCase):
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
            self.admin = User(name="Synthetic Recruiter", email="ranking-admin@example.com", password_hash=hash_password(PASSWORD), role="admin", email_verified=True)
            self.alice = User(name="Alice Synthetic", email="ranking-alice@example.com", password_hash=hash_password(PASSWORD), role="student",
                              email_verified=True, department="CSE", academic_year="2022-2026", register_number="SYN001")
            self.bob = User(name="Bob Synthetic", email="ranking-bob@example.com", password_hash="unused", role="student",
                            email_verified=True, department="CSE ", academic_year="2022-2026")
            self.cara = User(name="Cara Synthetic", email="ranking-cara@example.com", password_hash="unused", role="student",
                             email_verified=True, department="ECE", academic_year="2023-2027")
            db.add_all([self.admin, self.alice, self.bob, self.cara]); db.commit()
            self.job = Job(title="Backend Developer", description="Build APIs", minimum_score=60, required_skills="Python", optional_skills="", created_by=self.admin.id)
            self.other_job = Job(title="Data Analyst", description="Analyse data", minimum_score=60, required_skills="SQL", optional_skills="", created_by=self.admin.id)
            db.add_all([self.job, self.other_job]); db.commit()
            self.alice_app = Application(student_id=self.alice.id, job_id=self.job.id)
            self.bob_app = Application(student_id=self.bob.id, job_id=self.job.id)
            self.cara_app = Application(student_id=self.cara.id, job_id=self.other_job.id)
            db.add_all([self.alice_app, self.bob_app, self.cara_app]); db.commit()
            for application in (self.alice_app, self.bob_app, self.cara_app):
                db.add(Resume(student_id=application.student_id, application_id=application.id, filename="cv.pdf", file_path="unused", extracted_text="Python SQL"))
            db.commit()
        self.seed()

    def seed(self):
        pass

    def tearDown(self):
        main.app.dependency_overrides.clear()
        self.engine.dispose()

    def headers(self, user):
        with self.Session() as db:
            fresh = db.get(User, user.id)
            return {"Authorization": f"Bearer {token_for(fresh)}"}

    def fresh_ats(self, db, application, score):
        """An ATS result that matches the current job criteria and resume, so it is not stale."""
        application = db.get(Application, application.id)
        details = {"job_context": {"criteria_hash": main._job_criteria_hash(application.job)},
                   "resume_fingerprint": main._resume_fingerprint(application), "qualification_status": "QUALIFIED"}
        db.add(ATSResult(application_id=application.id, overall_score=score, details=json.dumps(details), qualification_status="QUALIFIED"))


class RankingHttpTests(RecruiterToolsHttpBase):
    def seed(self):
        with self.Session() as db:
            self.fresh_ats(db, self.alice_app, 80)
            self.fresh_ats(db, self.cara_app, 50)
            # Bob's analysis is stale (no criteria hash), so it must not count.
            db.add(ATSResult(application_id=self.bob_app.id, overall_score=99, details=json.dumps({"qualification_status": "QUALIFIED"}), qualification_status="QUALIFIED"))
            general = AssessmentExam(title="Aptitude round", status="published", created_by=self.admin.id)
            coding = AssessmentExam(title="Coding round", status="published", created_by=self.admin.id, job_id=self.job.id)
            practice = AssessmentExam(title="Practice", status="published", created_by=self.admin.id, is_practice=True)
            other_job_exam = AssessmentExam(title="Analyst test", status="published", created_by=self.admin.id, job_id=self.other_job.id)
            db.add_all([general, coding, practice, other_job_exam]); db.commit()
            breakdown = lambda score: json.dumps({"category_breakdown": [{"name": "Aptitude", "score": score, "max_marks": 10, "percentage": score * 10}]})
            db.add_all([
                AssessmentAttempt(exam_id=general.id, user_id=self.alice.id, status="submitted", percentage=60, result_json=breakdown(6)),
                AssessmentAttempt(exam_id=practice.id, user_id=self.alice.id, status="submitted", percentage=100, result_json=breakdown(10)),
                AssessmentAttempt(exam_id=general.id, user_id=self.bob.id, status="pending_review", percentage=100, result_json=breakdown(10)),
                AssessmentAttempt(exam_id=other_job_exam.id, user_id=self.cara.id, status="submitted", percentage=90, result_json=breakdown(9)),
            ])
            mapping = AssessmentExamQuestion(exam_id=coding.id, position=1, snapshot_json=json.dumps({"question_type": "coding", "marks": 10}))
            choice = AssessmentExamQuestion(exam_id=coding.id, position=2, snapshot_json=json.dumps({"question_type": "single_choice", "marks": 2}))
            db.add_all([mapping, choice]); db.commit()
            attempt = AssessmentAttempt(exam_id=coding.id, user_id=self.alice.id, status="submitted", percentage=75, result_json="{}")
            db.add(attempt); db.commit()
            db.add_all([AssessmentResponse(attempt_id=attempt.id, exam_question_id=mapping.id, marks_awarded=7),
                        AssessmentResponse(attempt_id=attempt.id, exam_question_id=choice.id, marks_awarded=2)])
            session = InterviewSession(application_id=self.alice_app.id, candidate_id=self.alice.id, created_by=self.admin.id,
                                       scheduled_at=datetime.utcnow(), status="completed", completed_at=datetime.utcnow(), context_json="{}")
            unfinished = InterviewSession(application_id=self.bob_app.id, candidate_id=self.bob.id, created_by=self.admin.id,
                                          scheduled_at=datetime.utcnow(), status="in_progress", context_json="{}")
            db.add_all([session, unfinished]); db.commit()
            db.add_all([InterviewTurn(session_id=session.id, sequence=1, question="q", evaluation_json=json.dumps({"score": 50})),
                        InterviewTurn(session_id=session.id, sequence=2, question="q", evaluation_json=json.dumps({"score": 70})),
                        InterviewTurn(session_id=unfinished.id, sequence=1, question="q", evaluation_json=json.dumps({"score": 100}))])
            db.commit()

    def get(self, user=None, **params):
        return self.client.get("/api/admin/ranking", params=params, headers=self.headers(user or self.admin))

    def row(self, payload, user):
        return next(item for item in payload["rows"] if item["student_id"] == user.id)

    def test_students_cannot_see_the_ranking(self):
        self.assertEqual(self.get(self.alice).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/ranking").status_code, 401)

    def test_equal_weights_combine_stored_results(self):
        response = self.get()
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        alice = self.row(payload, self.alice)
        self.assertEqual(alice["components"], {"ats": 80.0, "aptitude": 60.0, "coding": 70.0, "interview": 60.0})
        self.assertEqual((alice["score"], alice["coverage"], alice["rank"]), (67.5, 4, 1))  # 4 of 4 results rank above Cara's 70 from 2
        self.assertEqual(alice["evidence"], {"ats_job": "Backend Developer", "tests": 2, "aptitude_tests": 1, "coding_tests": 1, "interviews": 1})
        bob = self.row(payload, self.bob)  # stale ATS, test still in review, interview not finished
        self.assertEqual(bob["components"], {"ats": None, "aptitude": None, "coding": None, "interview": None})
        self.assertIsNone(bob["score"])
        cara = self.row(payload, self.cara)
        self.assertEqual((cara["components"]["ats"], cara["components"]["aptitude"], cara["score"]), (50.0, 90.0, 70.0))
        self.assertEqual([item["student_id"] for item in payload["rows"]], [self.alice.id, self.cara.id, self.bob.id])
        self.assertEqual(payload["options"], {"departments": ["CSE", "ECE"], "batches": ["2022-2026", "2023-2027"]})
        self.assertIn("not as a hiring decision", payload["note"])
        self.assertNotIn("email", alice)

    def test_weights_change_the_order_and_all_zero_is_rejected(self):
        payload = self.get(ats_weight=100, aptitude_weight=0, coding_weight=0, interview_weight=0).json()
        self.assertEqual([item["student_id"] for item in payload["rows"]][:2], [self.alice.id, self.cara.id])
        self.assertEqual(self.row(payload, self.alice)["score"], 80.0)
        self.assertEqual(payload["weight_shares"]["ats"], 100.0)
        zero = self.get(ats_weight=0, aptitude_weight=0, coding_weight=0, interview_weight=0)
        self.assertEqual(zero.status_code, 422)
        self.assertEqual(self.get(ats_weight=101).status_code, 422)

    def test_job_department_batch_and_complete_filters(self):
        by_job = self.get(job_id=self.job.id).json()
        self.assertEqual({item["student_id"] for item in by_job["rows"]}, {self.alice.id, self.bob.id})
        self.assertEqual(by_job["job"], {"id": self.job.id, "title": "Backend Developer"})
        self.assertEqual(self.get(job_id=self.other_job.id).json()["rows"][0]["components"]["aptitude"], 90.0)
        self.assertEqual(self.get(job_id=999).status_code, 404)
        cse = self.get(department="cse").json()  # case and spaces are ignored
        self.assertEqual({item["student_id"] for item in cse["rows"]}, {self.alice.id, self.bob.id})
        batch = self.get(batch="2023-2027").json()
        self.assertEqual([item["student_id"] for item in batch["rows"]], [self.cara.id])
        complete = self.get(complete_only="true").json()
        self.assertEqual([item["student_id"] for item in complete["rows"]], [self.alice.id])
        self.assertEqual(self.get(limit=1).json()["total"], 3)
        self.assertEqual(len(self.get(limit=1).json()["rows"]), 1)

    def test_group_averages_cover_each_department_and_batch(self):
        groups = {(group["department"], group["batch"]): group for group in self.get().json()["groups"]}
        self.assertEqual(set(groups), {("CSE", "2022-2026"), ("ECE", "2023-2027")})
        cse = groups[("CSE", "2022-2026")]
        self.assertEqual((cse["candidates"], cse["scored"], cse["average_score"]), (2, 1, 67.5))
        self.assertEqual(cse["averages"]["ats"], 80.0)


class SuspensionHttpTests(RecruiterToolsHttpBase):
    def login(self, email, password=PASSWORD):
        return self.client.post("/api/auth/login", json={"email": email, "password": password})

    def test_suspend_blocks_sign_in_and_ends_sessions_until_reactivated(self):
        old_headers = self.headers(self.alice)
        self.assertEqual(self.client.get("/api/auth/me", headers=old_headers).status_code, 200)
        response = self.client.post(f"/api/admin/students/{self.alice.id}/suspend", json={"reason": "  Duplicate   account "}, headers=self.headers(self.admin))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["account_status"], response.json()["suspended_reason"]), ("suspended", "Duplicate account"))
        self.assertEqual(self.client.get("/api/auth/me", headers=old_headers).status_code, 401)  # existing session revoked
        blocked = self.client.get("/api/auth/me", headers=self.headers(self.alice))  # even a token with the new version
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("suspended", blocked.json()["detail"])
        login = self.login("ranking-alice@example.com")
        self.assertEqual(login.status_code, 403)
        self.assertIn("suspended", login.json()["detail"])
        wrong = self.login("ranking-alice@example.com", "not-the-password")
        self.assertEqual(wrong.status_code, 401)  # a wrong password never reveals the suspension
        with self.Session() as db:
            stored = db.get(User, self.alice.id)
            self.assertEqual(stored.suspended_by, self.admin.id)
        again = self.client.post(f"/api/admin/students/{self.alice.id}/suspend", json={}, headers=self.headers(self.admin))
        self.assertEqual(again.status_code, 409)
        restored = self.client.post(f"/api/admin/students/{self.alice.id}/reactivate", headers=self.headers(self.admin))
        self.assertEqual(restored.status_code, 200)
        self.assertEqual((restored.json()["account_status"], restored.json()["suspended_at"]), ("active", None))
        self.assertEqual(self.login("ranking-alice@example.com").status_code, 200)
        self.assertEqual(self.client.post(f"/api/admin/students/{self.alice.id}/reactivate", headers=self.headers(self.admin)).status_code, 409)

    def test_only_recruiters_suspend_and_only_student_accounts(self):
        self.assertEqual(self.client.post(f"/api/admin/students/{self.bob.id}/suspend", json={}, headers=self.headers(self.alice)).status_code, 403)
        self.assertEqual(self.client.post(f"/api/admin/students/{self.admin.id}/suspend", json={}, headers=self.headers(self.admin)).status_code, 404)
        self.assertEqual(self.client.post("/api/admin/students/9999/suspend", json={}, headers=self.headers(self.admin)).status_code, 404)
        too_long = self.client.post(f"/api/admin/students/{self.bob.id}/suspend", json={"reason": "x" * 501}, headers=self.headers(self.admin))
        self.assertEqual(too_long.status_code, 422)
        with self.Session() as db:
            self.assertIsNone(db.get(User, self.bob.id).suspended_at)

    def test_candidate_views_show_account_status(self):
        self.client.post(f"/api/admin/students/{self.bob.id}/suspend", json={"reason": "Left the programme"}, headers=self.headers(self.admin))
        listing = self.client.get("/api/admin/candidates", headers=self.headers(self.admin))
        self.assertEqual(listing.status_code, 200, listing.text)
        statuses = {item["student_id"]: item["account_status"] for item in listing.json()["items"] if item.get("student_id")}
        self.assertEqual((statuses[self.bob.id], statuses[self.alice.id]), ("suspended", "active"))
        detail = self.client.get(f"/api/admin/candidates/{self.bob.id}", headers=self.headers(self.admin)).json()["profile"]
        self.assertEqual((detail["account_status"], detail["suspended_reason"]), ("suspended", "Left the programme"))
        self.assertTrue(detail["suspended_at"].endswith("Z"))
        ranked = self.client.get("/api/admin/ranking", headers=self.headers(self.admin)).json()
        self.assertEqual(next(item for item in ranked["rows"] if item["student_id"] == self.bob.id)["account_status"], "suspended")


class InterviewPauseHttpTests(RecruiterToolsHttpBase):
    def seed(self):
        with self.Session() as db:
            self.session = InterviewSession(application_id=self.alice_app.id, candidate_id=self.alice.id, created_by=self.admin.id,
                                            scheduled_at=datetime.utcnow() - timedelta(minutes=5), started_at=datetime.utcnow() - timedelta(minutes=5),
                                            duration_minutes=30, grace_minutes=2, status="in_progress", context_json="{}")
            db.add(self.session); db.commit()
            # The first question is already answered, so the candidate is between questions.
            self.turn = InterviewTurn(session_id=self.session.id, sequence=1, question="Tell me about an API you built.", competency="APIs",
                                      answer="An inventory API", response_id="r-1", evaluation_json=json.dumps({"score": 70}))
            db.add(self.turn); db.commit()

    def post(self, action, user=None, **kwargs):
        return self.client.post(f"/api/interviews/{self.session.id}/{action}", headers=self.headers(user or self.alice), **kwargs)

    def shift_pause_start(self, seconds):
        with self.Session() as db:
            row = db.get(InterviewSession, self.session.id)
            row.paused_at = datetime.utcnow() - timedelta(seconds=seconds)
            db.commit()

    def events(self):
        with self.Session() as db:
            return [row.event_type for row in db.query(InterviewEvent).filter_by(session_id=self.session.id).order_by(InterviewEvent.occurred_at).all()]

    def add_pending_question(self):
        with self.Session() as db:
            turn = InterviewTurn(session_id=self.session.id, sequence=2, question="How would you design an orders endpoint?", competency="API design")
            db.add(turn); db.commit()
            return turn.id

    def test_pause_is_refused_while_a_question_is_waiting_for_an_answer(self):
        self.add_pending_question()
        refused = self.post("pause")
        self.assertEqual(refused.status_code, 409)
        self.assertIn("between questions", refused.json()["detail"])
        self.assertEqual(self.events(), [])

    def test_pause_is_refused_while_the_next_question_is_being_prepared(self):
        with self.Session() as db:
            db.get(InterviewSession, self.session.id).generation_started_at = datetime.utcnow() - timedelta(seconds=5)
            db.commit()
        refused = self.post("pause")
        self.assertEqual(refused.status_code, 409)
        self.assertIn("being prepared", refused.json()["detail"])
        with self.Session() as db:  # a generation claim older than 45 seconds is abandoned and no longer blocks a pause
            db.get(InterviewSession, self.session.id).generation_started_at = datetime.utcnow() - timedelta(seconds=60)
            db.commit()
        self.assertEqual(self.post("pause").status_code, 200)

    def test_a_question_that_arrives_during_a_pause_stays_hidden_until_continue(self):
        def generate_while_candidate_pauses(*_args, **_kwargs):
            with self.Session() as db:  # the pause lands while the question is being generated
                row = db.get(InterviewSession, self.session.id)
                row.paused_at = datetime.utcnow(); row.pause_count = 1
                db.commit()
            return {"question": "How would you version a public API?", "competency": "API design", "rationale": "r", "coverage": []}
        with patch.object(interview_api, "next_question", side_effect=generate_while_candidate_pauses):
            hidden = self.post("question")
        self.assertEqual(hidden.status_code, 409)
        self.assertNotIn("version a public API", hidden.text)
        self.assertEqual(self.post("continue").status_code, 200)
        shown = self.post("question")
        self.assertEqual(shown.status_code, 200)
        self.assertEqual(shown.json()["question"], "How would you version a public API?")

    def test_only_the_candidate_can_pause(self):
        self.assertEqual(self.post("pause", self.admin).status_code, 403)
        self.assertEqual(self.post("pause", self.bob).status_code, 403)
        self.assertEqual(self.client.post("/api/interviews/missing/pause", headers=self.headers(self.alice)).status_code, 404)

    def test_pause_stops_the_clock_and_blocks_questions_until_continued(self):
        paused = self.post("pause")
        self.assertEqual(paused.status_code, 200, paused.text)
        self.assertEqual((paused.json()["paused"], paused.json()["pause_count"], paused.json()["pauses_left"]), (True, 1, MAX_PAUSES - 1))
        self.assertEqual(self.post("pause").json()["pause_count"], 1)  # pausing twice in a row is a no-op
        self.assertEqual(self.post("question").status_code, 409)  # no new question during a break
        self.assertEqual(self.post("answer", json={"question_id": self.turn.id, "answer": "An inventory API"}).status_code, 409)
        self.assertEqual(self.post("events", json={"events": ["page_hidden"]}).json(), {"saved": False, "paused": True})
        self.shift_pause_start(120)
        resumed = self.post("continue")
        self.assertEqual(resumed.status_code, 200)
        self.assertFalse(resumed.json()["paused"])
        self.assertAlmostEqual(resumed.json()["paused_seconds"], 120, delta=3)
        self.add_pending_question()
        question = self.post("question")
        self.assertEqual(question.status_code, 200, question.text)
        # 5 minutes since the start, 2 of them paused: about 27 of 30 minutes left.
        self.assertAlmostEqual(question.json()["remaining_seconds"], 30 * 60 - 180, delta=5)
        self.assertEqual(self.events(), ["interview_paused", "interview_resumed"])
        self.assertEqual(self.post("continue").status_code, 200)  # continuing when not paused is a no-op

    def test_pause_limits(self):
        for _ in range(MAX_PAUSES):
            self.assertEqual(self.post("pause").status_code, 200)
            self.assertEqual(self.post("continue").status_code, 200)
        refused = self.post("pause")
        self.assertEqual(refused.status_code, 409)
        self.assertIn(str(MAX_PAUSES), refused.json()["detail"])

    def test_pause_time_is_capped_so_the_clock_runs_again(self):
        self.post("pause")
        self.shift_pause_start(PAUSE_LIMIT_SECONDS + 1500)
        view = self.client.get(f"/api/interviews/{self.session.id}", headers=self.headers(self.alice)).json()
        self.assertEqual(view["pause_seconds_used"], PAUSE_LIMIT_SECONDS)
        resumed = self.post("continue").json()
        self.assertEqual(resumed["paused_seconds"], PAUSE_LIMIT_SECONDS)
        refused = self.post("pause")  # one pause is left, but no pause time
        self.assertEqual(refused.status_code, 409)
        self.assertIn("minutes of pause time", refused.json()["detail"])

    def test_pause_needs_a_running_interview_with_time_left(self):
        with self.Session() as db:
            row = db.get(InterviewSession, self.session.id)
            row.started_at = datetime.utcnow() - timedelta(minutes=31)
            db.commit()
        self.assertEqual(self.post("pause").status_code, 409)
        with self.Session() as db:
            row = db.get(InterviewSession, self.session.id)
            row.status = "scheduled"; row.started_at = None
            db.commit()
        self.assertEqual(self.post("pause").status_code, 409)

    def test_completing_a_paused_interview_closes_the_pause(self):
        self.post("pause")
        self.shift_pause_start(60)
        done = self.post("complete")
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual((done.json()["status"], done.json()["paused"]), ("completed", False))
        self.assertAlmostEqual(done.json()["paused_seconds"], 60, delta=3)
        self.assertEqual(self.events(), ["interview_paused", "interview_resumed"])

    def test_admin_report_shows_pauses(self):
        self.post("pause"); self.post("continue")
        report = self.client.get(f"/api/interviews/{self.session.id}", headers=self.headers(self.admin)).json()
        self.assertEqual((report["pause_count"], report["pauses_left"], report["pause_limit_seconds"]), (1, MAX_PAUSES - 1, PAUSE_LIMIT_SECONDS))
        self.assertEqual([event["event_type"] for event in report["tab_events"]], ["interview_paused", "interview_resumed"])


if __name__ == "__main__":
    unittest.main()
