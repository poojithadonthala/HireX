import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .auth import current_user, require_admin
from .database import CLOSED_DECISIONS, Application, ATSResult, Job, Resume, User, get_db
from .interview_models import InterviewEvent, InterviewSession, InterviewTurn
from .notifications_api import notify
from .services.interview_service import evaluate_answer, next_question, provider_status, strip_contact_details

router = APIRouter(prefix="/api/interviews", tags=["AI interviews"])
# A candidate may pause a live interview twice, for up to 10 minutes in total, and only between questions, so no
# question is on screen during a break. Past the allowance the clock runs again on its own.
MAX_PAUSES = 2
PAUSE_LIMIT_SECONDS = 600
PAUSED_MESSAGE = "This interview is paused. Continue it to carry on."
# Neutral context a candidate's browser may record during an interview, for a recruiter to review. Sound is left out
# because candidates are expected to speak. Events never change a score or end an interview.
INTERVIEW_EVENT_TYPES = {
    "monitoring_started", "checks_unavailable", "page_hidden", "page_visible", "window_blur", "copy_attempt", "large_paste",
    "camera_ended", "no_face", "multiple_faces", "phone_visible", "book_visible", "laptop_visible", "screen_visible",
}
MAX_EVENTS_PER_INTERVIEW = 500
VIDEO_DIR = Path(__file__).resolve().parents[1] / "uploads" / "interviews"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)


@router.get("/status")
def interview_status(user: User = Depends(current_user)):
    return provider_status()


class ScheduleInput(BaseModel):
    application_id: int
    interview_type: str = Field(default="technical", pattern="^(technical|hr)$")
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, ge=10, le=120)
    grace_minutes: int = Field(default=3, ge=0, le=10)


class RescheduleInput(BaseModel):
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, ge=10, le=120)
    grace_minutes: int = Field(default=3, ge=0, le=10)


class StartInput(BaseModel):
    video_consent: bool


class AnswerInput(BaseModel):
    question_id: str
    answer: str = Field(min_length=1, max_length=12000)


class InterviewEventInput(BaseModel):
    type: str = Field(min_length=1, max_length=40)
    duration_seconds: int | None = Field(default=None, ge=1, le=3600)
    # How long before this request the event began; events are sent in batches every few seconds.
    seconds_ago: int = Field(default=0, ge=0, le=7200)


class EventsInput(BaseModel):
    # A plain event name is still accepted for an event that is happening now.
    events: list[str | InterviewEventInput] = Field(max_length=50)


class ReviewInput(BaseModel):
    notes: str = Field(default="", max_length=5000)


def _session(db: Session, session_id: str, user: User, *, admin_only: bool = False) -> InterviewSession:
    session = db.get(InterviewSession, session_id)
    if not session:
        raise HTTPException(404, "Interview not found.")
    if admin_only and user.role != "admin":
        raise HTTPException(403, "Recruiter access required.")
    if user.role != "admin" and session.candidate_id != user.id:
        raise HTTPException(403, "You can only access your own interview.")
    return session


def _candidate_session(db: Session, session_id: str, user: User) -> InterviewSession:
    if user.role != "student":
        raise HTTPException(403, "Candidate access required.")
    return _session(db, session_id, user)


def _context(db: Session, application: Application) -> dict:
    job = db.get(Job, application.job_id)
    resume = db.query(Resume).filter_by(application_id=application.id).first()
    if not job or not resume:
        raise HTTPException(422, "This candidate needs an application and uploaded resume before an interview can be scheduled.")
    result = db.query(ATSResult).filter_by(application_id=application.id).first()
    analysis = {}
    if result:
        try:
            analysis = json.loads(result.details)
        except (TypeError, json.JSONDecodeError):
            analysis = {}
    coverage_targets = [{"type": "skill", "name": name} for name in job.required_skills.splitlines() + job.optional_skills.splitlines() if name.strip()]
    project_analysis = analysis.get("project_analysis", {}) if isinstance(analysis, dict) else {}
    project_list = project_analysis.get("projects", []) if isinstance(project_analysis, dict) else []
    for project in project_list if isinstance(project_list, list) else []:
        if isinstance(project, dict) and project.get("project_name"):
            coverage_targets.append({"type": "project", "name": str(project["project_name"])})
    experience_analysis = analysis.get("experience_analysis", {}) if isinstance(analysis, dict) else {}
    experience_list = experience_analysis if isinstance(experience_analysis, list) else next(
        (experience_analysis.get(key) for key in ("experiences", "roles", "items", "positions")
         if isinstance(experience_analysis, dict) and isinstance(experience_analysis.get(key), list)), [])
    for experience in experience_list:
        if isinstance(experience, dict):
            label = experience.get("role") or experience.get("title") or experience.get("position") or experience.get("company")
            if label:
                coverage_targets.append({"type": "experience", "name": str(label)})
    # Remove exact duplicate targets while retaining their original order.
    unique_targets = {}
    for item in coverage_targets:
        unique_targets.setdefault((item["type"], item["name"].casefold()), item)
    coverage_targets = list(unique_targets.values())
    resume_text = strip_contact_details(resume.extracted_text)
    return {
        "role": job.title, "job_description": job.description,
        "required_skills": job.required_skills.splitlines(), "preferred_skills": job.optional_skills.splitlines(),
        "resume": resume_text, "coverage_targets": coverage_targets,
        "resume_analysis": {key: analysis.get(key) for key in ("project_analysis", "experience_analysis", "certification_analysis", "required_skills", "optional_skills")},
    }


def _pause_credit(session: InterviewSession, now: datetime) -> int:
    """Seconds of pause that do not count towards the interview time, capped at the pause allowance."""
    used = int(session.paused_seconds or 0)
    if session.paused_at:
        used += max(0, int((now - session.paused_at).total_seconds()))
    return min(PAUSE_LIMIT_SECONDS, used)


def _elapsed(session: InterviewSession, now: datetime | None = None) -> float:
    """Interview time used so far, not counting paused time."""
    now = now or datetime.utcnow()
    return (now - session.started_at).total_seconds() - _pause_credit(session, now)


def _monitoring_json(events: list[InterviewEvent]) -> dict:
    counts: dict[str, int] = {}
    for event in events:
        counts[event.event_type] = counts.get(event.event_type, 0) + 1
    return {
        "events": [{"type": event.event_type, "duration_seconds": event.duration_seconds,
                    "occurred_at": event.occurred_at.isoformat() + "Z"} for event in events],
        "counts": counts,
        "note": "Context recorded during the interview for human review. It is not evidence of misconduct and does not change the score.",
    }


# The feedback a candidate may read. The rest of an evaluation (confidence, follow-up and review flags) is a note for the recruiter.
CANDIDATE_FEEDBACK_FIELDS = ("score", "evidence", "strengths", "improvements")


def _evaluation_json(turn: InterviewTurn, *, admin_view: bool) -> dict | None:
    evaluation = json.loads(turn.evaluation_json) if turn.evaluation_json else None
    if admin_view or not isinstance(evaluation, dict):
        return evaluation
    return {key: evaluation[key] for key in CANDIDATE_FEEDBACK_FIELDS if key in evaluation}


def _json(session: InterviewSession, db: Session, *, detail: bool = False, admin_view: bool = False) -> dict:
    turns = db.query(InterviewTurn).filter_by(session_id=session.id).order_by(InterviewTurn.sequence).all()
    row = {
        "id": session.id, "application_id": session.application_id, "candidate_id": session.candidate_id,
        "candidate_name": db.get(User, session.candidate_id).name,
        "job_title": db.get(Application, session.application_id).job.title,
        "interview_type": session.interview_type, "scheduled_at": session.scheduled_at.isoformat() + "Z",
        "duration_minutes": session.duration_minutes, "grace_minutes": session.grace_minutes,
        "status": session.status, "started_at": session.started_at.isoformat() + "Z" if session.started_at else None,
        "completed_at": session.completed_at.isoformat() + "Z" if session.completed_at else None,
        "turn_count": len(turns), "video_available": bool(session.video_path),
        "paused": bool(session.paused_at), "paused_at": session.paused_at.isoformat() + "Z" if session.paused_at else None,
        "paused_seconds": min(PAUSE_LIMIT_SECONDS, int(session.paused_seconds or 0)),
        "pause_count": int(session.pause_count or 0), "pauses_left": max(0, MAX_PAUSES - int(session.pause_count or 0)),
        "pause_limit_seconds": PAUSE_LIMIT_SECONDS,
        "pause_seconds_used": _pause_credit(session, datetime.utcnow()) if session.started_at else 0,
    }
    if detail:
        events = db.query(InterviewEvent).filter_by(session_id=session.id).order_by(InterviewEvent.occurred_at).all()
        covered = json.loads(turns[-1].coverage_json) if turns and turns[-1].coverage_json else []
        row.update({
            "turns": [{"id": turn.id, "sequence": turn.sequence, "question": turn.question,
                       "competency": turn.competency, **({"rationale": turn.rationale} if admin_view else {}),
                       "coverage": json.loads(turn.coverage_json) if turn.coverage_json else [],
                       "response_id": turn.response_id, "answer": turn.answer,
                       "evaluation": _evaluation_json(turn, admin_view=admin_view)}
                      for turn in turns],
            "coverage": [{**target, "covered": any(target["name"].casefold() == str(item).strip().casefold() for item in covered if str(item).strip())}
                         for target in json.loads(session.context_json).get("coverage_targets", [])],
            "tab_events": [{"event_type": event.event_type, "occurred_at": event.occurred_at.isoformat() + "Z"}
                           for event in events] if admin_view else [],
            "monitoring": _monitoring_json(events) if admin_view else None,
            "review_notes": (getattr(session, "review_notes", "") or "") if admin_view else "",
        })
    return row


@router.get("/options")
def options(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    rows = (db.query(Application).join(User, Application.student_id == User.id).join(Job, Application.job_id == Job.id)
            .filter(or_(Application.decision.is_(None), Application.decision.notin_(CLOSED_DECISIONS)))
            .order_by(Application.created_at.desc()).all())
    return [{"application_id": row.id, "candidate_id": row.student_id, "candidate_name": row.student.name,
             "candidate_email": row.student.email, "job_title": row.job.title,
             "has_resume": bool(db.query(Resume.id).filter_by(application_id=row.id).first())}
            for row in rows]


def _start_time(value: datetime) -> datetime:
    """Naive UTC start time; refuses a time in the past (one minute of slack for a minute-precision field)."""
    scheduled = value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    if scheduled < datetime.utcnow() - timedelta(minutes=1):
        raise HTTPException(422, "Choose a start time that is not in the past.")
    return scheduled


def _check_free(db: Session, candidate_id: int, scheduled: datetime, duration: int, grace: int, skip_id: str | None = None) -> None:
    window_start = scheduled - timedelta(minutes=15)
    window_end = scheduled + timedelta(minutes=duration + grace + 15)
    query = db.query(InterviewSession).filter(InterviewSession.candidate_id == candidate_id,
                                              InterviewSession.status.in_(["scheduled", "in_progress"]))
    if skip_id:
        query = query.filter(InterviewSession.id != skip_id)
    for existing in query.all():
        existing_end = existing.scheduled_at + timedelta(minutes=existing.duration_minutes + existing.grace_minutes + 15)
        if window_start < existing_end and existing.scheduled_at - timedelta(minutes=15) < window_end:
            raise HTTPException(409, "This candidate already has an interview scheduled during that time window.")


def _kind(row) -> str:
    return "HR" if row.interview_type == "hr" else "technical"


@router.post("")
def schedule(data: ScheduleInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    application = db.get(Application, data.application_id)
    if not application:
        raise HTTPException(404, "Application not found.")
    if application.decision in CLOSED_DECISIONS:
        raise HTTPException(409, "This application is closed, so no interview can be scheduled.")
    scheduled = _start_time(data.scheduled_at)
    context = _context(db, application)
    _check_free(db, application.student_id, scheduled, data.duration_minutes, data.grace_minutes)
    row = InterviewSession(application_id=application.id, candidate_id=application.student_id,
                           created_by=user.id, interview_type=data.interview_type, scheduled_at=scheduled,
                           duration_minutes=data.duration_minutes, grace_minutes=data.grace_minutes,
                           context_json=json.dumps(context, ensure_ascii=False))
    db.add(row)
    job = db.get(Job, application.job_id)
    notify(db, application.student_id, "AI interview scheduled",
           f"Your {'HR' if data.interview_type == 'hr' else 'technical'} AI interview for {job.title if job else 'your application'} "
           "is scheduled. Open AI Interviews to see the time and joining window.", "interviews")
    db.commit()
    db.refresh(row)
    return _json(row, db)


@router.post("/{session_id}/cancel")
def cancel(session_id: str, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Cancel an interview that has not started (including one whose join window was missed)."""
    row = _session(db, session_id, user, admin_only=True)
    if row.status != "scheduled":
        raise HTTPException(409, "Only an interview that has not started can be cancelled.")
    row.status = "cancelled"
    application = db.get(Application, row.application_id)
    job = db.get(Job, application.job_id) if application else None
    notify(db, row.candidate_id, "AI interview cancelled",
           f"Your {_kind(row)} AI interview for {job.title if job else 'your application'} has been cancelled. "
           "The recruiter will let you know if a new time is set.", "interviews")
    db.commit()
    db.refresh(row)
    return _json(row, db)


@router.put("/{session_id}/schedule")
def reschedule(session_id: str, data: RescheduleInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Move an interview that has not started to a new time."""
    row = _session(db, session_id, user, admin_only=True)
    if row.status != "scheduled":
        raise HTTPException(409, "Only an interview that has not started can be rescheduled.")
    application = db.get(Application, row.application_id)
    if application and application.decision in CLOSED_DECISIONS:
        raise HTTPException(409, "This application is closed, so the interview cannot be rescheduled.")
    scheduled = _start_time(data.scheduled_at)
    _check_free(db, row.candidate_id, scheduled, data.duration_minutes, data.grace_minutes, skip_id=row.id)
    row.scheduled_at = scheduled
    row.duration_minutes = data.duration_minutes
    row.grace_minutes = data.grace_minutes
    job = db.get(Job, application.job_id) if application else None
    notify(db, row.candidate_id, "AI interview rescheduled",
           f"Your {_kind(row)} AI interview for {job.title if job else 'your application'} has a new time. "
           "Open AI Interviews to see the time and joining window.", "interviews")
    db.commit()
    db.refresh(row)
    return _json(row, db)


@router.get("")
def list_interviews(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = db.query(InterviewSession)
    if user.role != "admin":
        query = query.filter_by(candidate_id=user.id)
    return [_json(row, db) for row in query.order_by(InterviewSession.scheduled_at.desc()).limit(250).all()]


@router.get("/analytics")
def interview_analytics(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    sessions = db.query(InterviewSession).order_by(InterviewSession.created_at.desc()).limit(1000).all()
    turns = db.query(InterviewTurn).filter(InterviewTurn.session_id.in_([row.id for row in sessions])).all() if sessions else []
    by_session: dict[str, list[InterviewTurn]] = {}
    scores: list[int] = []
    review_count = 0
    competency_counts: dict[str, int] = {}
    for turn in turns:
        by_session.setdefault(turn.session_id, []).append(turn)
        if turn.evaluation_json:
            evaluation = json.loads(turn.evaluation_json)
            if isinstance(evaluation.get("score"), (int, float)):
                scores.append(round(evaluation["score"]))
            if evaluation.get("human_review"):
                review_count += 1
        competency_counts[turn.competency] = competency_counts.get(turn.competency, 0) + 1
    summary = {status: sum(1 for row in sessions if row.status == status)
               for status in ("scheduled", "in_progress", "completed", "cancelled")}
    by_type = []
    for kind in ("technical", "hr"):
        rows = [row for row in sessions if row.interview_type == kind]
        type_scores = [evaluation["score"] for row in rows for turn in by_session.get(row.id, [])
                       if turn.evaluation_json and isinstance((evaluation := json.loads(turn.evaluation_json)).get("score"), (int, float))]
        by_type.append({"interview_type": kind, "sessions": len(rows), "completed": sum(row.status == "completed" for row in rows),
                        "answers_scored": len(type_scores), "average_score": round(sum(type_scores) / len(type_scores), 1) if type_scores else None})
    bands = [{"range": f"{low}–{high}", "count": sum(low <= score <= high for score in scores)}
             for low, high in ((0, 20), (21, 40), (41, 60), (61, 80), (81, 100))]
    departments: dict[str, list[int]] = {}
    for row in sessions:
        candidate = db.get(User, row.candidate_id)
        candidate_scores = [evaluation["score"] for turn in by_session.get(row.id, []) if turn.evaluation_json
                            and isinstance((evaluation := json.loads(turn.evaluation_json)).get("score"), (int, float))]
        if candidate_scores:
            departments.setdefault(candidate.department or "Not provided", []).extend(candidate_scores)
    return {"total_sessions": len(sessions), "sessions": summary, "answers_scored": len(scores),
            "average_score": round(sum(scores) / len(scores), 1) if scores else None,
            "human_review_answers": review_count, "score_distribution": bands, "by_type": by_type,
            "by_department": [{"department": name, "average_score": round(sum(values) / len(values), 1), "answers": len(values)}
                              for name, values in sorted(departments.items())],
            "competencies": [{"name": name, "question_count": count} for name, count in sorted(competency_counts.items(), key=lambda item: (-item[1], item[0]))[:20]]}


@router.get("/{session_id}")
def get_interview(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _session(db, session_id, user)
    if user.role != "admin" and row.status != "completed":
        return _json(row, db)
    return _json(row, db, detail=True, admin_view=user.role == "admin")


@router.post("/{session_id}/start")
def start(session_id: str, data: StartInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if not data.video_consent:
        raise HTTPException(422, "Video consent is required for this scheduled interview.")
    now = datetime.utcnow()
    if row.status != "scheduled":
        raise HTTPException(409, f"This interview is {row.status}.")
    if now < row.scheduled_at - timedelta(minutes=15) or now > row.scheduled_at + timedelta(minutes=15):
        raise HTTPException(409, "The interview join window is 15 minutes before or after its scheduled time.")
    row.status = "in_progress"
    row.started_at = now
    row.video_consent_at = now
    db.commit()
    return _json(row, db)


@router.post("/{session_id}/resume")
def resume(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress" or not row.video_consent_at:
        raise HTTPException(409, "This interview cannot be resumed.")
    return _json(row, db)


@router.post("/{session_id}/pause")
def pause(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The candidate takes a break between questions: the clock stops, up to the pause allowance."""
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress" or not row.started_at:
        raise HTTPException(409, "Only an interview in progress can be paused.")
    if row.paused_at:
        return _json(row, db)
    between_questions = "Submit your answer to the current question first. You can pause between questions."
    if db.query(InterviewTurn).filter_by(session_id=row.id, answer=None).first():
        raise HTTPException(409, between_questions)
    now = datetime.utcnow()
    generating_since = now - timedelta(seconds=45)  # the same window question() uses for its generation claim
    if row.generation_started_at and row.generation_started_at >= generating_since:
        raise HTTPException(409, "Your next question is being prepared. You can pause after you answer it.")
    if int(row.pause_count or 0) >= MAX_PAUSES:
        raise HTTPException(409, f"You have already used the {MAX_PAUSES} pauses allowed in this interview.")
    if _pause_credit(row, now) >= PAUSE_LIMIT_SECONDS:
        raise HTTPException(409, f"You have used all {PAUSE_LIMIT_SECONDS // 60} minutes of pause time for this interview.")
    if _elapsed(row, now) >= row.duration_minutes * 60:
        raise HTTPException(409, "The interview time is over, so it cannot be paused. Finish your current answer.")
    # Check and pause in one statement, so a question that starts generating or arrives meanwhile cannot slip into a break.
    pending = db.query(InterviewTurn.id).filter(InterviewTurn.session_id == row.id, InterviewTurn.answer.is_(None)).exists()
    claimed = db.query(InterviewSession).filter(
        InterviewSession.id == row.id,
        InterviewSession.status == "in_progress",
        InterviewSession.paused_at.is_(None),
        func.coalesce(InterviewSession.pause_count, 0) < MAX_PAUSES,
        or_(InterviewSession.generation_started_at.is_(None), InterviewSession.generation_started_at < generating_since),
        ~pending,
    ).update({InterviewSession.paused_at: now, InterviewSession.pause_count: func.coalesce(InterviewSession.pause_count, 0) + 1},
             synchronize_session=False)
    if not claimed:
        db.rollback()
        raise HTTPException(409, between_questions)
    db.add(InterviewEvent(session_id=row.id, event_type="interview_paused", occurred_at=now))
    db.commit()
    db.refresh(row)
    return _json(row, db)


@router.post("/{session_id}/continue")
def continue_interview(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """End the candidate's pause. The paused time (up to the allowance) is not counted."""
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress":
        raise HTTPException(409, "This interview is not in progress.")
    if not row.paused_at:
        return _json(row, db)
    now = datetime.utcnow()
    row.paused_seconds = _pause_credit(row, now)
    row.paused_at = None
    db.add(InterviewEvent(session_id=row.id, event_type="interview_resumed", occurred_at=now))
    db.commit()
    return _json(row, db)


@router.post("/{session_id}/question")
def question(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress" or not row.started_at:
        raise HTTPException(409, "Start the scheduled interview first.")
    if row.paused_at:
        raise HTTPException(409, PAUSED_MESSAGE)
    turns = db.query(InterviewTurn).filter_by(session_id=row.id).order_by(InterviewTurn.sequence).all()
    elapsed = _elapsed(row)
    if turns and not turns[-1].answer:
        if elapsed > (row.duration_minutes + row.grace_minutes) * 60:
            raise HTTPException(409, "The interview's finishing window is complete.")
        return {"question_id": turns[-1].id, "question": turns[-1].question, "competency": turns[-1].competency,
                "remaining_seconds": max(0, row.duration_minutes * 60 - int(elapsed))}
    deadline = row.duration_minutes * 60
    if elapsed >= deadline:
        raise HTTPException(409, "Interview time is complete. Your saved responses are ready for review.")
    context = json.loads(row.context_json)
    history = [{"question": t.question, "competency": t.competency, "answer": t.answer,
                "coverage": json.loads(t.coverage_json) if t.coverage_json else [],
                "evaluation": json.loads(t.evaluation_json) if t.evaluation_json else None} for t in turns]
    claim_time = datetime.utcnow()
    claimed = db.query(InterviewSession).filter(
        InterviewSession.id == row.id,
        InterviewSession.status == "in_progress",
        or_(InterviewSession.generation_started_at.is_(None),
            InterviewSession.generation_started_at < claim_time - timedelta(seconds=45)),
    ).update({InterviewSession.generation_started_at: claim_time}, synchronize_session=False)
    db.commit()
    if not claimed:
        raise HTTPException(409, "A question is already being prepared for this interview turn.")
    try:
        generated = next_question(context, history, row.interview_type, int(deadline - elapsed))
    except Exception:
        claimed_row = db.get(InterviewSession, row.id)
        if claimed_row:
            claimed_row.generation_started_at = None
            db.commit()
        raise
    turn = InterviewTurn(session_id=row.id, sequence=len(turns) + 1, question=generated["question"],
                         competency=generated["competency"], rationale=generated["rationale"],
                         coverage_json=json.dumps(generated["coverage"], ensure_ascii=False))
    row.generation_started_at = None
    db.add(turn)
    try:
        db.commit()
    except Exception:
        db.rollback()
        current = db.query(InterviewTurn).filter_by(session_id=row.id).order_by(InterviewTurn.sequence.desc()).first()
        if current and not current.answer:
            return {"question_id": current.id, "question": current.question, "competency": current.competency,
                    "remaining_seconds": max(0, deadline - int(elapsed))}
        raise HTTPException(409, "Another question is already being prepared for this interview turn.")
    db.refresh(row)
    if row.paused_at:
        # The candidate paused while this question was being prepared: keep it for after the break, unseen.
        raise HTTPException(409, PAUSED_MESSAGE)
    return {"question_id": turn.id, "question": turn.question, "competency": turn.competency,
            "remaining_seconds": max(0, deadline - int(elapsed))}


@router.post("/{session_id}/answer")
def answer(session_id: str, data: AnswerInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress":
        raise HTTPException(409, "This interview is not accepting answers.")
    if row.paused_at:
        raise HTTPException(409, PAUSED_MESSAGE)
    turn = db.get(InterviewTurn, data.question_id)
    if not turn or turn.session_id != row.id:
        raise HTTPException(404, "Interview question not found.")
    normalized = data.answer.strip()
    if not normalized:
        raise HTTPException(422, "Provide a non-empty answer before saving or evaluation.")
    if not turn.answer:
        if row.started_at and _elapsed(row) > (row.duration_minutes + row.grace_minutes) * 60:
            raise HTTPException(409, "The interview and its short finishing window have ended. Your earlier responses are saved.")
        turn.answer = normalized
        turn.response_id = str(uuid4())
        turn.answered_at = datetime.utcnow()
        db.commit()
    elif turn.answer != normalized:
        raise HTTPException(409, "This question already has a saved response.")
    if not turn.evaluation_json:
        context = json.loads(row.context_json)
        result = evaluate_answer(context, row.interview_type, turn.question, turn.competency, turn.answer)
        turn.evaluation_json = json.dumps(result, ensure_ascii=False)
        db.commit()
    return {"question_id": turn.id, "response_id": turn.response_id, "saved": True,
            "evaluation": _evaluation_json(turn, admin_view=False)}


@router.post("/{session_id}/events")
def record_events(session_id: str, data: EventsInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress":
        raise HTTPException(409, "This interview is not in progress.")
    if row.paused_at:
        # No question is on screen during a break (pauses happen only between questions), so leaving the tab is expected.
        return {"saved": False, "paused": True}
    now = datetime.utcnow()
    stored = db.query(func.count(InterviewEvent.id)).filter_by(session_id=row.id).scalar() or 0
    for item in data.events:
        name, duration, seconds_ago = (item, None, 0) if isinstance(item, str) else (item.type, item.duration_seconds, item.seconds_ago)
        if name not in INTERVIEW_EVENT_TYPES or stored >= MAX_EVENTS_PER_INTERVIEW:
            continue
        # A batch can arrive a little after its events happened, but never from before the interview began.
        occurred = max(row.started_at or now, now - timedelta(seconds=seconds_ago))
        db.add(InterviewEvent(session_id=row.id, event_type=name, duration_seconds=duration, occurred_at=occurred))
        stored += 1
    db.commit()
    return {"saved": True}


@router.post("/{session_id}/complete")
def complete(session_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if row.status == "completed":
        return _json(row, db, detail=True)
    if row.status != "in_progress":
        raise HTTPException(409, "This interview has not started.")
    pending = db.query(InterviewTurn).filter_by(session_id=row.id, answer=None).first()
    if pending and row.started_at and _elapsed(row) <= (row.duration_minutes + row.grace_minutes) * 60:
        raise HTTPException(409, "Finish or submit the current answer before ending the interview.")
    if row.paused_at:
        now = datetime.utcnow()
        row.paused_seconds = _pause_credit(row, now)
        row.paused_at = None
        db.add(InterviewEvent(session_id=row.id, event_type="interview_resumed", occurred_at=now))
    row.status = "completed"
    row.completed_at = datetime.utcnow()
    application = db.get(Application, row.application_id)
    job = db.get(Job, application.job_id) if application else None
    notify(db, row.created_by, "Interview completed",
           f"{user.name} completed the {'HR' if row.interview_type == 'hr' else 'technical'} interview"
           f"{' for ' + job.title if job else ''}. It is ready for review.", "interviews")
    db.commit()
    return _json(row, db, detail=True)


@router.post("/{session_id}/recording")
def upload_recording(session_id: str, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = _candidate_session(db, session_id, user)
    if row.status != "in_progress":
        raise HTTPException(403, "Only the candidate can upload the active interview recording.")
    if file.content_type not in {"video/webm", "video/mp4", "video/webm;codecs=vp8,opus", "video/webm;codecs=vp9,opus"}:
        raise HTTPException(415, "Upload the interview recording in WebM or MP4 format.")
    destination = VIDEO_DIR / f"{row.id}-{uuid4().hex}.video"
    total = 0
    try:
        with destination.open("wb") as output:
            while chunk := file.file.read(1024 * 1024):
                total += len(chunk)
                if total > 300 * 1024 * 1024:
                    raise HTTPException(413, "Interview recordings must be 300 MB or smaller.")
                output.write(chunk)
        if total == 0:
            raise HTTPException(400, "The interview recording is empty.")
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    if row.video_path:
        old = Path(row.video_path)
        if old.parent.resolve() == VIDEO_DIR.resolve():
            old.unlink(missing_ok=True)
    row.video_path = str(destination)
    db.commit()
    return {"saved": True, "bytes": total}


@router.get("/{session_id}/recording")
def get_recording(session_id: str, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _session(db, session_id, user, admin_only=True)
    if not row.video_path:
        raise HTTPException(404, "No recording has been uploaded for this interview.")
    path = Path(row.video_path)
    if path.parent.resolve() != VIDEO_DIR.resolve() or not path.is_file():
        raise HTTPException(404, "The interview recording is unavailable.")
    return FileResponse(path, media_type="video/webm", headers={"Cache-Control": "private, no-store"})


@router.delete("/{session_id}/recording")
def delete_recording(session_id: str, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _session(db, session_id, user, admin_only=True)
    if row.video_path:
        path = Path(row.video_path)
        if path.parent.resolve() == VIDEO_DIR.resolve():
            path.unlink(missing_ok=True)
        row.video_path = None
        db.commit()
    return {"deleted": True}


@router.put("/{session_id}/review")
def save_review(session_id: str, data: ReviewInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    row = _session(db, session_id, user, admin_only=True)
    row.review_notes = data.notes.strip()
    db.commit()
    return {"saved": True, "notes": row.review_notes}
