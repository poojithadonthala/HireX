"""Context events recorded during AI interviews, and the object events added to monitored tests."""
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ.setdefault("HIREX_SECRET", "synthetic-interview-monitoring-secret-that-is-long-enough")

from app import interview_api
from app.assessment_api import MONITORING_EVENT_TYPES
from app.interview_models import InterviewEvent, InterviewSession, InterviewTurn
from test_recruiter_tools import RecruiterToolsHttpBase


class InterviewMonitoringHttpTests(RecruiterToolsHttpBase):
    def seed(self):
        with self.Session() as db:
            self.session = InterviewSession(application_id=self.alice_app.id, candidate_id=self.alice.id, created_by=self.admin.id,
                                            scheduled_at=datetime.utcnow() - timedelta(minutes=5), started_at=datetime.utcnow() - timedelta(minutes=5),
                                            duration_minutes=30, grace_minutes=2, status="in_progress", context_json="{}")
            db.add(self.session); db.commit()

    def send(self, events, user=None):
        return self.client.post(f"/api/interviews/{self.session.id}/events", json={"events": events}, headers=self.headers(user or self.alice))

    def stored(self):
        with self.Session() as db:
            rows = db.query(InterviewEvent).filter_by(session_id=self.session.id).order_by(InterviewEvent.occurred_at).all()
            return [(row.event_type, row.duration_seconds, row.occurred_at) for row in rows]

    def update(self, **values):
        with self.Session() as db:
            row = db.get(InterviewSession, self.session.id)
            for name, value in values.items():
                setattr(row, name, value)
            db.commit()

    def report(self, user=None):
        return self.client.get(f"/api/interviews/{self.session.id}", headers=self.headers(user or self.admin)).json()

    def test_events_keep_their_time_and_length_and_unknown_ones_are_ignored(self):
        saved = self.send([{"type": "phone_visible", "duration_seconds": 6, "seconds_ago": 40}, {"type": "book_visible", "duration_seconds": 3, "seconds_ago": 20},
                           {"type": "copy_attempt"}, {"type": "looks_nervous"}, "page_hidden", "made_up", ""])
        self.assertEqual(saved.status_code, 200, saved.text)
        rows = self.stored()
        self.assertEqual([(kind, length) for kind, length, _at in rows][:2], [("phone_visible", 6), ("book_visible", 3)])
        self.assertEqual({kind for kind, _length, _at in rows}, {"phone_visible", "book_visible", "copy_attempt", "page_hidden"})
        self.assertAlmostEqual((datetime.utcnow() - rows[0][2]).total_seconds(), 40, delta=5)

    def test_an_event_is_never_dated_before_the_interview_began(self):
        started = datetime.utcnow() - timedelta(seconds=30)
        self.update(started_at=started)
        self.send([{"type": "no_face", "duration_seconds": 9, "seconds_ago": 7000}])
        self.assertEqual(self.stored()[0][2], started)

    def test_sound_is_not_accepted_because_candidates_speak(self):
        self.send([{"type": "sound_activity", "duration_seconds": 5}])
        self.assertEqual(self.stored(), [])

    def test_only_the_candidate_can_send_events(self):
        self.assertEqual(self.send([{"type": "page_hidden"}], self.bob).status_code, 403)
        self.assertEqual(self.send([{"type": "page_hidden"}], self.admin).status_code, 403)
        self.assertEqual(self.client.post(f"/api/interviews/{self.session.id}/events", json={"events": []}).status_code, 401)
        self.assertEqual(self.stored(), [])

    def test_nothing_is_recorded_during_a_break_or_after_the_end(self):
        self.update(paused_at=datetime.utcnow())
        self.assertEqual(self.send([{"type": "phone_visible", "duration_seconds": 4}]).json(), {"saved": False, "paused": True})
        self.update(paused_at=None, status="completed")
        self.assertEqual(self.send([{"type": "phone_visible", "duration_seconds": 4}]).status_code, 409)
        self.assertEqual(self.stored(), [])

    def test_bad_values_are_refused_and_the_total_is_capped(self):
        for bad in ({"type": "no_face", "duration_seconds": 0}, {"type": "no_face", "duration_seconds": 3601}, {"type": "no_face", "seconds_ago": -1}, {"type": ""}, {}):
            self.assertEqual(self.send([bad]).status_code, 422, bad)
        self.assertEqual(self.send([{"type": "page_hidden"}] * 51).status_code, 422)
        with patch.object(interview_api, "MAX_EVENTS_PER_INTERVIEW", 3):
            self.send([{"type": "window_blur", "duration_seconds": 3}] * 2)
            self.send([{"type": "window_blur", "duration_seconds": 3}] * 5)
        self.assertEqual(len(self.stored()), 3)

    def test_the_recruiter_sees_the_events_and_the_candidate_does_not(self):
        self.send([{"type": "monitoring_started", "seconds_ago": 60}, {"type": "laptop_visible", "duration_seconds": 12, "seconds_ago": 30}])
        monitoring = self.report()["monitoring"]
        self.assertEqual(monitoring["counts"], {"monitoring_started": 1, "laptop_visible": 1})
        self.assertEqual((monitoring["events"][1]["type"], monitoring["events"][1]["duration_seconds"]), ("laptop_visible", 12))
        self.assertTrue(monitoring["events"][1]["occurred_at"].endswith("Z"))
        self.assertIn("not evidence of misconduct", monitoring["note"])
        self.assertNotIn("monitoring", self.report(self.alice))
        self.update(status="completed")
        own = self.report(self.alice)
        self.assertEqual((own["monitoring"], own["tab_events"]), (None, []))


    def test_the_ai_notes_about_an_answer_go_to_the_recruiter_only(self):
        notes = {"score": 70, "confidence": "low", "evidence": ["the query in mind"], "strengths": ["Clear"], "improvements": ["Add an example"],
                 "follow_up_needed": True, "follow_up_reason": "Vague on trade-offs", "human_review": True}
        feedback = {key: notes[key] for key in ("score", "evidence", "strengths", "improvements")}
        with self.Session() as db:
            turn = InterviewTurn(session_id=self.session.id, sequence=1, question="How do you index a table?", competency="SQL", rationale="Probe the resume claim")
            db.add(turn); db.commit()
            turn_id = turn.id
        path = f"/api/interviews/{self.session.id}"
        with patch.object(interview_api, "evaluate_answer", return_value=notes):
            saved = self.client.post(f"{path}/answer", json={"question_id": turn_id, "answer": "With the query in mind"}, headers=self.headers(self.alice))
        self.assertEqual(saved.json()["evaluation"], feedback)
        finished = self.client.post(f"{path}/complete", headers=self.headers(self.alice)).json()
        again = self.client.post(f"{path}/complete", headers=self.headers(self.alice)).json()
        for own in (finished, again, self.report(self.alice)):
            self.assertEqual(own["turns"][0]["evaluation"], feedback)
            self.assertNotIn("rationale", own["turns"][0])
        recruiter = self.report()["turns"][0]
        self.assertEqual((recruiter["evaluation"], recruiter["rationale"]), (notes, "Probe the resume claim"))

    def test_a_student_can_read_their_own_report_without_the_recruiter_parts(self):
        with self.Session() as db:
            db.add(InterviewTurn(session_id=self.session.id, sequence=1, question="How do you index a table?", competency="SQL", answer="With the query in mind",
                                 response_id="r-1", evaluation_json=json.dumps({"score": 70, "strengths": ["Clear"], "improvements": ["Add an example"]})))
            db.commit()
        self.assertNotIn("turns", self.report(self.alice))
        self.update(status="completed", review_notes="Synthetic private note")
        own = self.report(self.alice)
        self.assertEqual((own["turns"][0]["answer"], own["turns"][0]["evaluation"]["score"]), ("With the query in mind", 70))
        self.assertEqual((own["review_notes"], own["monitoring"], own["tab_events"]), ("", None, []))
        self.assertEqual(self.report()["review_notes"], "Synthetic private note")
        other = self.client.get(f"/api/interviews/{self.session.id}", headers=self.headers(self.bob))
        self.assertEqual(other.status_code, 403)


class TestMonitoringObjectEvents(unittest.TestCase):
    def test_object_events_belong_to_camera_monitoring_only(self):
        objects = {"phone_visible", "book_visible", "laptop_visible", "screen_visible"}
        self.assertLessEqual(objects, MONITORING_EVENT_TYPES["camera"])
        self.assertFalse(objects & MONITORING_EVENT_TYPES["browser"])


del RecruiterToolsHttpBase
