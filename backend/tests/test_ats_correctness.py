"""Synthetic regression coverage for the Stage 3 ATS findings."""

import io
import json
import os
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

os.environ["HIREX_SECRET"] = "stage3-ats-test-secret-only"

from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import token_for
from app.database import Application, ATSResult, Base, Job, Resume, User, get_db
from app.services.scoring import analyze, education_eligibility


def score_job(*, minimum_score=60, required_skills=""):
    return SimpleNamespace(
        title="Synthetic Engineer",
        description="Build reliable software with Python.",
        minimum_score=minimum_score,
        required_skills=required_skills,
        optional_skills="",
    )


class AtsScoringRegressionTests(unittest.TestCase):
    def test_minimum_score_boundaries_preserve_zero_and_configured_values(self):
        resume = "Summary\nPython engineer.\nSkills\nPython\nProjects\nBuilt Python tools for data processing."
        for threshold in (0, 1, 60, 100):
            with self.subTest(threshold=threshold):
                total, details = analyze(resume, score_job(minimum_score=threshold))
                self.assertEqual(details["minimum_required_score"], threshold)
                self.assertEqual(
                    details["qualification_status"],
                    "QUALIFIED" if total >= threshold else "NOT QUALIFIED",
                )

    def test_related_technology_does_not_satisfy_exact_required_skill_gate(self):
        total, related = analyze(
            "Projects\nImage Classifier: Built a CNN model in Python to classify images with 91% accuracy.",
            score_job(minimum_score=0, required_skills="TensorFlow"),
        )
        evidence = related["required_skills"][0]
        self.assertFalse(evidence["exact_match"])
        self.assertTrue(evidence["matched"], "Related evidence remains visible as an evidence signal.")
        self.assertEqual(related["related_skills"], [evidence])
        self.assertEqual(related["qualification_status"], "NOT QUALIFIED")
        self.assertGreaterEqual(total, 0)

        _, exact = analyze(
            "Projects\nImage Classifier: Built a CNN model using TensorFlow and Python.",
            score_job(minimum_score=0, required_skills="TensorFlow"),
        )
        self.assertTrue(exact["required_skills"][0]["exact_match"])
        self.assertEqual(exact["qualification_status"], "QUALIFIED")

    def test_missing_education_is_not_an_eligibility_failure_or_ats_failure(self):
        education = education_eligibility({"education": ""})
        self.assertEqual(education["status"], "Not Available")
        self.assertIsNone(education["eligible"])

        total, details = analyze(
            "Summary\nSoftware engineer with project experience.\nProjects\nBuilt reliable tools for users.",
            score_job(minimum_score=0),
        )
        self.assertEqual(details["education_eligibility"]["status"], "Not Available")
        self.assertIsNone(details["education_eligibility"]["eligible"])
        self.assertEqual(details["qualification_status"], "QUALIFIED")
        self.assertGreaterEqual(total, 0)

    def test_education_eligibility_does_not_change_ats_score_or_qualification(self):
        resume = "Summary\nPython engineer.\nSkills\nPython\nProjects\nBuilt Python tools."
        with patch("app.services.scoring.education_eligibility", return_value={"eligible": None, "status": "Not Available"}):
            missing_score, missing = analyze(resume, score_job(minimum_score=0))
        with patch("app.services.scoring.education_eligibility", return_value={"eligible": False, "status": "Not Qualified"}):
            failed_score, failed = analyze(resume, score_job(minimum_score=0))
        self.assertEqual(missing_score, failed_score)
        self.assertEqual(missing["qualification_status"], failed["qualification_status"])


class AtsReportConsistencyTests(unittest.TestCase):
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
            self.admin = User(name="Synthetic Recruiter", email="stage3-admin@example.test", password_hash="unused", role="admin", email_verified=True)
            self.student = User(name="Synthetic Candidate", email="stage3-student@example.test", password_hash="unused", role="student", email_verified=True)
            db.add_all([self.admin, self.student])
            db.commit()
            self.job = Job(
                title="Original Synthetic Role",
                description="Build Python applications for customers.",
                minimum_score=0,
                required_skills="Python",
                optional_skills="SQL",
                active=True,
                created_by=self.admin.id,
            )
            db.add(self.job)
            db.commit()
            self.application = Application(student_id=self.student.id, job_id=self.job.id)
            db.add(self.application)
            db.commit()
            self.resume = Resume(
                student_id=self.student.id,
                application_id=self.application.id,
                filename="synthetic.txt",
                file_path="/synthetic/not-a-real-file.txt",
                extracted_text="Summary\nPython engineer.\nSkills\nPython, SQL\nProjects\nBuilt Python tools for users.",
            )
            db.add(self.resume)
            db.commit()

        self.admin_headers = {"Authorization": f"Bearer {token_for(self.admin)}"}
        self.student_headers = {"Authorization": f"Bearer {token_for(self.student)}"}

    def tearDown(self):
        main.app.dependency_overrides.pop(get_db, None)
        self.client.close()
        self.engine.dispose()

    def test_analysis_dashboard_detail_and_exports_mark_stale_results_consistently(self):
        analyzed = self.client.post(
            f"/api/ats/analyze/{self.application.id}",
            headers=self.student_headers,
        )
        self.assertEqual(analyzed.status_code, 200, analyzed.text)
        original_score = analyzed.json()["score"]
        self.assertFalse(analyzed.json()["is_stale"])
        self.assertEqual(analyzed.json()["job_context"]["title"], "Original Synthetic Role")

        current_result = self.client.get(f"/api/ats/{self.application.id}", headers=self.student_headers)
        self.assertEqual(current_result.status_code, 200, current_result.text)
        self.assertFalse(current_result.json()["is_stale"])

        current_apps = self.client.get("/api/applications/my", headers=self.student_headers)
        self.assertEqual(current_apps.status_code, 200, current_apps.text)
        self.assertEqual(current_apps.json()[0]["score"], original_score)
        self.assertFalse(current_apps.json()[0]["analysis_stale"])

        changed = self.client.put(
            f"/api/jobs/{self.job.id}",
            headers=self.admin_headers,
            json={
                "title": "Updated Synthetic Role",
                "description": "Build Python and database applications for customers.",
                "minimum_score": 0,
                "required_skills": ["Python"],
                "optional_skills": ["SQL"],
                "active": True,
            },
        )
        self.assertEqual(changed.status_code, 200, changed.text)

        stale_result = self.client.get(f"/api/ats/{self.application.id}", headers=self.student_headers)
        self.assertTrue(stale_result.json()["is_stale"])
        self.assertEqual(stale_result.json()["qualification_status"], "STALE")
        self.assertEqual(stale_result.json()["job_context"]["title"], "Original Synthetic Role")
        self.assertEqual(stale_result.json()["score"], original_score)

        stale_apps = self.client.get("/api/applications/my", headers=self.student_headers).json()[0]
        self.assertTrue(stale_apps["analysis_stale"])
        self.assertEqual(stale_apps["analysis_job_title"], "Original Synthetic Role")
        self.assertEqual(stale_apps["status"], "Reanalysis Required")
        self.assertEqual(stale_apps["current_stage"], "ATS Reanalysis Required")
        self.assertIsNone(stale_apps["score"])
        self.assertEqual(stale_apps["historical_score"], original_score)

        candidate_detail = self.client.get(
            f"/api/admin/candidates/{self.student.id}", headers=self.admin_headers,
        )
        application_view = candidate_detail.json()["applications"][0]
        self.assertTrue(application_view["analysis_stale"])
        self.assertTrue(application_view["analysis"]["is_stale"])
        self.assertEqual(application_view["analysis"]["score"], original_score)
        self.assertEqual(application_view["analysis"]["job_context"]["title"], "Original Synthetic Role")

        analytics = self.client.get("/api/admin/analytics", headers=self.admin_headers)
        self.assertEqual(analytics.status_code, 200, analytics.text)
        self.assertEqual(analytics.json()["stale_analyses"], 1)
        self.assertEqual(analytics.json()["screened"], 0)

        pdf = self.client.get(f"/api/reports/{self.application.id}/pdf", headers=self.student_headers)
        self.assertEqual(pdf.status_code, 200, pdf.text[:200])
        self.assertGreater(len(pdf.content), 500)
        with self.Session() as db:
            application = db.get(Application, self.application.id)
            pages = main._ats_export_pages(application, stale_result.json())
        overview = dict(pages[0][1])
        self.assertIn("Original Synthetic Role", overview["Role as analyzed"][0])
        self.assertIn("Stale", overview["Analysis freshness"][0])

        docx = self.client.get(f"/api/reports/{self.application.id}/docx", headers=self.student_headers)
        self.assertEqual(docx.status_code, 200, docx.text[:200])
        doc = Document(io.BytesIO(docx.content))
        docx_text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
        self.assertIn("Original Synthetic Role", docx_text)
        self.assertIn("Stale", docx_text)

        with self.Session() as db:
            stored = db.query(ATSResult).filter_by(application_id=self.application.id).one()
            self.assertEqual(stored.overall_score, original_score)
            self.assertEqual(json.loads(stored.details)["job_context"]["title"], "Original Synthetic Role")

    def test_resume_change_also_marks_saved_analysis_stale(self):
        analyzed = self.client.post(f"/api/ats/analyze/{self.application.id}", headers=self.student_headers)
        self.assertEqual(analyzed.status_code, 200, analyzed.text)
        with self.Session() as db:
            resume = db.query(Resume).filter_by(application_id=self.application.id).one()
            resume.extracted_text += "\nAdditional synthetic evidence."
            db.commit()
        result = self.client.get(f"/api/ats/{self.application.id}", headers=self.student_headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["is_stale"])


if __name__ == "__main__":
    unittest.main()
