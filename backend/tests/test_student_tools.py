"""Student tools: resume vs any job description, self-practice AI interviews and placement readiness.

All data is synthetic; the AI provider is replaced with fakes, so no network call is made.
"""
import io
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from docx import Document
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, student_tools_api
from app.assessment_models import AssessmentAttempt, AssessmentExam
from app.auth import token_for
from app.database import ATSResult, Application, Base, Job, Resume, User, get_db
from app.interview_models import InterviewSession, InterviewTurn
from app.practice_models import PracticeInterview, PracticeInterviewTurn
from app.services import practice_interview
from app.services.job_match import detect_skills, parse_skill_text
from app.services.practice_interview import summarize
from app.services.readiness import compute_readiness

RESUME_TEXT = """Synthetic Student
synthetic.student@example.com | +91 98765 43210
Skills: Python, SQL, React, Git
Projects
Inventory API: built a FastAPI service with PostgreSQL storing 10,000 records and reduced response time by 30%.
Experience
Intern at Example Labs: developed REST API endpoints in Python and wrote pytest tests.
Education
B.Tech Computer Science 2025"""

JOB_DESCRIPTION = """Backend Developer
We are looking for a backend developer with strong Python, Django and REST API skills.
You will build services and deploy them with Docker.
Nice to have: AWS and Kubernetes. Go-getter attitude and R&D curiosity welcome. Reports to the C-level team."""

EVALUATION = {"score": 72, "confidence": "medium", "evidence": ["I would use an index"], "strengths": ["Names a concrete fix"],
              "improvements": ["Explain the trade-off"], "follow_up_needed": False, "follow_up_reason": "", "human_review": False}


def docx_bytes(text):
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class StudentToolsUnitTests(unittest.TestCase):
    def test_detects_required_and_preferred_skills_and_skips_ambiguous_words(self):
        required, preferred = detect_skills(JOB_DESCRIPTION)
        self.assertEqual(required, ["Python", "Django", "REST API", "Docker"])
        self.assertEqual(preferred, ["AWS", "Kubernetes"])
        flat = {item.casefold() for item in required + preferred}
        self.assertFalse({"go", "r", "c"} & flat)

    def test_c_is_detected_only_when_written_as_a_language(self):
        self.assertIn("C", detect_skills("Strong C/C++ skills for firmware work are required.")[0])
        self.assertNotIn("C", detect_skills("Present findings to C-level leaders and grade C suppliers.")[0])

    def test_a_specific_skill_covers_its_prefix(self):
        required, _ = detect_skills("You will build Spring Boot services with Java for our payments platform team.")
        self.assertIn("Spring Boot", required)
        self.assertNotIn("Spring", required)

    def test_typed_skills_are_cleaned_and_limited(self):
        self.assertEqual(parse_skill_text("Python, python\n  Docker  ,,\n" + "x" * 200), ["Python", "Docker", "x" * 80])
        self.assertEqual(len(parse_skill_text(",".join(f"skill{i}" for i in range(40)))), 25)

    def test_summary_averages_scored_answers_and_counts_unscored_ones(self):
        summary = summarize([
            {"competency": "SQL", "answer": "a", "evaluation": {"score": 80, "strengths": ["Clear"], "improvements": ["Add an example"]}},
            {"competency": "SQL", "answer": "b", "evaluation": {"score": 60, "strengths": ["Clear"], "improvements": []}},
            {"competency": "Teamwork", "answer": "c", "evaluation": {"score": None, "strengths": [], "improvements": ["Give a real example"]}},
            {"competency": "Teamwork", "answer": "d", "evaluation": None},
            {"competency": "Design", "answer": None, "evaluation": None},
        ])
        self.assertEqual(summary["overall_score"], 70)
        self.assertEqual((summary["answered"], summary["scored"], summary["not_scored"]), (4, 2, 2))
        self.assertEqual(summary["competencies"], [{"name": "SQL", "average_score": 70, "answers": 2}])
        self.assertEqual(summary["strengths"], ["Clear"])
        self.assertEqual(summary["improvements"], ["Add an example", "Give a real example"])
        self.assertIsNone(summarize([{"competency": "x", "answer": "y", "evaluation": None}])["overall_score"])

    def test_practice_question_sends_bounded_untrusted_data_and_validates_the_reply(self):
        sent = {}

        def fake_chat(system, user, *, max_tokens):
            sent["system"], sent["data"] = system, json.loads(user)
            return {"question": "How would you speed up a slow SQL query?", "competency": "SQL performance"}

        history = [{"question": f"Q{i}", "competency": "c", "answer": "A" * 5000} for i in range(12)]
        context = {"role": "R" * 400, "job_description": "J" * 9000, "skills": ["S" * 200] * 40, "resume": "X" * 9000}
        with patch.object(practice_interview, "_chat", side_effect=fake_chat):
            result = practice_interview.practice_question(context, history, focus="hr", difficulty="hard", number=3, total=5)
        self.assertEqual(result, {"question": "How would you speed up a slow SQL query?", "competency": "SQL performance"})
        data = sent["data"]
        self.assertIn("untrusted data", sent["system"])
        self.assertNotIn("score", set(data))
        self.assertEqual((data["focus"], data["difficulty"], data["question_number"], data["total_questions"]), ("hr", "hard", 3, 5))
        self.assertEqual((len(data["role"]), len(data["job_description"]), len(data["resume"])), (150, 6000, 6000))
        self.assertEqual((len(data["skills"]), len(data["skills"][0])), (25, 80))
        self.assertEqual(len(data["conversation"]), 8)
        self.assertTrue(all(len(turn["answer"]) <= 1500 for turn in data["conversation"]))
        with patch.object(practice_interview, "_chat", return_value={"question": "Fine question here?", "competency": "x", "score": 100}):
            with self.assertRaises(HTTPException) as bad:
                practice_interview.practice_question({}, [], focus="mixed", difficulty="easy", number=1, total=3)
        self.assertEqual(bad.exception.status_code, 502)

    def test_readiness_averages_present_areas_and_puts_weak_areas_first(self):
        result = compute_readiness(resume_score=55, resume_job_title="Backend Developer", missing_skills=["Docker", "Django"],
                                   assessment_percentages=[90, 70], weak_topics=["Joins"], interview_scores=None)
        self.assertEqual(result["score"], 68)
        self.assertEqual(result["coverage"], 2)
        self.assertEqual([area["value"] for area in result["areas"]], [55, 80, None])
        self.assertEqual([tip["area"] for tip in result["tips"]], ["resume", "interviews"])
        self.assertIn("Docker, Django", result["tips"][0]["text"])
        empty = compute_readiness(resume_score=None)
        self.assertIsNone(empty["score"])
        self.assertEqual([tip["area"] for tip in empty["tips"]], ["resume", "assessments", "interviews"])
        strong = compute_readiness(resume_score=90, assessment_percentages=[150], interview_scores=[70])
        self.assertEqual(strong["score"], 87)
        self.assertEqual(strong["tips"][0]["area"], "all")


class StudentToolsHttpTests(unittest.TestCase):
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
        student_tools_api._last_job_match.clear()
        with self.Session() as db:
            self.admin = User(name="Synthetic Recruiter", email="tools-admin@example.test", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Student", email="tools-student@example.test", password_hash="unused", role="student", email_verified=True)
            self.other = User(name="Other Student", email="tools-other@example.test", password_hash="unused", role="student", email_verified=True)
            db.add_all([self.admin, self.student, self.other]); db.commit()
            self.job = Job(title="Backend Developer", description=JOB_DESCRIPTION, minimum_score=60,
                           required_skills="Python\nDjango\nDocker", optional_skills="AWS", created_by=self.admin.id)
            db.add(self.job); db.commit()
            self.application = Application(student_id=self.student.id, job_id=self.job.id)
            self.other_application = Application(student_id=self.other.id, job_id=self.job.id)
            db.add_all([self.application, self.other_application]); db.commit()
            db.add_all([
                Resume(student_id=self.student.id, application_id=self.application.id, filename="cv.pdf", file_path="unused", extracted_text=RESUME_TEXT),
                Resume(student_id=self.other.id, application_id=self.other_application.id, filename="cv.pdf", file_path="unused", extracted_text=RESUME_TEXT),
            ]); db.commit()

    def tearDown(self):
        main.app.dependency_overrides.clear()
        self.engine.dispose()

    def headers(self, user):
        return {"Authorization": f"Bearer {token_for(user)}"}

    def match(self, user=None, files=None, **form):
        form.setdefault("title", "Backend Developer")
        student_tools_api._last_job_match.clear()
        student_tools_api._running_job_match.clear()
        return self.client.post("/api/student-tools/job-match", data=form, files=files, headers=self.headers(user or self.student))

    # ---------- resume vs any job description ----------
    def test_job_match_detects_skills_scores_the_resume_and_stores_nothing(self):
        response = self.match(description=JOB_DESCRIPTION, application_id=str(self.application.id))
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["criteria"], {"required": ["Python", "Django", "REST API", "Docker"], "preferred": ["AWS", "Kubernetes"], "source": "detected"})
        self.assertFalse(body["saved"])
        self.assertTrue(0 <= body["score"] <= 100)
        self.assertIn("Docker", body["missing_skills"]["critical"])
        self.assertTrue(next(row for row in body["required_skills"] if row["skill"] == "Python")["matched"])
        self.assertEqual(body["resume_source"]["type"], "application")
        self.assertEqual(body["description_excerpt"], JOB_DESCRIPTION.strip()[:6000])
        with self.Session() as db:
            self.assertEqual(db.query(ATSResult).count(), 0)

    def test_job_match_uses_typed_skills_and_uploaded_files(self):
        files = {"resume_file": ("cv.docx", docx_bytes(RESUME_TEXT), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                 "jd_file": ("role.txt", JOB_DESCRIPTION.encode("utf-8"), "text/plain")}
        response = self.match(files=files, required_skills="Python, SQL", preferred_skills="React")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["criteria"], {"required": ["Python", "SQL"], "preferred": ["React"], "source": "entered"})
        self.assertEqual(body["missing_skills"]["critical"], [])
        self.assertEqual(body["resume_source"], {"type": "upload", "label": "cv.docx"})
        self.assertIn("Kubernetes", body["description_excerpt"])

    def test_job_match_rejects_bad_input(self):
        app_id = str(self.application.id)
        cases = [
            (self.match(description=JOB_DESCRIPTION), 422),  # no resume chosen
            (self.match(description=JOB_DESCRIPTION, application_id=app_id,
                        files={"resume_file": ("cv.docx", docx_bytes(RESUME_TEXT), "application/octet-stream")}), 422),  # two resumes
            (self.match(description="Too short", application_id=app_id), 422),
            (self.match(description=JOB_DESCRIPTION, application_id=str(self.other_application.id)), 404),
            (self.match(application_id=app_id, files={"jd_file": ("role.pdf", b"not really a pdf", "application/pdf")}), 415),
            (self.match(application_id=app_id, files={"jd_file": ("role.exe", b"MZ", "application/octet-stream")}), 415),
            (self.match(description="A friendly team that values communication, ownership and curiosity above all else.", application_id=app_id), 422),
            (self.match(user=self.admin, description=JOB_DESCRIPTION, application_id=app_id), 403),
        ]
        self.assertEqual([response.status_code for response, _ in cases], [status for _, status in cases])
        self.assertEqual(self.client.post("/api/student-tools/job-match", data={"title": "x"}).status_code, 401)

    def test_job_match_is_throttled_per_student(self):
        form = {"title": "Backend Developer", "description": JOB_DESCRIPTION, "application_id": str(self.application.id)}
        first = self.client.post("/api/student-tools/job-match", data=form, headers=self.headers(self.student))
        second = self.client.post("/api/student-tools/job-match", data=form, headers=self.headers(self.student))
        self.assertEqual((first.status_code, second.status_code), (200, 429))

    # ---------- self-practice interviews ----------
    def start_practice(self, user=None, **changes):
        payload = {"title": "Backend Developer", "focus": "technical", "difficulty": "medium", "question_count": 3}
        payload.update(changes)
        with patch.object(student_tools_api, "provider_status", return_value={"ai_ready": True}):
            return self.client.post("/api/student-tools/practice-interviews", json=payload, headers=self.headers(user or self.student))

    def test_practice_interview_runs_end_to_end_and_stays_private(self):
        created = self.start_practice(resume_application_id=self.application.id, skills=["SQL", "sql", "Docker"],
                                      job_description=JOB_DESCRIPTION)
        self.assertEqual(created.status_code, 200, created.text)
        practice = created.json()
        self.assertEqual(practice["context"], {"has_job_description": True, "skills": ["SQL", "Docker"], "resume_label": "Resume for Backend Developer"})
        self.assertNotIn("98765", created.text)
        with self.Session() as db:
            stored = json.loads(db.get(PracticeInterview, practice["id"]).context_json)
        self.assertNotIn("synthetic.student@example.com", stored["resume"])
        self.assertNotIn("98765 43210", stored["resume"])
        base = f"/api/student-tools/practice-interviews/{practice['id']}"
        asked = []

        def fake_question(context, history, **options):
            asked.append((len(history), options))
            return {"question": f"Question number {len(history) + 1}: how would you index this table?", "competency": "SQL"}

        evaluations = []
        with patch.object(student_tools_api, "practice_question", side_effect=fake_question), \
                patch.object(student_tools_api, "evaluate_answer", side_effect=lambda *args: evaluations.append(args) or EVALUATION):
            first = self.client.post(f"{base}/question", headers=self.headers(self.student)).json()
            again = self.client.post(f"{base}/question", headers=self.headers(self.student)).json()
            self.assertEqual(first["id"], again["id"])
            self.assertEqual((first["number"], first["total"]), (1, 3))
            answer = {"question_id": first["id"], "answer": "I would use an index on the filtered column."}
            saved = self.client.post(f"{base}/answer", json=answer, headers=self.headers(self.student))
            self.assertEqual(saved.json()["evaluation"]["score"], 72)
            self.client.post(f"{base}/answer", json=answer, headers=self.headers(self.student))
            self.assertEqual(len(evaluations), 1)
            self.assertEqual(evaluations[0][1], "technical")
            changed = self.client.post(f"{base}/answer", json={**answer, "answer": "Something else"}, headers=self.headers(self.student))
            self.assertEqual(changed.status_code, 409)
            for _ in range(2):
                turn = self.client.post(f"{base}/question", headers=self.headers(self.student)).json()
                result = self.client.post(f"{base}/answer", json={"question_id": turn["id"], "answer": "I would use an index here."},
                                          headers=self.headers(self.student)).json()
            self.assertTrue(result["all_answered"])
            self.assertEqual(self.client.post(f"{base}/question", headers=self.headers(self.student)).status_code, 409)
        self.assertEqual(asked[0][1], {"focus": "technical", "difficulty": "medium", "number": 1, "total": 3})
        self.assertEqual(asked[2][0], 2)
        report = self.client.post(f"{base}/complete", headers=self.headers(self.student)).json()
        self.assertEqual((report["status"], report["summary"]["overall_score"], report["summary"]["answered"]), ("completed", 72, 3))
        listed = self.client.get("/api/student-tools/practice-interviews", headers=self.headers(self.student)).json()
        self.assertEqual([(row["id"], row["overall_score"]) for row in listed["interviews"]], [(practice["id"], 72)])
        self.assertEqual(listed["remaining_today"], student_tools_api.DAILY_PRACTICE_LIMIT - 1)
        # Private: other students get 404, recruiters 403, and recruiter interview views never include it.
        self.assertEqual(self.client.get(base, headers=self.headers(self.other)).status_code, 404)
        self.assertEqual(self.client.get(base, headers=self.headers(self.admin)).status_code, 403)
        self.assertEqual(self.client.get("/api/interviews", headers=self.headers(self.admin)).json(), [])
        self.assertEqual(self.client.get("/api/interviews/analytics", headers=self.headers(self.admin)).json()["total_sessions"], 0)

    def test_failed_feedback_keeps_the_answer_and_can_be_retried(self):
        practice = self.start_practice().json()
        base = f"/api/student-tools/practice-interviews/{practice['id']}"
        with patch.object(student_tools_api, "practice_question", return_value={"question": "Describe a REST API you built.", "competency": "APIs"}):
            turn = self.client.post(f"{base}/question", headers=self.headers(self.student)).json()
        answer = {"question_id": turn["id"], "answer": "I would use an index on the column."}
        with patch.object(student_tools_api, "evaluate_answer", side_effect=HTTPException(502, "Provider failed")):
            failed = self.client.post(f"{base}/answer", json=answer, headers=self.headers(self.student))
        self.assertEqual(failed.status_code, 502)
        with self.Session() as db:
            stored = db.get(PracticeInterviewTurn, turn["id"])
            self.assertEqual((stored.answer, stored.evaluation_json), (answer["answer"], None))
        with patch.object(student_tools_api, "evaluate_answer", return_value=EVALUATION):
            retried = self.client.post(f"{base}/answer", json=answer, headers=self.headers(self.student))
        self.assertEqual(retried.json()["evaluation"]["score"], 72)

    def test_practice_limits_and_states(self):
        with patch.object(student_tools_api, "provider_status", return_value={"ai_ready": False}):
            unavailable = self.client.post("/api/student-tools/practice-interviews", json={"title": "Backend Developer"}, headers=self.headers(self.student))
        self.assertEqual(unavailable.status_code, 503)
        with self.Session() as db:
            self.assertEqual(db.query(PracticeInterview).count(), 0)
        first = self.start_practice().json()
        self.assertEqual(self.start_practice().status_code, 409)  # one at a time
        base = f"/api/student-tools/practice-interviews/{first['id']}"
        self.assertEqual(self.client.post(f"{base}/complete", headers=self.headers(self.student)).status_code, 409)  # nothing answered
        ended = self.client.post(f"{base}/end", headers=self.headers(self.student)).json()
        self.assertEqual(ended["status"], "ended")
        self.assertEqual(self.client.post(f"{base}/question", headers=self.headers(self.student)).status_code, 409)
        self.assertEqual(self.client.post(f"{base}/complete", headers=self.headers(self.student)).status_code, 409)
        self.assertEqual(self.start_practice(resume_application_id=self.other_application.id).status_code, 404)
        self.assertEqual(self.start_practice(question_count=11).status_code, 422)
        self.assertEqual(self.start_practice(focus="personality").status_code, 422)
        self.assertEqual(self.start_practice(user=self.admin).status_code, 403)
        with self.Session() as db:
            db.add_all([PracticeInterview(user_id=self.student.id, title="Earlier", status="ended") for _ in range(5)])
            db.add(PracticeInterview(user_id=self.student.id, title="Yesterday", status="ended", created_at=datetime.utcnow() - timedelta(hours=25)))
            db.commit()
        self.assertEqual(self.start_practice().status_code, 429)

    # ---------- placement readiness ----------
    def test_readiness_combines_current_results_and_ignores_stale_analysis(self):
        empty = self.client.get("/api/student-tools/readiness", headers=self.headers(self.student)).json()
        self.assertEqual((empty["score"], empty["coverage"]), (None, 0))
        analysed = self.client.post(f"/api/ats/analyze/{self.application.id}", headers=self.headers(self.student))
        self.assertEqual(analysed.status_code, 200, analysed.text)
        ats_score = analysed.json()["score"]
        with self.Session() as db:
            exam = AssessmentExam(title="Synthetic aptitude", created_by=self.admin.id)
            db.add(exam); db.commit()
            db.add_all([
                AssessmentAttempt(exam_id=exam.id, user_id=self.student.id, status="submitted", percentage=80,
                                  submitted_at=datetime.utcnow(), result_json=json.dumps({"weak_topics": ["Joins"]})),
                AssessmentAttempt(exam_id=exam.id, user_id=self.student.id, status="submitted", percentage=50, submitted_at=datetime.utcnow()),
                AssessmentAttempt(exam_id=exam.id, user_id=self.student.id, status="pending_review", percentage=5, submitted_at=datetime.utcnow()),
                AssessmentAttempt(exam_id=exam.id, user_id=self.other.id, status="submitted", percentage=0, submitted_at=datetime.utcnow()),
            ])
            session = InterviewSession(application_id=self.application.id, candidate_id=self.student.id, created_by=self.admin.id,
                                       scheduled_at=datetime.utcnow(), status="completed", completed_at=datetime.utcnow())
            db.add(session); db.commit()
            db.add_all([InterviewTurn(session_id=session.id, sequence=1, question="q", evaluation_json=json.dumps({"score": 50})),
                        InterviewTurn(session_id=session.id, sequence=2, question="q", evaluation_json=json.dumps({"score": 70}))])
            db.add(PracticeInterview(user_id=self.student.id, title="Practice", status="completed", completed_at=datetime.utcnow(),
                                     summary_json=json.dumps({"overall_score": 80})))
            db.add(PracticeInterview(user_id=self.student.id, title="Ended early", status="ended", summary_json=json.dumps({"overall_score": 0})))
            db.commit()
        result = self.client.get("/api/student-tools/readiness", headers=self.headers(self.student)).json()
        areas = {area["key"]: area for area in result["areas"]}
        self.assertEqual((areas["resume"]["value"], areas["assessments"]["value"], areas["interviews"]["value"]), (round(ats_score), 65, 70))
        self.assertEqual((areas["assessments"]["results"], areas["interviews"]["results"]), (2, 2))
        self.assertEqual(result["score"], round((round(ats_score) + 65 + 70) / 3))
        self.assertTrue(any("Joins" in tip["text"] for tip in result["tips"]))
        # Changing the job's criteria makes the analysis stale, so the resume area drops out.
        with self.Session() as db:
            db.get(Job, self.job.id).required_skills = "Python\nRust"
            db.commit()
        stale = self.client.get("/api/student-tools/readiness", headers=self.headers(self.student)).json()
        self.assertEqual(({area["key"]: area for area in stale["areas"]}["resume"]["value"], stale["coverage"]), (None, 2))
        self.assertEqual(self.client.get("/api/student-tools/readiness", headers=self.headers(self.admin)).status_code, 403)
        self.assertEqual(self.client.get("/api/student-tools/readiness").status_code, 401)


if __name__ == "__main__":
    unittest.main()
