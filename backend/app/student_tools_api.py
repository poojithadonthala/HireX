"""Student self-service tools: resume vs any job description, and self-practice AI interviews.

Both are private to the student. Job-match results are not stored. Practice interviews are kept in
their own tables and never appear in recruiter interview lists, reviews or analytics.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .auth import current_user
from .database import Application, User, get_db
from .practice_models import PracticeInterview, PracticeInterviewTurn
from .services.documents import DocumentError, extract_document_text, matches_signature
from .services.interview_service import evaluate_answer, provider_status, strip_contact_details
from .services.job_match import compare, detect_skills, parse_skill_text
from .services.practice_interview import practice_question, summarize

router = APIRouter(prefix="/api/student-tools", tags=["Student tools"])

JD_FILE_LIMIT = 5 * 1024 * 1024
RESUME_FILE_LIMIT = 8 * 1024 * 1024
JD_MIN_CHARS = 50
JD_MAX_CHARS = 50_000
JOB_MATCH_INTERVAL_SECONDS = 3
DAILY_PRACTICE_LIMIT = 6
PRACTICE_ANSWER_MAX_CHARS = 5000
# HireX runs as a single API process; keyed by user id. A comparison takes a few seconds, so the
# cooldown counts from when the previous one finished, and only one can run per student at a time.
_last_job_match: dict[int, float] = {}
_running_job_match: set[int] = set()
_job_match_lock = threading.Lock()


def require_student(user: User = Depends(current_user)) -> User:
    if user.role != "student":
        raise HTTPException(403, "These tools are available to student accounts.")
    return user


def _decode(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


def _owned_application(db: Session, application_id: int, user: User) -> Application:
    application = db.get(Application, application_id)
    if not application or application.student_id != user.id:
        raise HTTPException(404, "Application not found.")
    if not application.resume:
        raise HTTPException(422, "That application has no resume yet. Upload one first or choose another resume.")
    return application


def _read_upload(file: UploadFile, *, allowed: set[str], limit: int, label: str) -> str:
    extension = Path(file.filename or "").suffix.lower().lstrip(".")
    if extension not in allowed:
        kinds = ", ".join(sorted(item.upper() for item in allowed))
        raise HTTPException(415, f"Upload the {label} as {kinds}.")
    raw = file.file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(413, f"The {label} must be {limit // (1024 * 1024)} MB or smaller.")
    if not raw or not matches_signature(raw, extension):
        raise HTTPException(415, f"This {label} file is not a readable {extension.upper()} document.")
    try:
        return extract_document_text(raw, extension)
    except DocumentError:
        raise HTTPException(422, f"Unable to read this {label}. Try another file or paste the text instead.") from None


# ---------------------------------------------------------------- resume vs any job description

@router.post("/job-match")
def job_match(
    title: str = Form(..., min_length=2, max_length=150),
    description: str = Form("", max_length=JD_MAX_CHARS),
    required_skills: str = Form("", max_length=4000),
    preferred_skills: str = Form("", max_length=4000),
    application_id: int | None = Form(None),
    jd_file: UploadFile | None = File(None),
    resume_file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_student),
):
    if (application_id is None) == (resume_file is None):
        raise HTTPException(422, "Choose one resume: one already uploaded to your applications, or a file for this comparison.")
    if jd_file is None and len((description or "").strip()) < JD_MIN_CHARS:
        raise HTTPException(422, f"Add the job description: paste at least {JD_MIN_CHARS} characters or upload it as a file.")
    # Throttle only requests that will read files and run the analysis.
    with _job_match_lock:
        if user.id in _running_job_match or time.monotonic() - _last_job_match.get(user.id, 0) < JOB_MATCH_INTERVAL_SECONDS:
            raise HTTPException(429, "Please wait a few seconds before comparing again.")
        _running_job_match.add(user.id)
    try:
        return _job_match(db, user, title, description, required_skills, preferred_skills, application_id, jd_file, resume_file)
    finally:
        _running_job_match.discard(user.id)
        _last_job_match[user.id] = time.monotonic()


def _job_match(db: Session, user: User, title: str, description: str, required_skills: str, preferred_skills: str,
               application_id: int | None, jd_file: UploadFile | None, resume_file: UploadFile | None) -> dict[str, Any]:
    if resume_file is not None:
        resume_text = _read_upload(resume_file, allowed={"pdf", "docx"}, limit=RESUME_FILE_LIMIT, label="resume")
        if len(resume_text.strip()) < 30:
            raise HTTPException(422, "Unable to read this resume. Please upload a PDF or DOCX with selectable text.")
        resume_source = {"type": "upload", "label": Path(resume_file.filename or "resume").name[:120]}
    else:
        application = _owned_application(db, application_id, user)
        resume_text = application.resume.extracted_text or ""
        resume_source = {"type": "application", "application_id": application.id,
                         "label": f"Resume for {application.job.title}"}
    if jd_file is not None:
        description = _read_upload(jd_file, allowed={"pdf", "docx", "txt"}, limit=JD_FILE_LIMIT, label="job description")
    description = (description or "").strip()[:JD_MAX_CHARS]
    if len(description) < JD_MIN_CHARS:
        raise HTTPException(422, f"Add the job description: paste at least {JD_MIN_CHARS} characters or upload it as a file.")
    required, preferred = parse_skill_text(required_skills), parse_skill_text(preferred_skills)
    source = "entered"
    if not required and not preferred:
        required, preferred = detect_skills(description)
        source = "detected"
    if not required and not preferred:
        raise HTTPException(422, "No skills from HireX's skill list were found in this description. "
                                 "Type the skills it asks for and compare again.")
    result = compare(resume_text, title.strip(), description, required, preferred)
    return {
        "title": title.strip(),
        "resume_source": resume_source,
        "criteria": {"required": required, "preferred": preferred, "source": source},
        "description_characters": len(description),
        # Lets the student start a practice interview for this job without pasting the description again.
        "description_excerpt": description[:6000],
        "saved": False,
        **result,
    }


# ---------------------------------------------------------------- self-practice AI interviews

class PracticeInput(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    focus: Literal["technical", "hr", "mixed"] = "mixed"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    question_count: int = Field(default=5, ge=3, le=10)
    job_description: str = Field(default="", max_length=JD_MAX_CHARS)
    skills: list[str] = Field(default_factory=list, max_length=25)
    resume_application_id: int | None = None

    @field_validator("skills")
    @classmethod
    def clean_skills(cls, value: list[str]) -> list[str]:
        return parse_skill_text("\n".join(str(item) for item in value))


class PracticeAnswerInput(BaseModel):
    question_id: str = Field(min_length=1, max_length=36)
    answer: str = Field(min_length=1, max_length=PRACTICE_ANSWER_MAX_CHARS)


def _turns(db: Session, practice: PracticeInterview) -> list[PracticeInterviewTurn]:
    return db.query(PracticeInterviewTurn).filter_by(practice_id=practice.id).order_by(PracticeInterviewTurn.sequence).all()


def _turn_json(turn: PracticeInterviewTurn) -> dict[str, Any]:
    return {"id": turn.id, "sequence": turn.sequence, "question": turn.question, "competency": turn.competency,
            "answer": turn.answer, "evaluation": _decode(turn.evaluation_json, None)}


def _practice_json(db: Session, practice: PracticeInterview, *, detail: bool = False) -> dict[str, Any]:
    turns = _turns(db, practice)
    summary = _decode(practice.summary_json, None)
    context = _decode(practice.context_json, {})
    row = {
        "id": practice.id, "title": practice.title, "focus": practice.focus, "difficulty": practice.difficulty,
        "question_count": practice.question_count, "status": practice.status,
        "created_at": practice.created_at.isoformat() + "Z",
        "completed_at": practice.completed_at.isoformat() + "Z" if practice.completed_at else None,
        "answered": sum(1 for turn in turns if turn.answer),
        "overall_score": (summary or {}).get("overall_score"),
    }
    if detail:
        row.update({
            "context": {"has_job_description": bool(context.get("job_description")), "skills": context.get("skills") or [],
                        "resume_label": context.get("resume_label")},
            "turns": [_turn_json(turn) for turn in turns],
            "summary": summary,
        })
    return row


def _owned_practice(db: Session, practice_id: str, user: User) -> PracticeInterview:
    practice = db.get(PracticeInterview, practice_id)
    if not practice or practice.user_id != user.id:
        raise HTTPException(404, "Practice interview not found.")
    return practice


@router.get("/practice-interviews")
def list_practice_interviews(db: Session = Depends(get_db), user: User = Depends(require_student)):
    rows = (db.query(PracticeInterview).filter_by(user_id=user.id)
            .order_by(PracticeInterview.created_at.desc()).limit(30).all())
    recent = datetime.utcnow() - timedelta(hours=24)
    started_today = db.query(PracticeInterview).filter(PracticeInterview.user_id == user.id,
                                                       PracticeInterview.created_at >= recent).count()
    return {"ai_ready": provider_status()["ai_ready"], "daily_limit": DAILY_PRACTICE_LIMIT,
            "remaining_today": max(0, DAILY_PRACTICE_LIMIT - started_today),
            "interviews": [_practice_json(db, row) for row in rows]}


@router.post("/practice-interviews")
def create_practice_interview(data: PracticeInput, db: Session = Depends(get_db), user: User = Depends(require_student)):
    if db.query(PracticeInterview).filter_by(user_id=user.id, status="in_progress").first():
        raise HTTPException(409, "Finish or end your current practice interview before starting another.")
    recent = datetime.utcnow() - timedelta(hours=24)
    if db.query(PracticeInterview).filter(PracticeInterview.user_id == user.id,
                                          PracticeInterview.created_at >= recent).count() >= DAILY_PRACTICE_LIMIT:
        raise HTTPException(429, f"You can start up to {DAILY_PRACTICE_LIMIT} practice interviews in 24 hours. Please try again later.")
    if not provider_status()["ai_ready"]:
        raise HTTPException(503, "Practice interviews need the AI provider, which is not set up on this server. Ask the administrator to configure it.")
    context: dict[str, Any] = {"role": data.title.strip(), "job_description": data.job_description.strip()[:6000],
                               "skills": data.skills, "resume": "", "resume_label": None}
    if data.resume_application_id is not None:
        application = _owned_application(db, data.resume_application_id, user)
        context["resume"] = strip_contact_details(application.resume.extracted_text or "")[:6000]
        context["resume_label"] = f"Resume for {application.job.title}"
    practice = PracticeInterview(user_id=user.id, title=data.title.strip(), focus=data.focus, difficulty=data.difficulty,
                                 question_count=data.question_count, context_json=json.dumps(context, ensure_ascii=False))
    db.add(practice)
    db.commit()
    db.refresh(practice)
    return _practice_json(db, practice, detail=True)


@router.get("/practice-interviews/{practice_id}")
def get_practice_interview(practice_id: str, db: Session = Depends(get_db), user: User = Depends(require_student)):
    return _practice_json(db, _owned_practice(db, practice_id, user), detail=True)


@router.post("/practice-interviews/{practice_id}/question")
def practice_next_question(practice_id: str, db: Session = Depends(get_db), user: User = Depends(require_student)):
    practice = _owned_practice(db, practice_id, user)
    if practice.status != "in_progress":
        raise HTTPException(409, f"This practice interview is {practice.status.replace('_', ' ')}.")
    turns = _turns(db, practice)
    if turns and not turns[-1].answer:
        return {**_turn_json(turns[-1]), "number": len(turns), "total": practice.question_count}
    if len(turns) >= practice.question_count:
        raise HTTPException(409, "You have answered every question. Finish the interview to see your report.")
    claim_time = datetime.utcnow()
    claimed = db.query(PracticeInterview).filter(
        PracticeInterview.id == practice.id, PracticeInterview.status == "in_progress",
        or_(PracticeInterview.generation_started_at.is_(None),
            PracticeInterview.generation_started_at < claim_time - timedelta(seconds=45)),
    ).update({PracticeInterview.generation_started_at: claim_time}, synchronize_session=False)
    db.commit()
    if not claimed:
        raise HTTPException(409, "The next question is already being prepared. Please wait a moment.")
    history = [{"question": turn.question, "competency": turn.competency, "answer": turn.answer} for turn in turns]
    try:
        generated = practice_question(_decode(practice.context_json, {}), history, focus=practice.focus,
                                      difficulty=practice.difficulty, number=len(turns) + 1, total=practice.question_count)
    except Exception:
        db.query(PracticeInterview).filter(PracticeInterview.id == practice.id).update(
            {PracticeInterview.generation_started_at: None}, synchronize_session=False)
        db.commit()
        raise
    turn = PracticeInterviewTurn(practice_id=practice.id, sequence=len(turns) + 1,
                                 question=generated["question"], competency=generated["competency"])
    db.add(turn)
    db.query(PracticeInterview).filter(PracticeInterview.id == practice.id).update(
        {PracticeInterview.generation_started_at: None}, synchronize_session=False)
    db.commit()
    return {**_turn_json(turn), "number": turn.sequence, "total": practice.question_count}


@router.post("/practice-interviews/{practice_id}/answer")
def practice_answer(practice_id: str, data: PracticeAnswerInput, db: Session = Depends(get_db), user: User = Depends(require_student)):
    practice = _owned_practice(db, practice_id, user)
    if practice.status != "in_progress":
        raise HTTPException(409, "This practice interview is not accepting answers.")
    turn = db.get(PracticeInterviewTurn, data.question_id)
    if not turn or turn.practice_id != practice.id:
        raise HTTPException(404, "Practice question not found.")
    answer = data.answer.strip()
    if not answer:
        raise HTTPException(422, "Write an answer before submitting.")
    if not turn.answer:
        turn.answer = answer
        turn.answered_at = datetime.utcnow()
        db.commit()
    elif turn.answer != answer:
        raise HTTPException(409, "This question already has a saved answer.")
    if not turn.evaluation_json:
        context = _decode(practice.context_json, {})
        evaluation = evaluate_answer({"role": context.get("role"), "resume": context.get("resume")},
                                     practice.focus, turn.question, turn.competency, turn.answer)
        turn.evaluation_json = json.dumps(evaluation, ensure_ascii=False)
        db.commit()
    answered = db.query(PracticeInterviewTurn).filter(PracticeInterviewTurn.practice_id == practice.id,
                                                      PracticeInterviewTurn.answer.is_not(None)).count()
    return {"question_id": turn.id, "saved": True, "evaluation": _decode(turn.evaluation_json, None),
            "answered": answered, "total": practice.question_count, "all_answered": answered >= practice.question_count}


@router.post("/practice-interviews/{practice_id}/complete")
def complete_practice_interview(practice_id: str, db: Session = Depends(get_db), user: User = Depends(require_student)):
    practice = _owned_practice(db, practice_id, user)
    if practice.status == "completed":
        return _practice_json(db, practice, detail=True)
    if practice.status != "in_progress":
        raise HTTPException(409, "This practice interview was ended without a report.")
    turns = [_turn_json(turn) for turn in _turns(db, practice)]
    if not any(turn["answer"] for turn in turns):
        raise HTTPException(409, "Answer at least one question to get a report, or end the practice instead.")
    practice.summary_json = json.dumps(summarize(turns), ensure_ascii=False)
    practice.status = "completed"
    practice.completed_at = datetime.utcnow()
    db.commit()
    return _practice_json(db, practice, detail=True)


@router.post("/practice-interviews/{practice_id}/end")
def end_practice_interview(practice_id: str, db: Session = Depends(get_db), user: User = Depends(require_student)):
    practice = _owned_practice(db, practice_id, user)
    if practice.status == "in_progress":
        practice.status = "ended"
        practice.completed_at = datetime.utcnow()
        db.commit()
    return _practice_json(db, practice, detail=True)
