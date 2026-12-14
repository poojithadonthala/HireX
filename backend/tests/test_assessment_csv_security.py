"""Synthetic CSV export safety tests; run only from a disposable backend copy."""

import csv
import io
import os
import unittest
from datetime import datetime

os.environ["HIREX_SECRET"] = "stage2-csv-test-secret-only"

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.auth import token_for
from app.assessment_api import _safe_csv_cell
from app.assessment_models import AssessmentAttempt, AssessmentExam
from app.database import Base, User, get_db


class AssessmentCsvSecurityTests(unittest.TestCase):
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
            self.admin = User(
                name="Synthetic Admin", email="http-admin@example.test", register_number=None,
                password_hash="unused", role="admin", email_verified=True,
            )
            self.student = User(
                name="=1+1", email="+SUM(1,1)@example.test", register_number="\t=cmd|'/C calc'!A0",
                password_hash="unused", role="student", email_verified=True,
            )
            db.add_all([self.admin, self.student])
            db.commit()
            self.exam = AssessmentExam(
                title='@HYPERLINK("https://example.invalid","Open")',
                description="Synthetic export fixture",
                assessment_type="technical",
                status="published",
                duration_minutes=30,
                passing_marks=0,
                attempt_limit=1,
                answer_release="immediate",
                audience="all",
                audience_data="{}",
                is_practice=False,
                created_by=self.admin.id,
            )
            db.add(self.exam)
            db.commit()
            self.attempt = AssessmentAttempt(
                exam_id=self.exam.id,
                user_id=self.student.id,
                status="submitted",
                started_at=datetime(2026, 1, 2, 3, 4, 5),
                score=5,
                max_marks=10,
                percentage=50,
                time_taken_seconds=30,
                result_json="{}",
            )
            db.add(self.attempt)
            db.commit()

            self.clean_exam = AssessmentExam(
                title="技能評価 — Résumé 🚀",
                description="Unicode export fixture",
                assessment_type="technical",
                status="published",
                duration_minutes=30,
                passing_marks=0,
                attempt_limit=1,
                answer_release="immediate",
                audience="all",
                audience_data="{}",
                is_practice=False,
                created_by=self.admin.id,
            )
            db.add(self.clean_exam)
            db.commit()
            self.clean_attempt = AssessmentAttempt(
                exam_id=self.clean_exam.id,
                user_id=self.student.id,
                status="submitted",
                started_at=datetime(2026, 1, 3, 3, 4, 5),
                score=0,
                max_marks=0,
                percentage=0,
                time_taken_seconds=0,
                result_json="{}",
            )
            db.add(self.clean_attempt)
            db.commit()

        self.admin_headers = {"Authorization": f"Bearer {token_for(self.admin)}"}
        self.student_headers = {"Authorization": f"Bearer {token_for(self.student)}"}

    def tearDown(self):
        main.app.dependency_overrides.pop(get_db, None)
        self.client.close()
        self.engine.dispose()

    def test_safe_cell_handles_formula_markers_normal_empty_and_unicode(self):
        malicious_values = [
            "=1+1", "+SUM(1,1)", "-1+1", "@HYPERLINK(\"https://example.invalid\")",
            "\t=1+1", "\r=1+1", "\n=1+1", "  =1+1", "\t  +SUM(1,1)", "\ufeff=1+1",
        ]
        for value in malicious_values:
            with self.subTest(value=value):
                self.assertEqual(_safe_csv_cell(value), "'" + value)

        self.assertEqual(_safe_csv_cell("ordinary text, with punctuation"), "ordinary text, with punctuation")
        self.assertEqual(_safe_csv_cell(""), "")
        self.assertEqual(_safe_csv_cell("技能評価 — Résumé 🚀"), "技能評価 — Résumé 🚀")
        self.assertEqual(_safe_csv_cell(0), 0)
        self.assertEqual(_safe_csv_cell(12.5), 12.5)

    def test_admin_attempt_export_neutralizes_candidate_fields_and_preserves_columns(self):
        response = self.client.get(
            f"/api/assessments/reports/attempts.csv?exam_id={self.exam.id}",
            headers=self.admin_headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        rows = list(csv.reader(io.StringIO(response.text)))
        self.assertEqual(
            rows[0],
            ["Student", "Email", "Register number", "Attempt date", "Status", "Score", "Maximum marks", "Percentage", "Time seconds", "Pass/fail"],
        )
        self.assertEqual(rows[1][0:3], ["'=1+1", "'+SUM(1,1)@example.test", "'\t=cmd|'/C calc'!A0"])
        self.assertEqual(rows[1][5:9], ["5.0", "10.0", "50.0", "30"])

    def test_student_export_neutralizes_exam_title_and_preserves_unicode_and_empty(self):
        response = self.client.get(
            "/api/assessments/reports/my-attempts.csv",
            headers=self.student_headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        rows = list(csv.reader(io.StringIO(response.text)))
        self.assertEqual(rows[0], ["Assessment", "Attempt date", "Status", "Score", "Maximum marks", "Percentage", "Time seconds"])
        self.assertEqual(rows[1][0], "'@HYPERLINK(\"https://example.invalid\",\"Open\")")
        self.assertEqual(rows[2][0], "技能評価 — Résumé 🚀")

        with self.Session() as db:
            student = db.get(User, self.student.id)
            student.register_number = None
            db.commit()
        empty_response = self.client.get(
            f"/api/assessments/reports/attempts.csv?exam_id={self.exam.id}",
            headers=self.admin_headers,
        )
        self.assertEqual(empty_response.status_code, 200, empty_response.text)
        empty_rows = list(csv.reader(io.StringIO(empty_response.text)))
        self.assertEqual(empty_rows[1][2], "")


if __name__ == "__main__":
    unittest.main()
