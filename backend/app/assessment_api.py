import csv
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import io
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from .assessment_models import (
    AssessmentAssignment,
    AssessmentAttempt,
    AssessmentAttemptEvent,
    AssessmentExam,
    AssessmentExamQuestion,
    AssessmentQuestion,
    AssessmentResponse,
    AssessmentSubject,
    AssessmentTopic,
)
from .auth import current_user, require_admin
from .database import Application, Job, User, get_db
from .notifications_api import notify, notify_many
from .services.code_runner import (
    LANGUAGES as CODE_LANGUAGES,
    MAX_SOURCE_CHARS,
    CodeRunnerUnavailable,
    capabilities as code_runner_capabilities,
    run_tests,
    runner_configured,
)
from .services.assessment_service import (
    DIFFICULTIES,
    QUESTION_TYPES,
    answers_equal,
    decode,
    fingerprint,
    generate_ai_questions,
    normalized_coding,
    normalized_options,
    public_question,
    question_snapshot,
    safe_question,
    seed_assessment_catalog,
    validate_question,
)


router = APIRouter(prefix="/api/assessments", tags=["assessments"])


def _safe_csv_cell(value: Any) -> Any:
    """Prefix spreadsheet-sensitive text cells so CSV imports treat them literally."""
    if not isinstance(value, str) or not value:
        return value

    formula_prefixes = "=+-@"
    if value[0] in "\t\r\n" or value[0] in formula_prefixes:
        return "'" + value

    # Spreadsheet applications may ignore leading whitespace/control characters
    # before deciding whether a cell contains a formula. Preserve the original
    # value, but prefix an apostrophe if a formula marker follows such characters.
    index = 0
    while index < len(value) and (
        value[index].isspace()
        or unicodedata.category(value[index]) in {"Cc", "Cf", "Zs", "Zl", "Zp"}
    ):
        index += 1
    if index < len(value) and value[index] in formula_prefixes:
        return "'" + value
    return value


def _write_csv_row(writer: Any, values: list[Any]) -> None:
    writer.writerow([_safe_csv_cell(value) for value in values])


class SubjectInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = Field(default="Technical", min_length=2, max_length=80)
    description: str = Field(default="", max_length=2000)


class TopicInput(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    subject_id: int
    parent_id: int | None = None


class QuestionInput(BaseModel):
    prompt: str = Field(min_length=8, max_length=10000)
    category: str = Field(default="Technical", min_length=2, max_length=80)
    subject_id: int | None = None
    topic_id: int | None = None
    difficulty: str = "medium"
    question_type: str = "single_choice"
    options: list[Any] = []
    correct_answer: Any = None
    explanation: str = ""
    concept: str = ""
    rubric: list[Any] = []
    marks: float = Field(default=1, gt=0, le=100)
    negative_marks: float = Field(default=0, ge=0, le=100)
    tolerance: float = Field(default=0, ge=0, le=1000000)
    source: str = "manual"
    coding: dict[str, Any] | None = None


class ExamInput(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default="", max_length=5000)
    assessment_type: str = "technical"
    duration_minutes: int = Field(default=30, ge=1, le=600)
    passing_marks: float = Field(default=0, ge=0)
    attempt_limit: int = Field(default=1, ge=1, le=20)
    starts_at: str | None = None
    ends_at: str | None = None
    answer_release: str = "immediate"
    audience: str = "all"
    audience_data: dict[str, Any] = {}
    job_id: int | None = None
    question_ids: list[int] = []
    variant_groups: list[list[int]] = []
    question_delivery: str = "same"
    shuffle_questions: bool = False
    shuffle_options: bool = False
    sections: list[dict[str, Any]] = []
    adaptive: bool = False
    adaptive_question_count: int | None = Field(default=None, ge=1, le=100)
    monitoring: str = "off"


class QuestionImportInput(BaseModel):
    questions: list[QuestionInput] = Field(min_length=1, max_length=200)


class AnswerInput(BaseModel):
    answer: Any = None
    marked_for_review: bool = False
    seconds_spent: int = Field(default=0, ge=0, le=36000)


class CodeRunInput(BaseModel):
    language: str = Field(min_length=1, max_length=20)
    source: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)


class MonitoringEventInput(BaseModel):
    type: str = Field(min_length=1, max_length=40)
    duration_seconds: int | None = Field(default=None, ge=1, le=3600)
    # How long before this request the event began; events are sent in batches every few seconds.
    seconds_ago: int = Field(default=0, ge=0, le=7200)


class MonitoringEventsInput(BaseModel):
    events: list[MonitoringEventInput] = Field(min_length=1, max_length=20)


class ManualGradeInput(BaseModel):
    marks_awarded: float = Field(ge=0)
    feedback: str = Field(default="", max_length=5000)


def _now() -> datetime:
    return datetime.utcnow()


def _utc_iso(value: datetime | None) -> str | None:
    """Stored times are naive UTC; mark them so browsers do not read them as local time."""
    return value.isoformat() + "Z" if value else None


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(422, "Schedule dates must be valid ISO-8601 date/time values.") from error
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _subject_json(subject: AssessmentSubject) -> dict[str, Any]:
    return {"id": subject.id, "name": subject.name, "category": subject.category, "description": subject.description, "active": subject.active}


def _topic_json(topic: AssessmentTopic) -> dict[str, Any]:
    return {"id": topic.id, "subject_id": topic.subject_id, "parent_id": topic.parent_id, "name": topic.name, "active": topic.active}


def _exam_questions(db: Session, exam_id: int) -> list[AssessmentExamQuestion]:
    return db.query(AssessmentExamQuestion).filter_by(exam_id=exam_id).order_by(AssessmentExamQuestion.position).all()


MONITORING_MODES = {"off", "browser", "camera"}
DIFFICULTY_LEVELS = ["easy", "medium", "hard"]


def _exam_options(exam: AssessmentExam) -> dict[str, Any]:
    options = decode(exam.audience_data, {}).get("_assessment_options", {})
    return options if isinstance(options, dict) else {}


def _options_from_input(data: ExamInput) -> dict[str, Any]:
    if data.monitoring not in MONITORING_MODES:
        raise HTTPException(422, "Monitoring must be off, browser, or camera.")
    if data.adaptive and data.question_delivery != "same":
        raise HTTPException(422, "Adaptive tests give every student questions from one shared pool, so topic variants cannot be used.")
    if data.adaptive and not data.adaptive_question_count:
        raise HTTPException(422, "Choose how many questions each student answers in the adaptive test.")
    return {
        "shuffle_questions": data.shuffle_questions and not data.adaptive,
        "shuffle_options": data.shuffle_options,
        "adaptive_question_count": data.adaptive_question_count if data.adaptive else None,
        "monitoring": data.monitoring,
    }


def _check_adaptive_pool(db: Session, exam: AssessmentExam) -> None:
    if exam.adaptive and int(_exam_options(exam).get("adaptive_question_count") or 0) > len(_exam_questions(db, exam.id)):
        raise HTTPException(422, "The adaptive question count cannot be larger than the number of questions in the pool.")


def _check_passing_marks(db: Session, exam: AssessmentExam) -> None:
    """A draft with questions cannot need more marks to pass than its questions are worth."""
    if exam.adaptive:
        return
    mappings = _exam_questions(db, exam.id)
    if not mappings:
        return
    total = round(sum(float(decode(row.snapshot_json, {}).get("marks") or 0) for row in mappings), 2)
    if float(exam.passing_marks or 0) > total:
        raise HTTPException(422, f"Passing marks cannot be more than the total marks ({total:g}).")


def _monitoring_mode(exam: AssessmentExam) -> str:
    mode = _exam_options(exam).get("monitoring") or "off"
    return mode if mode in MONITORING_MODES and not exam.is_practice else "off"


def _snapshot_for(mapping: AssessmentExamQuestion, chosen: dict[str, Any]) -> dict[str, Any]:
    return chosen.get(str(mapping.id)) or decode(mapping.snapshot_json, {})


def _exam_json(db: Session, exam: AssessmentExam, *, include_questions: bool = False) -> dict[str, Any]:
    mappings = _exam_questions(db, exam.id)
    result = {
        "id": exam.id,
        "title": exam.title,
        "description": exam.description,
        "assessment_type": exam.assessment_type,
        "status": exam.status,
        "duration_minutes": exam.duration_minutes,
        "passing_marks": exam.passing_marks,
        "attempt_limit": exam.attempt_limit,
        "starts_at": exam.starts_at.replace(tzinfo=timezone.utc).isoformat() if exam.starts_at else None,
        "ends_at": exam.ends_at.replace(tzinfo=timezone.utc).isoformat() if exam.ends_at else None,
        "answer_release": exam.answer_release,
        "answers_released": exam.answers_released,
        "audience": exam.audience,
        "audience_data": decode(exam.audience_data, {}),
        "shuffle_questions": bool(decode(exam.audience_data, {}).get("_assessment_options", {}).get("shuffle_questions", False)),
        "shuffle_options": bool(decode(exam.audience_data, {}).get("_assessment_options", {}).get("shuffle_options", False)),
        "job_id": exam.job_id,
        "is_practice": exam.is_practice,
        "adaptive": exam.adaptive,
        "adaptive_question_count": _exam_options(exam).get("adaptive_question_count") if exam.adaptive else None,
        "monitoring": _monitoring_mode(exam),
        "has_coding": any(decode(row.snapshot_json, {}).get("question_type") == "coding" for row in mappings),
        "question_count": len(mappings),
        "question_delivery": "variants" if any(len(decode(row.snapshot_json, {}).get("variant_snapshots", [])) > 1 for row in mappings) else "same",
        "max_marks": round(sum(float(decode(row.snapshot_json, {}).get("marks", 0)) for row in mappings), 2),
        "created_at": _utc_iso(exam.created_at),
        "questions": [decode(row.snapshot_json, {}) for row in mappings] if include_questions else None,
    }
    return result


def _assert_admin(user: User) -> None:
    if user.role != "admin":
        raise HTTPException(403, "Recruiter access required.")


def _exam_or_404(db: Session, exam_id: int) -> AssessmentExam:
    exam = db.get(AssessmentExam, exam_id)
    if not exam:
        raise HTTPException(404, "Assessment not found.")
    return exam


def _attempt_or_404(db: Session, attempt_id: int) -> AssessmentAttempt:
    attempt = db.get(AssessmentAttempt, attempt_id)
    if not attempt:
        raise HTTPException(404, "Assessment attempt not found.")
    return attempt


def _can_access_exam(db: Session, exam: AssessmentExam, user: User) -> bool:
    if user.role == "admin":
        return True
    if exam.is_practice or exam.audience == "all":
        return True
    if db.query(AssessmentAssignment.id).filter_by(exam_id=exam.id, user_id=user.id).first():
        return True
    if exam.audience == "job" and exam.job_id:
        return bool(db.query(Application.id).filter_by(student_id=user.id, job_id=exam.job_id).first())
    return False


def _question_bank_payload(question: AssessmentQuestion) -> dict[str, Any]:
    return question_snapshot(question) | {
        "id": question.id,
        "source": question.source,
        "active": question.active,
        "created_at": _utc_iso(question.created_at),
        "updated_at": _utc_iso(question.updated_at),
    }


def _validated_question_input(data: QuestionInput, db: Session, *, source: str, exclude_id: int | None = None) -> dict[str, Any]:
    question = data.model_dump()
    question["source"] = source
    question["difficulty"] = question["difficulty"].lower()
    question["question_type"] = question["question_type"].lower()
    question["options"] = normalized_options(question["options"])
    if question["question_type"] == "coding":
        question["options"] = []
        question["coding"], question["correct_answer"] = normalized_coding(question.get("coding"), question.get("correct_answer"))
    else:
        question["coding"] = None
    issues = validate_question(question)
    if question["difficulty"] not in DIFFICULTIES:
        issues.append("Difficulty must be easy, medium, or hard.")
    if question["question_type"] not in QUESTION_TYPES:
        issues.append("Unsupported question type.")
    if question.get("subject_id") and not db.get(AssessmentSubject, question["subject_id"]):
        issues.append("Selected subject does not exist.")
    if question.get("topic_id") and not db.get(AssessmentTopic, question["topic_id"]):
        issues.append("Selected topic does not exist.")
    duplicate_query = db.query(AssessmentQuestion).filter_by(fingerprint=fingerprint(question["prompt"]), active=True)
    if exclude_id:
        duplicate_query = duplicate_query.filter(AssessmentQuestion.id != exclude_id)
    if duplicate_query.first():
        issues.append("A question with the same wording already exists in the question bank.")
    if issues:
        raise HTTPException(422, {"message": "Question needs correction before it can be saved.", "issues": list(dict.fromkeys(issues))})
    return question


def _store_question(db: Session, question: dict[str, Any], creator: int | None, existing: AssessmentQuestion | None = None) -> AssessmentQuestion:
    fields = {
        "prompt": question["prompt"].strip(),
        "category": question["category"].strip(),
        "subject_id": question.get("subject_id"),
        "topic_id": question.get("topic_id"),
        "difficulty": question["difficulty"],
        "question_type": question["question_type"],
        "options_json": json.dumps(normalized_options(question.get("options"))),
        "correct_answer_json": json.dumps(question.get("correct_answer")),
        "explanation": question.get("explanation", "").strip(),
        "concept": question.get("concept", "").strip(),
        "rubric_json": json.dumps(question.get("rubric") or []),
        "coding_json": json.dumps(question.get("coding") or {}) if question["question_type"] == "coding" else "{}",
        "marks": float(question["marks"]),
        "negative_marks": float(question.get("negative_marks") or 0),
        "tolerance": float(question.get("tolerance") or 0),
        "source": question.get("source", "manual"),
        "fingerprint": fingerprint(question["prompt"]),
    }
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        existing.version += 1
        return existing
    stored = AssessmentQuestion(**fields, created_by=creator)
    db.add(stored)
    db.flush()
    return stored


def _assignments_for_exam(db: Session, exam: AssessmentExam, actor_id: int) -> None:
    data = decode(exam.audience_data, {})
    selected_ids = set(int(value) for value in data.get("student_ids", [])) if isinstance(data, dict) else set()
    if exam.audience == "selected":
        if not selected_ids:
            raise HTTPException(422, "Select at least one student for this assigned assessment.")
        students = db.query(User).filter(User.id.in_(selected_ids), User.role == "student").all()
        if len(students) != len(selected_ids):
            raise HTTPException(422, "One or more selected student IDs are invalid.")
        for student in students:
            if not db.query(AssessmentAssignment.id).filter_by(exam_id=exam.id, user_id=student.id).first():
                db.add(AssessmentAssignment(exam_id=exam.id, user_id=student.id, assigned_by=actor_id))
    elif exam.audience == "job":
        if not exam.job_id:
            raise HTTPException(422, "Choose a job role for a recruitment-specific assessment.")
        if not db.get(Job, exam.job_id):
            raise HTTPException(404, "Selected job role not found.")


def _select_questions(db: Session, exam: AssessmentExam, question_ids: list[int], sections: list[dict[str, Any]]) -> list[AssessmentQuestion]:
    selected: list[AssessmentQuestion] = []
    used: set[int] = set()
    if question_ids:
        questions = db.query(AssessmentQuestion).filter(AssessmentQuestion.id.in_(set(question_ids)), AssessmentQuestion.active.is_(True)).all()
        if len(questions) != len(set(question_ids)):
            raise HTTPException(422, "Some selected questions are missing or inactive.")
        selected = sorted(questions, key=lambda q: question_ids.index(q.id))
        used.update(question.id for question in selected)
    for section in sections:
        count = int(section.get("count") or 0)
        if not 1 <= count <= 100:
            raise HTTPException(422, "Each test section must request between 1 and 100 questions.")
        query = db.query(AssessmentQuestion).filter(AssessmentQuestion.active.is_(True))
        if section.get("category"):
            query = query.filter(func.lower(AssessmentQuestion.category) == str(section["category"]).lower())
        if section.get("subject_id"):
            query = query.filter(AssessmentQuestion.subject_id == int(section["subject_id"]))
        if section.get("topic_ids"):
            query = query.filter(AssessmentQuestion.topic_id.in_([int(value) for value in section["topic_ids"]]))
        if section.get("difficulty"):
            difficulty = str(section["difficulty"]).lower()
            if difficulty not in DIFFICULTIES:
                raise HTTPException(422, "Section difficulty must be easy, medium, or hard.")
            query = query.filter(AssessmentQuestion.difficulty == difficulty)
        candidates = [row for row in query.all() if row.id not in used]
        if len(candidates) < count:
            raise HTTPException(422, f"Not enough matching questions for section '{section.get('category') or section.get('subject_id') or 'assessment'}'. Requested {count}, found {len(candidates)}.")
        selected.extend(random.sample(candidates, count))
        used.update(row.id for row in selected)
    if not selected:
        raise HTTPException(422, "Add questions from the question bank or configure at least one question section.")
    if len({question.id for question in selected}) != len(selected):
        raise HTTPException(422, "A question cannot appear more than once in the same examination.")
    return selected


def _replace_exam_questions(db: Session, exam: AssessmentExam, question_ids: list[int], sections: list[dict[str, Any]], variant_groups: list[list[int]] | None = None) -> None:
    groups = variant_groups or []
    flattened = [int(value) for group in groups for value in group]
    if len(flattened) != len(set(flattened)):
        raise HTTPException(422, "A question can belong to only one variant group.")
    if len(question_ids) != len(set(question_ids)):
        raise HTTPException(422, "A question can appear only once in an examination.")
    if not set(flattened).issubset(set(question_ids)):
        raise HTTPException(422, "Every topic variant must also be selected for this examination.")
    group_rows: dict[int, list[AssessmentQuestion]] = {}
    used: set[int] = set()
    for group in groups:
        if len(group) < 2:
            raise HTTPException(422, "Each variant group needs at least two questions.")
        rows = db.query(AssessmentQuestion).filter(AssessmentQuestion.id.in_(group), AssessmentQuestion.active.is_(True)).all()
        if len(rows) != len(set(group)):
            raise HTTPException(422, "Some selected variants are missing or inactive.")
        rows = sorted(rows, key=lambda item: group.index(item.id))
        first = rows[0]
        if first.topic_id is None or any(row.topic_id != first.topic_id or row.subject_id != first.subject_id or row.question_type != first.question_type or row.difficulty != first.difficulty or row.marks != first.marks for row in rows):
            raise HTTPException(422, "Variants must share the same subject, topic, difficulty, question type, and marks.")
        group_rows[group[0]] = rows
        used.update(group)
    selected_fixed = [question_id for question_id in question_ids if question_id not in used]
    selected = _select_questions(db, exam, selected_fixed, sections) if selected_fixed or sections else []
    selected_by_id = {question.id: question for question in selected}
    ordered: list[tuple[AssessmentQuestion, list[AssessmentQuestion] | None]] = []
    emitted: set[int] = set()
    for question_id in question_ids:
        if question_id in emitted:
            continue
        if question_id in group_rows:
            rows = group_rows[question_id]
            ordered.append((rows[0], rows))
            emitted.update(row.id for row in rows)
        elif question_id not in used:
            if question_id not in selected_by_id:
                raise HTTPException(422, "Some selected questions are missing or inactive.")
            ordered.append((selected_by_id[question_id], None))
            emitted.add(question_id)
    ordered.extend((question, None) for question in selected if question.id not in emitted)
    if not ordered:
        raise HTTPException(422, "Add questions from the question bank or configure at least one question section.")
    for position, (question, variants) in enumerate(ordered, start=1):
        snapshot = question_snapshot(question)
        snapshot["subject_name"] = db.get(AssessmentSubject, question.subject_id).name if question.subject_id else "General"
        snapshot["topic_name"] = db.get(AssessmentTopic, question.topic_id).name if question.topic_id else "General"
        if variants:
            snapshot["variant_snapshots"] = []
            for variant in variants:
                variant_snapshot = question_snapshot(variant)
                variant_snapshot["subject_name"] = snapshot["subject_name"]
                variant_snapshot["topic_name"] = snapshot["topic_name"]
                snapshot["variant_snapshots"].append(variant_snapshot)
        db.add(AssessmentExamQuestion(exam_id=exam.id, question_id=question.id, position=position, snapshot_json=json.dumps(snapshot)))


def _new_exam(data: ExamInput, owner: User, db: Session, *, is_practice: bool = False) -> AssessmentExam:
    if data.question_delivery not in {"same", "variants"}:
        raise HTTPException(422, "Question delivery must be same or variants.")
    if data.question_delivery == "variants" and not data.variant_groups:
        raise HTTPException(422, "Add at least one topic variant group or choose the same questions for everyone.")
    if data.question_delivery == "same" and data.variant_groups:
        raise HTTPException(422, "Choose variant delivery to use topic variant groups.")
    if data.answer_release not in {"immediate", "after_close", "manual"}:
        raise HTTPException(422, "Answer release must be immediate, after_close, or manual.")
    if data.audience not in {"all", "selected", "job"}:
        raise HTTPException(422, "Audience must be all students, selected students, or job applicants.")
    start, end = _date(data.starts_at), _date(data.ends_at)
    if start and end and end <= start:
        raise HTTPException(422, "Assessment end time must be after its start time.")
    exam = AssessmentExam(
        title=data.title.strip(), description=data.description.strip(), assessment_type=data.assessment_type,
        status="draft", duration_minutes=data.duration_minutes, passing_marks=data.passing_marks,
        attempt_limit=data.attempt_limit, starts_at=start, ends_at=end, answer_release=data.answer_release,
        audience="all" if is_practice else data.audience, audience_data=json.dumps(data.audience_data | {"_assessment_options": _options_from_input(data)}),
        job_id=None if is_practice else data.job_id, is_practice=is_practice, adaptive=bool(data.adaptive) and not is_practice,
        created_by=owner.id,
    )
    db.add(exam)
    db.flush()
    _replace_exam_questions(db, exam, data.question_ids, data.sections, data.variant_groups)
    db.flush()
    _check_adaptive_pool(db, exam)
    _check_passing_marks(db, exam)
    if not is_practice:
        _assignments_for_exam(db, exam, owner.id)
    db.commit()
    db.refresh(exam)
    return exam


def _publish_validation(db: Session, exam: AssessmentExam) -> list[str]:
    issues = []
    mappings = _exam_questions(db, exam.id)
    if not mappings:
        issues.append("Add at least one question before publishing.")
    total = 0
    for mapping in mappings:
        snapshot = decode(mapping.snapshot_json, {})
        total += float(snapshot.get("marks") or 0)
        variants = snapshot.get("variant_snapshots") or [snapshot]
        for index, variant in enumerate(variants, start=1):
            label = f"Question {mapping.position}" + (f" variant {index}" if len(variants) > 1 else "")
            if not str(variant.get("explanation") or "").strip():
                issues.append(f"{label} needs an explanation.")
            question_issues = validate_question(variant)
            if question_issues:
                issues.extend(f"{label}: {issue}" for issue in question_issues)
    if exam.passing_marks > total and not exam.adaptive:
        issues.append("Passing marks cannot exceed the total marks.")
    if any(decode(mapping.snapshot_json, {}).get("question_type") == "coding" for mapping in mappings) and not runner_configured():
        issues.append("This test has coding questions, but no code runner is configured. Set HIREX_JUDGE0_URL on the server, then publish.")
    if exam.adaptive:
        count = int(_exam_options(exam).get("adaptive_question_count") or 0)
        if not 1 <= count <= len(mappings):
            issues.append("The adaptive question count must be between 1 and the number of questions in the pool.")
    return issues


AUTO_GRADED_TYPES = {"single_choice", "multiple_select", "numeric", "short_answer"}


def _blank_answer(question: dict[str, Any], answer: Any) -> bool:
    if question.get("question_type") == "coding":
        return not (isinstance(answer, dict) and str(answer.get("source") or "").strip())
    return answer is None or answer == "" or answer == []


def _delivered_mappings(db: Session, exam: AssessmentExam, state: dict[str, Any]) -> list[AssessmentExamQuestion]:
    """The attempt's questions in delivery order; an adaptive attempt only has the questions it has reached."""
    mappings = _exam_questions(db, exam.id)
    order = state.get("_question_order", []) if isinstance(state, dict) else []
    if not order:
        return mappings
    by_id = {mapping.id: mapping for mapping in mappings}
    delivered = [by_id[item] for item in order if item in by_id]
    if exam.adaptive:
        return delivered
    return delivered + [mapping for mapping in mappings if mapping.id not in order]


def _next_level(level: str, correct: bool | None) -> str:
    index = DIFFICULTY_LEVELS.index(level) if level in DIFFICULTY_LEVELS else 1
    if correct is True:
        index = min(len(DIFFICULTY_LEVELS) - 1, index + 1)
    elif correct is False:
        index = max(0, index - 1)
    return DIFFICULTY_LEVELS[index]


def _adaptive_pick(rows: list[AssessmentExamQuestion], chosen: dict[str, Any], used: set[int], target: str) -> AssessmentExamQuestion | None:
    """A random unused question at the target difficulty, or at the nearest difficulty that still has questions."""
    remaining = [row for row in rows if row.id not in used]
    if not remaining:
        return None
    target_index = DIFFICULTY_LEVELS.index(target) if target in DIFFICULTY_LEVELS else 1

    def distance(row: AssessmentExamQuestion) -> int:
        level = str(_snapshot_for(row, chosen).get("difficulty") or "medium").lower()
        return abs((DIFFICULTY_LEVELS.index(level) if level in DIFFICULTY_LEVELS else 1) - target_index)

    best = min(distance(row) for row in remaining)
    return random.choice([row for row in remaining if distance(row) == best])


def _adaptive_signal(question: dict[str, Any], response: AssessmentResponse | None) -> bool | None:
    """Whether the answer was right (None when it can't be marked instantly, e.g. coding or written answers)."""
    if question.get("question_type") not in AUTO_GRADED_TYPES:
        return None
    answer = decode(response.answer_json) if response else None
    if _blank_answer(question, answer):
        return False
    return answers_equal(question, answer)


def _adaptive_advance(db: Session, attempt: AssessmentAttempt, exam: AssessmentExam, *, use_current_answer: bool = True) -> bool:
    state = decode(attempt.result_json, {})
    adaptive = dict(state.get("_adaptive") or {})
    order = list(state.get("_question_order") or [])
    if len(order) >= int(adaptive.get("count") or 0):
        return False
    rows = _exam_questions(db, exam.id)
    chosen = state.get("_variant_snapshots", {})
    level = adaptive.get("level") or "medium"
    if use_current_answer and order:
        current = db.get(AssessmentExamQuestion, order[-1])
        response = db.query(AssessmentResponse).filter_by(attempt_id=attempt.id, exam_question_id=order[-1]).first()
        level = _next_level(level, _adaptive_signal(_snapshot_for(current, chosen), response))
    row = _adaptive_pick(rows, chosen, set(order), level)
    if row is None:
        return False
    order.append(row.id)
    adaptive["level"] = level
    adaptive["path"] = list(adaptive.get("path") or []) + [{"exam_question_id": row.id, "difficulty": _snapshot_for(row, chosen).get("difficulty")}]
    state["_question_order"], state["_adaptive"] = order, adaptive
    attempt.result_json = json.dumps(state)
    return True


def _pending_coding_checks(db: Session, attempt: AssessmentAttempt, exam: AssessmentExam, *, only: int | None = None, force: bool = False) -> list[tuple[AssessmentResponse, dict[str, Any], dict[str, Any]]]:
    state = decode(attempt.result_json, {})
    chosen = state.get("_variant_snapshots", {}) if isinstance(state, dict) else {}
    responses = {row.exam_question_id: row for row in db.query(AssessmentResponse).filter_by(attempt_id=attempt.id).all()}
    work = []
    for mapping in _delivered_mappings(db, exam, state):
        question = _snapshot_for(mapping, chosen)
        response = responses.get(mapping.id)
        if question.get("question_type") != "coding" or not response or (only and mapping.id != only):
            continue
        answer = decode(response.answer_json)
        if _blank_answer(question, answer) or (response.is_correct is not None and not force):
            continue
        work.append((response, question, answer))
    return work


def _run_coding_checks(work: list[tuple[AssessmentResponse, dict[str, Any], dict[str, Any]]]) -> list[tuple[AssessmentResponse, dict[str, Any], dict[str, Any] | None, str | None]]:
    """Run code on Judge0. Call this before changing anything in the session so no database lock is held while code runs."""
    results = []
    unavailable: str | None = None
    for response, question, answer in work:
        if unavailable:
            results.append((response, question, None, unavailable))
            continue
        coding = question.get("coding") or {}
        language = str(answer.get("language") or "")
        if language not in (coding.get("languages") or []):
            results.append((response, question, None, "The answer uses a language this question does not allow."))
            continue
        try:
            outcome = run_tests(language, str(answer.get("source") or ""), (question.get("correct_answer") or {}).get("test_cases") or [],
                                time_limit=float(coding.get("time_limit_seconds") or 2))
            results.append((response, question, outcome, None))
        except CodeRunnerUnavailable as error:
            unavailable = str(error)
            results.append((response, question, None, unavailable))
    return results


def _apply_coding_results(results: list[tuple[AssessmentResponse, dict[str, Any], dict[str, Any] | None, str | None]]) -> None:
    for response, question, outcome, error in results:
        if outcome is None:
            response.is_correct = None
            response.marks_awarded = 0
            response.evaluation_json = json.dumps({"error": error or "The code could not be checked."})
            continue
        marks = float(question.get("marks") or 0)
        total = int(outcome.get("total") or 0)
        response.marks_awarded = round(marks * int(outcome.get("passed") or 0) / total, 2) if total else 0
        response.is_correct = bool(total) and outcome.get("passed") == total
        response.evaluation_json = json.dumps(outcome)


MONITORING_EVENT_TYPES = {
    "browser": {"monitoring_started", "page_hidden", "page_visible", "window_blur", "copy_attempt", "large_paste", "fullscreen_exit"},
    "camera": {"no_face", "multiple_faces", "phone_visible", "book_visible", "laptop_visible", "screen_visible",
               "sound_activity", "camera_stopped", "microphone_stopped", "monitoring_unavailable"},
}
MAX_EVENTS_PER_ATTEMPT = 500


def _monitoring_json(db: Session, attempt: AssessmentAttempt, exam: AssessmentExam) -> dict[str, Any]:
    rows = db.query(AssessmentAttemptEvent).filter_by(attempt_id=attempt.id).order_by(AssessmentAttemptEvent.occurred_at, AssessmentAttemptEvent.id).all()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.event_type] = counts.get(row.event_type, 0) + 1
    return {
        "mode": _monitoring_mode(exam),
        "events": [{"type": row.event_type, "duration_seconds": row.duration_seconds, "occurred_at": row.occurred_at.replace(tzinfo=timezone.utc).isoformat()} for row in rows],
        "counts": counts,
        "note": "Context recorded during the test for human review. It is not evidence of misconduct and does not change the score.",
    }


def _monitoring_summaries(db: Session, attempt_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Per attempt: event counts, the latest event, and whether the student left the test and has not come back yet."""
    if not attempt_ids:
        return {}
    event = AssessmentAttemptEvent
    rows = (db.query(event.attempt_id, event.event_type, func.count(event.id), func.max(event.occurred_at), func.max(event.id),
                     # Leaving is stored without a length; older rows stored it on return, with one.
                     func.max(case((event.duration_seconds.is_(None), event.id))))
            .filter(event.attempt_id.in_(attempt_ids)).group_by(event.attempt_id, event.event_type).all())
    found: dict[int, dict[str, Any]] = {}
    for attempt_id, event_type, count, latest_at, latest_id, open_id in rows:
        item = found.setdefault(attempt_id, {"counts": {}, "latest": None, "left": 0, "back": 0})
        item["counts"][event_type] = count
        if item["latest"] is None or (latest_at, latest_id) > item["latest"][:2]:
            item["latest"] = (latest_at, latest_id, event_type)
        if event_type in {"page_hidden", "window_blur"}:
            item["left"] = max(item["left"], open_id or 0)
        elif event_type == "page_visible":
            item["back"] = latest_id
    return {attempt_id: {"counts": item["counts"], "away": item["left"] > item["back"],
                         "last_event": {"type": item["latest"][2], "occurred_at": _utc_iso(item["latest"][0])}}
            for attempt_id, item in found.items()}


def _passed(attempt: AssessmentAttempt, exam: AssessmentExam) -> bool | None:
    """No result while marks are pending, or when the test has no passing mark (0 means none was set)."""
    if attempt.status != "submitted" or not exam.passing_marks:
        return None
    return attempt.score >= exam.passing_marks


def _time_used(seconds: float, attempt: AssessmentAttempt, exam: AssessmentExam) -> int:
    """Never more than the test allowed: an attempt left open is only closed when someone next opens it, maybe days later."""
    closes = attempt.started_at + timedelta(minutes=exam.duration_minutes)
    if exam.ends_at:
        closes = min(closes, exam.ends_at)
    return max(0, int(min(seconds or 0, (closes - attempt.started_at).total_seconds())))


def _result_json(state: Any, attempt: AssessmentAttempt, exam: AssessmentExam) -> dict[str, Any]:
    """The saved result without internal keys. Results saved before these rules get today's pass result and time."""
    result = {key: value for key, value in state.items() if not str(key).startswith("_")} if isinstance(state, dict) else {}
    if "passed" in result:
        result["passed"] = _passed(attempt, exam)
    if "time_taken_seconds" in result:
        result["time_taken_seconds"] = _time_used(result["time_taken_seconds"], attempt, exam)
    return result


def _attempt_json(db: Session, attempt: AssessmentAttempt, user: User, *, admin: bool = False) -> dict[str, Any]:
    exam = _exam_or_404(db, attempt.exam_id)
    if not admin and user.id != attempt.user_id:
        raise HTTPException(404, "Assessment attempt not found.")
    responses = {row.exam_question_id: row for row in db.query(AssessmentResponse).filter_by(attempt_id=attempt.id).all()}
    allowed = admin or attempt.status != "in_progress" and _answers_released(exam)
    attempt_state = decode(attempt.result_json, {})
    chosen_snapshots = attempt_state.get("_variant_snapshots", {}) if isinstance(attempt_state, dict) else {}
    mappings = _delivered_mappings(db, exam, attempt_state if isinstance(attempt_state, dict) else {})
    adaptive_state = attempt_state.get("_adaptive") if isinstance(attempt_state, dict) else None
    result = {
        "id": attempt.id,
        "exam_id": exam.id,
        "title": exam.title,
        "description": exam.description,
        "assessment_type": exam.assessment_type,
        "status": attempt.status,
        "started_at": _utc_iso(attempt.started_at),
        "submitted_at": _utc_iso(attempt.submitted_at),
        "expires_at": (attempt.started_at + timedelta(minutes=exam.duration_minutes)).replace(tzinfo=timezone.utc).isoformat(),
        "duration_minutes": exam.duration_minutes,
        "score": attempt.score,
        "max_marks": attempt.max_marks,
        "percentage": attempt.percentage,
        "correct_count": attempt.correct_count,
        "incorrect_count": attempt.incorrect_count,
        "unanswered_count": attempt.unanswered_count,
        "time_taken_seconds": _time_used(attempt.time_taken_seconds, attempt, exam),
        "answers_released": allowed,
        "result": _result_json(attempt_state, attempt, exam),
        "adaptive": {"total": int(adaptive_state.get("count") or 0), "delivered": len(mappings)} if exam.adaptive and isinstance(adaptive_state, dict) else None,
        "monitoring": _monitoring_json(db, attempt, exam) if (admin or attempt.status != "in_progress") else {"mode": _monitoring_mode(exam)},
        **({"student_name": getattr(db.get(User, attempt.user_id), "name", "")} if admin else {}),
        "questions": [],
    }
    for mapping in mappings:
        snapshot = chosen_snapshots.get(str(mapping.id)) or decode(mapping.snapshot_json, {})
        response = responses.get(mapping.id)
        question = dict(snapshot) if allowed else safe_question(snapshot)
        if allowed and not admin and snapshot.get("question_type") == "coding":
            tests = (snapshot.get("correct_answer") or {}).get("test_cases") or []
            question["correct_answer"] = {
                "test_cases": [item for item in tests if not item.get("hidden")],
                "hidden_count": sum(1 for item in tests if item.get("hidden")),
            }
        question.update({
            "exam_question_id": mapping.id,
            "position": mapping.position,
            "answer": decode(response.answer_json) if response else None,
            "marked_for_review": response.marked_for_review if response else False,
            "seconds_spent": response.seconds_spent if response else 0,
        })
        if allowed and response:
            question.update({
                "is_correct": response.is_correct,
                "marks_awarded": response.marks_awarded,
                "grader_feedback": response.grader_feedback,
            })
            if snapshot.get("question_type") == "coding":
                question["evaluation"] = decode(response.evaluation_json, {})
        result["questions"].append(question)
    return result


def _answers_released(exam: AssessmentExam) -> bool:
    if exam.answer_release == "immediate":
        return True
    if exam.answer_release == "after_close":
        return bool(exam.ends_at and _now() >= exam.ends_at)
    return exam.answers_released


def _calculate_attempt(db: Session, attempt: AssessmentAttempt, exam: AssessmentExam) -> None:
    responses = {
        row.exam_question_id: row
        for row in db.query(AssessmentResponse).filter_by(attempt_id=attempt.id).all()
    }
    attempt_state = decode(attempt.result_json, {})
    if not isinstance(attempt_state, dict):
        attempt_state = {}
    chosen_snapshots = attempt_state.get("_variant_snapshots", {})
    question_order = attempt_state.get("_question_order", [])
    adaptive_state = attempt_state.get("_adaptive")
    mappings = _delivered_mappings(db, exam, attempt_state)
    max_marks = sum(float((chosen_snapshots.get(str(mapping.id)) or decode(mapping.snapshot_json, {})).get("marks") or 0) for mapping in mappings)
    total = 0.0
    correct = incorrect = unanswered = 0
    categories: dict[str, dict[str, float]] = {}
    subjects: dict[str, dict[str, float]] = {}
    topics: dict[str, dict[str, float]] = {}
    difficulties: dict[str, dict[str, float]] = {}
    pending_manual = False
    time_by_question = []
    for mapping in mappings:
        question = chosen_snapshots.get(str(mapping.id)) or decode(mapping.snapshot_json, {})
        response = responses.get(mapping.id)
        marks = float(question.get("marks") or 0)
        key = str(question.get("category") or "Other")
        subject = str(question.get("subject_name") or question.get("subject_id") or "General")
        topic = str(question.get("topic_name") or question.get("topic_id") or "General")
        for bucket, label in ((categories, key), (subjects, subject), (topics, topic), (difficulties, str(question.get("difficulty") or "unknown").title())):
            entry = bucket.setdefault(label, {"score": 0.0, "max_marks": 0.0, "correct": 0, "incorrect": 0, "unanswered": 0})
            entry["max_marks"] += marks
        if not response or _blank_answer(question, decode(response.answer_json)):
            unanswered += 1
            for bucket, label in ((categories, key), (subjects, subject), (topics, topic), (difficulties, str(question.get("difficulty") or "unknown").title())):
                bucket[label]["unanswered"] += 1
            continue
        time_by_question.append(response.seconds_spent)
        if question.get("question_type") in {"descriptive", "coding"} and response.is_correct is None:
            pending_manual = True
            continue
        if response.is_correct is None:
            response.is_correct = answers_equal(question, decode(response.answer_json))
            response.marks_awarded = marks if response.is_correct else -float(question.get("negative_marks") or 0)
        awarded = float(response.marks_awarded or 0)
        total += awarded
        outcome = "correct" if response.is_correct else "incorrect"
        if response.is_correct:
            correct += 1
        else:
            incorrect += 1
        for bucket, label in ((categories, key), (subjects, subject), (topics, topic), (difficulties, str(question.get("difficulty") or "unknown").title())):
            bucket[label][outcome] += 1
            bucket[label]["score"] += awarded
    score = max(0.0, total)
    attempt.score = round(score, 2)
    attempt.max_marks = round(max_marks, 2)
    attempt.percentage = round(score / max_marks * 100, 2) if max_marks else 0
    attempt.correct_count, attempt.incorrect_count, attempt.unanswered_count = correct, incorrect, unanswered
    attempt.time_taken_seconds = _time_used(((attempt.submitted_at or _now()) - attempt.started_at).total_seconds(), attempt, exam)
    attempt.status = "pending_review" if pending_manual else "submitted"
    def pack(bucket: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
        return [
            {"name": name, **{key: round(value, 2) if key in {"score", "max_marks"} else int(value) for key, value in values.items()}, "percentage": round(values["score"] / values["max_marks"] * 100, 1) if values["max_marks"] else 0}
            for name, values in sorted(bucket.items())
        ]
    strengths = [row["name"] for row in pack(topics) if row["percentage"] >= 70]
    weak_topics = [row["name"] for row in pack(topics) if row["percentage"] < 50]
    recommendations = [f"Review {topic}: revisit the concepts behind the questions you missed." for topic in weak_topics]
    if not recommendations and incorrect:
        recommendations.append("Review the explanations for incorrect responses and practise the same topic at a lower difficulty.")
    result = {
        "score": attempt.score,
        "max_marks": attempt.max_marks,
        "percentage": attempt.percentage,
        "correct": correct,
        "incorrect": incorrect,
        "unanswered": unanswered,
        "time_taken_seconds": attempt.time_taken_seconds,
        "average_seconds_per_answered_question": round(sum(time_by_question) / len(time_by_question), 1) if time_by_question else 0,
        "category_breakdown": pack(categories),
        "subject_breakdown": pack(subjects),
        "topic_breakdown": pack(topics),
        "difficulty_breakdown": pack(difficulties),
        "strengths": strengths,
        "weak_topics": weak_topics,
        "recommendations": recommendations,
        "passed": _passed(attempt, exam),
        "manual_review_pending": pending_manual,
        "difficulty_path": [str(item.get("difficulty") or "") for item in (adaptive_state or {}).get("path", [])] if exam.adaptive else [],
        "_variant_snapshots": chosen_snapshots,
        "_question_order": question_order,
        **({"_adaptive": adaptive_state} if adaptive_state else {}),
    }
    attempt.result_json = json.dumps(result)


def _submit_attempt(db: Session, attempt: AssessmentAttempt, exam: AssessmentExam) -> None:
    if attempt.status != "in_progress":
        return
    # Run code first, while nothing in the session has changed, so SQLite is not locked during code runs.
    coding_results = _run_coding_checks(_pending_coding_checks(db, attempt, exam))
    if exam.adaptive:
        # Questions the student never reached still count as unanswered.
        while _adaptive_advance(db, attempt, exam, use_current_answer=False):
            pass
    attempt.submitted_at = _now()
    _apply_coding_results(coding_results)
    db.flush()
    _calculate_attempt(db, attempt, exam)
    if not exam.is_practice:
        student = db.get(User, attempt.user_id)
        counts = _monitoring_summaries(db, [attempt.id]).get(attempt.id, {}).get("counts", {})
        left = counts.get("page_hidden", 0)
        notify(db, exam.created_by, "Assessment submitted",
               f"{student.name if student else 'A student'} submitted “{exam.title}”."
               + (f" Left the test tab {left} time{'' if left == 1 else 's'}; see the session context in Results & analytics." if left else ""), "assessments")
    db.commit()
    db.refresh(attempt)


def _student_exam_json(db: Session, exam: AssessmentExam, user: User) -> dict[str, Any]:
    attempts = db.query(AssessmentAttempt).filter_by(exam_id=exam.id, user_id=user.id).order_by(AssessmentAttempt.started_at.desc()).all()
    current = attempts[0] if attempts else None
    now = _now()
    status = "available"
    if exam.starts_at and now < exam.starts_at:
        status = "scheduled"
    elif exam.ends_at and now >= exam.ends_at:
        status = "closed"
    if current and current.status == "in_progress":
        status = "in_progress"
    elif current and current.status in {"submitted", "pending_review"}:
        status = "completed"
    elif len(attempts) >= exam.attempt_limit:
        status = "attempts_used"
    return {
        "id": exam.id,
        "title": exam.title,
        "description": exam.description,
        "assessment_type": exam.assessment_type,
        "duration_minutes": exam.duration_minutes,
        "question_count": int(_exam_options(exam).get("adaptive_question_count") or 0) if exam.adaptive else len(_exam_questions(db, exam.id)),
        "max_marks": None if exam.adaptive else _exam_json(db, exam)["max_marks"],
        "passing_marks": exam.passing_marks,
        "starts_at": exam.starts_at.replace(tzinfo=timezone.utc).isoformat() if exam.starts_at else None,
        "ends_at": exam.ends_at.replace(tzinfo=timezone.utc).isoformat() if exam.ends_at else None,
        "status": status,
        "attempts_used": len(attempts),
        "attempt_limit": exam.attempt_limit,
        "attempt_id": current.id if current else None,
        "is_practice": exam.is_practice,
        "adaptive": exam.adaptive,
        "monitoring": _monitoring_mode(exam),
    }


def _attempt_summary(db: Session, attempt: AssessmentAttempt, *, admin: bool = False) -> dict[str, Any]:
    exam = _exam_or_404(db, attempt.exam_id)
    user = db.get(User, attempt.user_id)
    row = {
        "attempt_id": attempt.id,
        "exam_id": exam.id,
        "title": exam.title,
        "assessment_type": exam.assessment_type,
        "status": attempt.status,
        "started_at": _utc_iso(attempt.started_at),
        "submitted_at": _utc_iso(attempt.submitted_at),
        "score": attempt.score,
        "max_marks": attempt.max_marks,
        "percentage": attempt.percentage,
        "time_taken_seconds": _time_used(attempt.time_taken_seconds, attempt, exam),
        "passed": _passed(attempt, exam),
        "is_practice": exam.is_practice,
    }
    if admin and user:
        row.update({"student_id": user.id, "student_name": user.name, "student_email": user.email, "register_number": user.register_number, "department": user.department})
    return row


@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db), user: User = Depends(current_user)):
    _ = user
    # Active-question counts let the practice form show which subjects and topics can be used.
    active = AssessmentQuestion.active.is_(True)
    by_subject = dict(db.query(AssessmentQuestion.subject_id, func.count(AssessmentQuestion.id)).filter(active).group_by(AssessmentQuestion.subject_id).all())
    by_topic = dict(db.query(AssessmentQuestion.topic_id, func.count(AssessmentQuestion.id)).filter(active).group_by(AssessmentQuestion.topic_id).all())
    return [
        _subject_json(row) | {
            "question_count": by_subject.get(row.id, 0),
            "topics": [_topic_json(topic) | {"question_count": by_topic.get(topic.id, 0)} for topic in db.query(AssessmentTopic).filter_by(subject_id=row.id, active=True).order_by(AssessmentTopic.name).all()],
        }
        for row in db.query(AssessmentSubject).filter_by(active=True).order_by(AssessmentSubject.category, AssessmentSubject.name).all()
    ]


@router.post("/subjects")
def create_subject(data: SubjectInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if db.query(AssessmentSubject).filter(func.lower(AssessmentSubject.name) == data.name.strip().lower()).first():
        raise HTTPException(409, "That subject already exists.")
    subject = AssessmentSubject(name=data.name.strip(), category=data.category.strip(), description=data.description.strip())
    db.add(subject); db.commit(); db.refresh(subject)
    return _subject_json(subject)


@router.post("/topics")
def create_topic(data: TopicInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if not db.get(AssessmentSubject, data.subject_id):
        raise HTTPException(404, "Subject not found.")
    topic = AssessmentTopic(subject_id=data.subject_id, parent_id=data.parent_id, name=data.name.strip())
    db.add(topic)
    try:
        db.commit()
    except Exception as error:
        db.rollback()
        raise HTTPException(409, "That topic already exists for the selected subject.") from error
    db.refresh(topic)
    return _topic_json(topic)


@router.get("/questions")
def list_questions(
    subject_id: int | None = None,
    topic_id: int | None = None,
    category: str | None = None,
    difficulty: str | None = None,
    search: str | None = None,
    active: bool | None = True,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    query = db.query(AssessmentQuestion)
    if active is not None: query = query.filter(AssessmentQuestion.active.is_(active))
    if subject_id: query = query.filter_by(subject_id=subject_id)
    if topic_id: query = query.filter_by(topic_id=topic_id)
    if category: query = query.filter(func.lower(AssessmentQuestion.category) == category.lower())
    if difficulty: query = query.filter_by(difficulty=difficulty.lower())
    if search: query = query.filter(func.lower(AssessmentQuestion.prompt).contains(search.strip().lower(), autoescape=True))
    return [_question_bank_payload(row) for row in query.order_by(AssessmentQuestion.updated_at.desc()).limit(500).all()]


@router.post("/questions")
def create_question(data: QuestionInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    question = _validated_question_input(data, db, source="ai" if data.source == "ai" else "manual")
    stored = _store_question(db, question, user.id)
    db.commit(); db.refresh(stored)
    return _question_bank_payload(stored)


def _parse_question_text(text: str, category: str, subject_id: int | None, topic_id: int | None) -> list[dict[str, Any]]:
    starts = list(re.finditer(r"(?m)^\s*(?:Q(?:uestion)?\s*)?\d{1,3}[.)\:]\s+", text))
    if not starts:
        chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n", text) if len(chunk.strip()) >= 12]
    else:
        chunks = [text[match.start():starts[index + 1].start() if index + 1 < len(starts) else len(text)].strip() for index, match in enumerate(starts)]
    output = []
    for chunk in chunks[:200]:
        chunk = re.sub(r"^(?:Q(?:uestion)?\s*)?\d{1,3}[.)\:]\s*", "", chunk, flags=re.I)
        options = []
        answer = ""
        explanation = ""
        prompt_lines = []
        for line in chunk.splitlines():
            line = line.strip()
            if not line:
                continue
            option = re.match(r"^\s*([A-H])\s*[).:]\s*(.+)$", line, re.I)
            answer_match = re.match(r"^(?:correct\s+)?answer\s*[:\-]\s*(.+)$", line, re.I)
            explanation_match = re.match(r"^(?:explanation|solution)\s*[:\-]\s*(.+)$", line, re.I)
            if option:
                options.append({"id": option.group(1).upper(), "text": option.group(2).strip()})
            elif answer_match:
                answer = answer_match.group(1).strip()
            elif explanation_match:
                explanation = explanation_match.group(1).strip()
            elif options and re.match(r"^[A-H]\s*[).:]", line, re.I):
                continue
            else:
                prompt_lines.append(line)
        prompt = " ".join(prompt_lines).strip()
        if len(prompt) < 8:
            continue
        kind = "single_choice" if len(options) >= 2 else "numeric" if answer and re.fullmatch(r"[-+]?\d+(?:\.\d+)?", answer) else "short_answer"
        if kind == "single_choice" and answer:
            answer = re.match(r"[A-H]", answer, re.I).group(0).upper() if re.match(r"[A-H]", answer, re.I) else answer
        output.append({"prompt": prompt[:10000], "category": category, "subject_id": subject_id, "topic_id": topic_id, "difficulty": "medium", "question_type": kind, "options": options, "correct_answer": float(answer) if kind == "numeric" and answer else answer, "explanation": explanation, "concept": "", "rubric": [], "marks": 1, "negative_marks": 0, "tolerance": 0, "source": "document"})
    return output


@router.post("/questions/extract-document")
def extract_question_document(file: UploadFile = File(...), category: str = Form("Aptitude"), subject_id: int | None = Form(None), topic_id: int | None = Form(None), db: Session = Depends(get_db), user: User = Depends(require_admin)):
    _ = db, user
    name = file.filename or ""
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in {"pdf", "doc", "docx"}:
        raise HTTPException(415, "Upload a PDF, DOC, or DOCX question bank.")
    raw = file.file.read(15 * 1024 * 1024 + 1)
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(413, "Question bank documents must be 15 MB or smaller.")
    try:
        if extension == "pdf":
            from pypdf import PdfReader
            text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(raw)).pages)
        elif extension == "docx":
            from docx import Document
            document = Document(io.BytesIO(raw))
            text = "\n".join([*(paragraph.text for paragraph in document.paragraphs), *(cell.text for table in document.tables for row in table.rows for cell in row.cells)])
        else:
            decoded = raw.decode("utf-8-sig", errors="ignore")
            if raw.startswith(b"{\\rtf") or raw.startswith(b"{\\urtf"):
                decoded = re.sub(r"\\'[0-9a-fA-F]{2}", " ", decoded)
                decoded = re.sub(r"\\[a-zA-Z]+-?\d* ?|[{}]", " ", decoded)
            elif "\x00" in decoded or not decoded.strip():
                with tempfile.TemporaryDirectory(prefix="hirex-doc-") as temp_dir:
                    source = f"{temp_dir}/question-bank.doc"
                    with open(source, "wb") as document_file:
                        document_file.write(raw)
                    antiword = shutil.which("antiword")
                    if antiword:
                        converted = subprocess.run([antiword, source], capture_output=True, text=True, timeout=30, check=False)
                        decoded = converted.stdout if converted.returncode == 0 else ""
                    else:
                        soffice = shutil.which("soffice") or shutil.which("libreoffice")
                        if soffice:
                            converted = subprocess.run([soffice, "--headless", "--convert-to", "txt:Text", "--outdir", temp_dir, source], capture_output=True, text=True, timeout=45, check=False)
                            text_path = f"{temp_dir}/question-bank.txt"
                            if converted.returncode == 0 and os.path.exists(text_path):
                                with open(text_path, encoding="utf-8", errors="replace") as extracted:
                                    decoded = extracted.read()
                if not decoded.strip():
                    raise HTTPException(415, "This binary DOC needs Microsoft Word, LibreOffice, or antiword to extract text. Save it as DOCX or PDF if no converter is installed.")
            text = decoded
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(422, "Could not read this document. Check that it is a valid PDF, DOC, or DOCX file.") from error
    candidates = _parse_question_text(text[:2_000_000], category, subject_id, topic_id)
    return {"filename": name, "questions": candidates, "count": len(candidates), "review_required": True, "message": "Review extracted wording, answers, and explanations before importing."}


@router.post("/questions/import-extracted")
def import_extracted_questions(data: QuestionImportInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    validated = [_validated_question_input(question, db, source="document") for question in data.questions]
    stored = [_store_question(db, question, user.id) for question in validated]
    db.commit()
    return {"imported": [_question_bank_payload(question) for question in stored], "count": len(stored)}


@router.put("/questions/{question_id}")
def update_question(question_id: int, data: QuestionInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    question = db.get(AssessmentQuestion, question_id)
    if not question: raise HTTPException(404, "Question not found.")
    validated = _validated_question_input(data, db, source=question.source, exclude_id=question_id)
    _store_question(db, validated, user.id, question)
    db.commit(); db.refresh(question)
    return _question_bank_payload(question)


@router.delete("/questions/{question_id}")
def deactivate_question(question_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    question = db.get(AssessmentQuestion, question_id)
    if not question: raise HTTPException(404, "Question not found.")
    question.active = False
    db.commit()
    return {"message": "Question deactivated; historical examination snapshots are preserved."}


@router.post("/questions/ai-generate")
def ai_generate_questions(request: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(require_admin)):
    existing = db.query(AssessmentQuestion).filter(AssessmentQuestion.active.is_(True)).all()
    return {"questions": generate_ai_questions(request, existing), "requires_admin_review": True, "saved": False}


@router.post("/questions/validate-preview")
def validate_question_preview(request: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(require_admin)):
    question = request.get("question")
    if not isinstance(question, dict):
        raise HTTPException(422, "Provide a question preview to validate.")
    issues = validate_question(question, db, check_duplicate=True)
    return {"ready_for_review": not issues, "validation_issues": issues}


@router.get("/exams")
def list_exams(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return [_exam_json(db, exam, include_questions=exam.status == "draft") for exam in db.query(AssessmentExam).filter(AssessmentExam.is_practice.is_(False)).order_by(AssessmentExam.created_at.desc()).all()]


@router.post("/exams")
def create_exam(data: ExamInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _new_exam(data, user, db)
    return _exam_json(db, exam, include_questions=True)


@router.put("/exams/{exam_id}")
def update_exam(exam_id: int, data: ExamInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _exam_or_404(db, exam_id)
    if exam.status != "draft" or exam.is_practice:
        raise HTTPException(409, "Only draft examinations can be edited. Duplicate a published examination to make changes.")
    if data.answer_release not in {"immediate", "after_close", "manual"} or data.audience not in {"all", "selected", "job"}:
        raise HTTPException(422, "Choose a valid answer-release setting and audience.")
    if data.question_delivery not in {"same", "variants"} or data.question_delivery == "variants" and not data.variant_groups or data.question_delivery == "same" and data.variant_groups:
        raise HTTPException(422, "Choose same-question delivery or add one or more topic variant groups.")
    start, end = _date(data.starts_at), _date(data.ends_at)
    if start and end and end <= start: raise HTTPException(422, "Assessment end time must be after its start time.")
    for key in ("title", "description", "assessment_type", "duration_minutes", "passing_marks", "attempt_limit", "answer_release", "audience", "job_id"):
        setattr(exam, key, getattr(data, key))
    exam.starts_at, exam.ends_at = start, end
    exam.audience_data = json.dumps(data.audience_data | {"_assessment_options": _options_from_input(data)})
    exam.adaptive = bool(data.adaptive)
    db.query(AssessmentExamQuestion).filter_by(exam_id=exam.id).delete()
    db.query(AssessmentAssignment).filter_by(exam_id=exam.id).delete()
    _replace_exam_questions(db, exam, data.question_ids, data.sections, data.variant_groups)
    db.flush()
    _check_adaptive_pool(db, exam)
    _check_passing_marks(db, exam)
    _assignments_for_exam(db, exam, user.id)
    db.commit(); db.refresh(exam)
    return _exam_json(db, exam, include_questions=True)


@router.post("/exams/{exam_id}/duplicate")
def duplicate_exam(exam_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    original = _exam_or_404(db, exam_id)
    mappings = _exam_questions(db, exam_id)
    duplicate = AssessmentExam(
        title=f"{original.title} (Copy)", description=original.description,
        assessment_type=original.assessment_type, status="draft", duration_minutes=original.duration_minutes,
        passing_marks=original.passing_marks, attempt_limit=original.attempt_limit,
        answer_release=original.answer_release, audience="all", audience_data=json.dumps({"_assessment_options": decode(original.audience_data, {}).get("_assessment_options", {})}),
        created_by=user.id, is_practice=False, adaptive=original.adaptive,
    )
    db.add(duplicate); db.flush()
    for mapping in mappings:
        db.add(AssessmentExamQuestion(exam_id=duplicate.id, question_id=mapping.question_id, position=mapping.position, snapshot_json=mapping.snapshot_json))
    db.commit(); db.refresh(duplicate)
    return _exam_json(db, duplicate, include_questions=True)


@router.post("/exams/{exam_id}/publish")
def publish_exam(exam_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _exam_or_404(db, exam_id)
    if exam.status != "draft": raise HTTPException(409, "Only a draft can be published.")
    issues = _publish_validation(db, exam)
    if issues: raise HTTPException(422, {"message": "Review the examination before publishing.", "issues": issues})
    exam.status = "published"; exam.published_at = _now()
    if not exam.is_practice:
        notify_many(db, _exam_audience_ids(db, exam), "New assessment available",
                    f"“{exam.title}” is now available. Open Assessments to see its schedule and start it.", "assessments")
    db.commit()
    return _exam_json(db, exam)


def _exam_audience_ids(db: Session, exam: AssessmentExam) -> list[int]:
    """Students who can take a published exam, matching the access rules in _can_access_exam."""
    if exam.audience == "selected":
        return [row.user_id for row in db.query(AssessmentAssignment.user_id).filter_by(exam_id=exam.id).all()]
    if exam.audience == "job":
        if not exam.job_id:
            return []
        return [row.student_id for row in db.query(Application.student_id).filter_by(job_id=exam.job_id).all()]
    return [row.id for row in db.query(User.id).filter_by(role="student").all()]


@router.post("/exams/{exam_id}/release-answers")
def release_exam_answers(exam_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _exam_or_404(db, exam_id)
    if not exam.answers_released:
        finished = db.query(AssessmentAttempt.user_id).filter(
            AssessmentAttempt.exam_id == exam.id, AssessmentAttempt.status.in_(["submitted", "pending_review"])).all()
        notify_many(db, [row.user_id for row in finished], "Assessment solutions released",
                    f"Solutions for “{exam.title}” are now available in your completed tests.", "assessments")
    exam.answers_released = True
    db.commit()
    return {"message": "Solutions released to students who completed this assessment."}


@router.delete("/exams/{exam_id}")
def delete_exam(exam_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _exam_or_404(db, exam_id)
    if exam.status == "draft" and not db.query(AssessmentAttempt.id).filter_by(exam_id=exam_id).first():
        db.delete(exam)
        message = "Draft examination deleted."
    else:
        exam.status = "deactivated"
        message = "Examination deactivated; attempt history is preserved."
    db.commit()
    return {"message": message}


@router.get("/students")
def list_students(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return [{"id": student.id, "name": student.name, "email": student.email, "department": student.department, "register_number": student.register_number} for student in db.query(User).filter_by(role="student").order_by(User.name).all()]


@router.get("/jobs")
def assessment_jobs(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return [{"id": job.id, "title": job.title} for job in db.query(Job).order_by(Job.title).all()]


@router.get("/mine")
def my_assessments(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role == "admin":
        raise HTTPException(403, "This view is for student accounts.")
    exams = db.query(AssessmentExam).filter_by(status="published", is_practice=False).order_by(AssessmentExam.starts_at, AssessmentExam.created_at.desc()).all()
    available = [_student_exam_json(db, exam, user) for exam in exams if _can_access_exam(db, exam, user)]
    attempts = db.query(AssessmentAttempt).filter_by(user_id=user.id).order_by(AssessmentAttempt.started_at.desc()).limit(100).all()
    return {"available": available, "attempts": [_attempt_summary(db, attempt) for attempt in attempts]}


def _practice_pool_query(db: Session, request: dict[str, Any]):
    """Active questions matching a practice request's subject, topic, category and difficulty choices."""
    difficulty = str(request.get("difficulty") or "medium").lower()
    if difficulty != "mixed" and difficulty not in DIFFICULTIES: raise HTTPException(422, "Choose easy, medium, hard, or mixed difficulty.")
    query = db.query(AssessmentQuestion).filter(AssessmentQuestion.active.is_(True))
    subject_ids = request.get("subject_ids") or ([request["subject_id"]] if request.get("subject_id") else [])
    if subject_ids: query = query.filter(AssessmentQuestion.subject_id.in_([int(item) for item in subject_ids]))
    topic_ids = request.get("topic_ids") or []
    if topic_ids: query = query.filter(AssessmentQuestion.topic_id.in_([int(item) for item in topic_ids]))
    if request.get("category"): query = query.filter(func.lower(AssessmentQuestion.category) == str(request["category"]).lower())
    if difficulty != "mixed": query = query.filter_by(difficulty=difficulty)
    if not runner_configured(): query = query.filter(AssessmentQuestion.question_type != "coding")
    return query


@router.post("/practice/preview")
def preview_practice(request: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(current_user)):
    """How many questions the current practice choices match, so the form can warn before starting."""
    _ = user
    return {"available": _practice_pool_query(db, request).count()}


@router.post("/practice")
def create_practice(request: dict[str, Any], db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "student": raise HTTPException(403, "Independent practice is available to student accounts.")
    count = int(request.get("question_count") or 10)
    if not 1 <= count <= 50: raise HTTPException(422, "Choose between 1 and 50 practice questions.")
    available = _practice_pool_query(db, request).all()
    if len(available) < count:
        raise HTTPException(422, f"Only {len(available)} matching questions are available. Reduce the count or broaden your subject/topic selection.")
    selected = random.sample(available, count)
    exam = AssessmentExam(
        title=f"Practice · {request.get('title') or request.get('subject') or request.get('category') or 'Mixed Assessment'}",
        description="Independent practice. This result does not affect ATS scoring or recruitment decisions.",
        assessment_type=str(request.get("assessment_type") or "practice"), status="published",
        duration_minutes=max(1, min(600, int(request.get("duration_minutes") or max(10, count * 2)))),
        passing_marks=0, attempt_limit=1, answer_release="immediate", audience="all", audience_data="{}",
        is_practice=True, adaptive=False, created_by=user.id, published_at=_now(),
    )
    db.add(exam); db.flush()
    for position, question in enumerate(selected, start=1):
        snapshot = question_snapshot(question)
        snapshot["subject_name"] = db.get(AssessmentSubject, question.subject_id).name if question.subject_id else "General"
        snapshot["topic_name"] = db.get(AssessmentTopic, question.topic_id).name if question.topic_id else "General"
        db.add(AssessmentExamQuestion(exam_id=exam.id, question_id=question.id, position=position, snapshot_json=json.dumps(snapshot)))
    db.commit(); db.refresh(exam)
    return _start_attempt(db, exam, user)


def _start_attempt(db: Session, exam: AssessmentExam, user: User) -> dict[str, Any]:
    if exam.status != "published" or exam.is_practice is False and not _can_access_exam(db, exam, user):
        raise HTTPException(404, "Assessment not found or not assigned to this student.")
    now = _now()
    if exam.starts_at and now < exam.starts_at: raise HTTPException(403, "This assessment is not open yet.")
    if exam.ends_at and now >= exam.ends_at: raise HTTPException(403, "This assessment has closed.")
    existing = db.query(AssessmentAttempt).filter_by(exam_id=exam.id, user_id=user.id, status="in_progress").first()
    if existing: return _attempt_json(db, existing, user)
    attempts = db.query(AssessmentAttempt).filter_by(exam_id=exam.id, user_id=user.id).count()
    if attempts >= exam.attempt_limit: raise HTTPException(409, "You have used all attempts for this assessment.")
    rows = _exam_questions(db, exam.id)
    if not rows: raise HTTPException(409, "This assessment has no configured questions.")
    chosen_snapshots: dict[str, dict[str, Any]] = {}
    roster = _variant_roster(db, exam, user)
    exam_options = decode(exam.audience_data, {}).get("_assessment_options", {})
    for row in rows:
        snapshot = decode(row.snapshot_json, {})
        variants = snapshot.get("variant_snapshots") or []
        if variants:
            snapshot = dict(variants[roster.index(user.id) % len(variants)])
        if exam_options.get("shuffle_options") and snapshot.get("options"):
            snapshot["options"] = list(snapshot["options"])
            random.shuffle(snapshot["options"])
        if variants or exam_options.get("shuffle_options"):
            chosen_snapshots[str(row.id)] = snapshot
    question_order = [row.id for row in rows]
    if exam_options.get("shuffle_questions"):
        random.shuffle(question_order)
    max_marks = sum(float((chosen_snapshots.get(str(row.id)) or decode(row.snapshot_json, {})).get("marks") or 0) for row in rows)
    state: dict[str, Any] = {"_variant_snapshots": chosen_snapshots, "_question_order": question_order}
    if exam.adaptive:
        count = min(len(rows), int(exam_options.get("adaptive_question_count") or len(rows)))
        first = _adaptive_pick(rows, chosen_snapshots, set(), "medium")
        state["_question_order"] = [first.id]
        state["_adaptive"] = {"count": count, "level": "medium", "path": [{"exam_question_id": first.id, "difficulty": _snapshot_for(first, chosen_snapshots).get("difficulty")}]}
        max_marks = 0
    attempt = AssessmentAttempt(exam_id=exam.id, user_id=user.id, max_marks=max_marks, result_json=json.dumps(state))
    db.add(attempt); db.commit(); db.refresh(attempt)
    return _attempt_json(db, attempt, user)


def _variant_roster(db: Session, exam: AssessmentExam, user: User) -> list[int]:
    if exam.audience == "selected":
        ids = [int(value) for value in decode(exam.audience_data, {}).get("student_ids", [])]
    elif exam.audience == "job" and exam.job_id:
        ids = [row[0] for row in db.query(Application.student_id).filter_by(job_id=exam.job_id).order_by(Application.student_id).all()]
    else:
        ids = [row[0] for row in db.query(User.id).filter_by(role="student").order_by(User.id).all()]
    if user.id not in ids:
        ids.append(user.id)
    return sorted(set(ids))


@router.post("/exams/{exam_id}/start")
def start_exam(exam_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "student": raise HTTPException(403, "Student account required.")
    return _start_attempt(db, _exam_or_404(db, exam_id), user)


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    attempt = _attempt_or_404(db, attempt_id)
    if user.role != "admin" and attempt.user_id != user.id: raise HTTPException(404, "Assessment attempt not found.")
    exam = _exam_or_404(db, attempt.exam_id)
    if exam.is_practice and user.role != "student": raise HTTPException(404, "Assessment attempt not found.")
    if attempt.status == "in_progress" and (_now() >= attempt.started_at + timedelta(minutes=exam.duration_minutes) or (exam.ends_at and _now() >= exam.ends_at)):
        _submit_attempt(db, attempt, exam)
    return _attempt_json(db, attempt, user, admin=user.role == "admin")


@router.put("/attempts/{attempt_id}/questions/{exam_question_id}")
def save_answer(attempt_id: int, exam_question_id: int, data: AnswerInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    attempt = _attempt_or_404(db, attempt_id)
    if attempt.user_id != user.id or user.role != "student": raise HTTPException(404, "Assessment attempt not found.")
    exam = _exam_or_404(db, attempt.exam_id)
    if attempt.status != "in_progress": raise HTTPException(409, "This attempt has already been submitted.")
    if _now() >= attempt.started_at + timedelta(minutes=exam.duration_minutes) or (exam.ends_at and _now() >= exam.ends_at):
        _submit_attempt(db, attempt, exam)
        raise HTTPException(409, "Time is up. Your saved answers were submitted automatically.")
    mapping = db.get(AssessmentExamQuestion, exam_question_id)
    if not mapping or mapping.exam_id != exam.id: raise HTTPException(404, "Question is not part of this assessment.")
    state = decode(attempt.result_json, {})
    if exam.adaptive:
        order = state.get("_question_order") or []
        if not order or mapping.id != order[-1]:
            raise HTTPException(409, "In an adaptive test you can only answer the current question.")
    question = _snapshot_for(mapping, state.get("_variant_snapshots", {}) if isinstance(state, dict) else {})
    if question.get("question_type") == "coding" and data.answer is not None:
        answer = data.answer
        if not isinstance(answer, dict) or str(answer.get("language") or "") not in ((question.get("coding") or {}).get("languages") or []):
            raise HTTPException(422, "Choose one of this question's programming languages.")
        if len(str(answer.get("source") or "")) > MAX_SOURCE_CHARS:
            raise HTTPException(422, f"Code must be at most {MAX_SOURCE_CHARS} characters.")
        data.answer = {"language": str(answer["language"]), "source": str(answer.get("source") or "")}
    response = db.query(AssessmentResponse).filter_by(attempt_id=attempt.id, exam_question_id=mapping.id).first()
    if not response:
        response = AssessmentResponse(attempt_id=attempt.id, exam_question_id=mapping.id)
        db.add(response)
    response.answer_json = json.dumps(data.answer)
    response.marked_for_review = data.marked_for_review
    response.seconds_spent = data.seconds_spent
    response.updated_at = _now()
    db.commit()
    return {"saved": True, "question_id": exam_question_id, "marked_for_review": response.marked_for_review}


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "student": raise HTTPException(403, "Only the student who owns this attempt can submit it.")
    attempt = _attempt_or_404(db, attempt_id)
    if attempt.user_id != user.id: raise HTTPException(404, "Assessment attempt not found.")
    exam = _exam_or_404(db, attempt.exam_id)
    if attempt.status == "in_progress": _submit_attempt(db, attempt, exam)
    return _attempt_json(db, attempt, user, admin=user.role == "admin")


_last_code_run: dict[int, float] = {}  # keyed by user id; HireX runs as a single API process
CODE_RUN_INTERVAL_SECONDS = 3.0


def _owned_live_attempt(db: Session, attempt_id: int, user: User) -> tuple[AssessmentAttempt, AssessmentExam]:
    attempt = _attempt_or_404(db, attempt_id)
    if attempt.user_id != user.id or user.role != "student": raise HTTPException(404, "Assessment attempt not found.")
    exam = _exam_or_404(db, attempt.exam_id)
    if attempt.status != "in_progress": raise HTTPException(409, "This attempt has already been submitted.")
    if _now() >= attempt.started_at + timedelta(minutes=exam.duration_minutes) or (exam.ends_at and _now() >= exam.ends_at):
        _submit_attempt(db, attempt, exam)
        raise HTTPException(409, "Time is up. Your saved answers were submitted automatically.")
    return attempt, exam


@router.get("/capabilities")
def assessment_capabilities(user: User = Depends(current_user)):
    """Whether coding questions can run here (a Judge0 server is configured) and which languages they support."""
    _ = user
    return code_runner_capabilities()


@router.post("/attempts/{attempt_id}/next")
def next_adaptive_question(attempt_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    attempt, exam = _owned_live_attempt(db, attempt_id, user)
    if not exam.adaptive: raise HTTPException(409, "Only adaptive tests deliver questions one at a time.")
    if not _adaptive_advance(db, attempt, exam):
        raise HTTPException(409, "That was the last question. Submit the test to finish.")
    db.commit(); db.refresh(attempt)
    return _attempt_json(db, attempt, user)


@router.post("/attempts/{attempt_id}/questions/{exam_question_id}/run-code")
def run_sample_tests(attempt_id: int, exam_question_id: int, data: CodeRunInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Run the student's code against the question's visible sample tests only. Nothing is saved or marked."""
    attempt, exam = _owned_live_attempt(db, attempt_id, user)
    mapping = db.get(AssessmentExamQuestion, exam_question_id)
    if not mapping or mapping.exam_id != exam.id: raise HTTPException(404, "Question is not part of this assessment.")
    state = decode(attempt.result_json, {})
    if exam.adaptive and mapping.id not in (state.get("_question_order") or []):
        raise HTTPException(404, "Question is not part of this assessment.")
    question = _snapshot_for(mapping, state.get("_variant_snapshots", {}) if isinstance(state, dict) else {})
    if question.get("question_type") != "coding": raise HTTPException(422, "Only coding questions can run code.")
    coding = question.get("coding") or {}
    if data.language not in (coding.get("languages") or []) or data.language not in CODE_LANGUAGES:
        raise HTTPException(422, "Choose one of this question's programming languages.")
    now = datetime.now().timestamp()
    if now - _last_code_run.get(user.id, 0) < CODE_RUN_INTERVAL_SECONDS:
        raise HTTPException(429, "Please wait a few seconds before running your code again.")
    _last_code_run[user.id] = now
    samples = [{"input": item.get("input", ""), "expected_output": item.get("expected_output", ""), "hidden": False} for item in coding.get("sample_tests") or []]
    if not samples: raise HTTPException(409, "This question has no sample tests to run.")
    try:
        return run_tests(data.language, data.source, samples, time_limit=float(coding.get("time_limit_seconds") or 2), wait_seconds=5)
    except CodeRunnerUnavailable as error:
        raise HTTPException(503, str(error)) from None


@router.post("/attempts/{attempt_id}/questions/{exam_question_id}/check-code")
def recheck_code(attempt_id: int, exam_question_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Run a submitted coding answer against all its test cases again, for example after the code runner was down."""
    attempt = _attempt_or_404(db, attempt_id)
    exam = _exam_or_404(db, attempt.exam_id)
    if attempt.status == "in_progress": raise HTTPException(409, "The student is still taking this test.")
    mapping = db.get(AssessmentExamQuestion, exam_question_id)
    if not mapping or mapping.exam_id != exam.id: raise HTTPException(404, "Question is not part of this attempt.")
    work = _pending_coding_checks(db, attempt, exam, only=mapping.id, force=True)
    if not work: raise HTTPException(409, "There is no submitted code to check for this question.")
    results = _run_coding_checks(work)
    if results[0][2] is None: raise HTTPException(503, results[0][3] or "The code could not be checked.")
    _apply_coding_results(results)
    db.flush()
    _calculate_attempt(db, attempt, exam)
    db.commit(); db.refresh(attempt)
    return _attempt_json(db, attempt, user, admin=True)


@router.post("/attempts/{attempt_id}/events")
def record_monitoring_events(attempt_id: int, data: MonitoringEventsInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Store contextual events from a monitored test: only the event type and how long it lasted."""
    attempt = _attempt_or_404(db, attempt_id)
    if attempt.user_id != user.id or user.role != "student": raise HTTPException(404, "Assessment attempt not found.")
    exam = _exam_or_404(db, attempt.exam_id)
    mode = _monitoring_mode(exam)
    if mode == "off": raise HTTPException(409, "This test is not monitored.")
    # Allow a final flush shortly after submission, but never long after.
    if attempt.status != "in_progress" and (not attempt.submitted_at or _now() > attempt.submitted_at + timedelta(seconds=120)):
        raise HTTPException(409, "This attempt has already been submitted.")
    allowed = MONITORING_EVENT_TYPES["browser"] | (MONITORING_EVENT_TYPES["camera"] if mode == "camera" else set())
    stored = db.query(func.count(AssessmentAttemptEvent.id)).filter_by(attempt_id=attempt.id).scalar() or 0
    saved = 0
    now = _now()
    for event in data.events:
        if event.type not in allowed or stored + saved >= MAX_EVENTS_PER_ATTEMPT:
            continue
        occurred = max(attempt.started_at, now - timedelta(seconds=event.seconds_ago))
        db.add(AssessmentAttemptEvent(attempt_id=attempt.id, event_type=event.type, duration_seconds=event.duration_seconds, occurred_at=occurred))
        saved += 1
    db.commit()
    return {"saved": saved}


@router.get("/attempts")
def my_attempts(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.query(AssessmentAttempt).filter_by(user_id=user.id).order_by(AssessmentAttempt.started_at.desc()).limit(200).all()
    return [_attempt_summary(db, row) for row in rows]


@router.post("/attempts/{attempt_id}/questions/{exam_question_id}/grade")
def grade_descriptive(attempt_id: int, exam_question_id: int, data: ManualGradeInput, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    attempt = _attempt_or_404(db, attempt_id)
    mapping = db.get(AssessmentExamQuestion, exam_question_id)
    if not mapping or mapping.exam_id != attempt.exam_id: raise HTTPException(404, "Question is not part of this attempt.")
    attempt_state = decode(attempt.result_json, {})
    snapshot = (attempt_state.get("_variant_snapshots", {}).get(str(mapping.id)) if isinstance(attempt_state, dict) else None) or decode(mapping.snapshot_json, {})
    if snapshot.get("question_type") not in {"descriptive", "coding"}: raise HTTPException(422, "Only written and coding answers can be marked by hand.")
    if data.marks_awarded > float(snapshot.get("marks") or 0): raise HTTPException(422, "Awarded marks cannot exceed the question maximum.")
    response = db.query(AssessmentResponse).filter_by(attempt_id=attempt.id, exam_question_id=mapping.id).first()
    if not response: raise HTTPException(409, "The student did not submit an answer to this question.")
    response.marks_awarded = data.marks_awarded
    response.is_correct = data.marks_awarded >= float(snapshot.get("marks") or 0)
    response.grader_feedback = data.feedback.strip()
    db.flush()
    exam = _exam_or_404(db, attempt.exam_id)
    _calculate_attempt(db, attempt, exam)
    db.commit(); db.refresh(attempt)
    return _attempt_json(db, attempt, user, admin=True)


@router.get("/admin/attempts")
def admin_attempts(exam_id: int | None = None, status: str | None = None, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    query = db.query(AssessmentAttempt).join(AssessmentExam, AssessmentExam.id == AssessmentAttempt.exam_id).filter(AssessmentExam.is_practice.is_(False))
    if exam_id: query = query.filter(AssessmentAttempt.exam_id == exam_id)
    if status: query = query.filter(AssessmentAttempt.status == status)
    attempts = query.order_by(AssessmentAttempt.started_at.desc()).limit(1000).all()
    recorded = _monitoring_summaries(db, [row.id for row in attempts])
    empty = {"counts": {}, "away": False, "last_event": None}
    result = []
    for row in attempts:
        exam = _exam_or_404(db, row.exam_id)
        result.append({**_attempt_summary(db, row, admin=True),
                       "expires_at": _utc_iso(row.started_at + timedelta(minutes=exam.duration_minutes)),
                       "monitoring": {"mode": _monitoring_mode(exam), **recorded.get(row.id, empty)}})
    return result


@router.get("/admin/exams/{exam_id}/analytics")
def exam_analytics(exam_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _exam_or_404(db, exam_id)
    if exam.is_practice: raise HTTPException(404, "Assessment not found.")
    attempts = db.query(AssessmentAttempt).filter_by(exam_id=exam.id).all()
    completed = [row for row in attempts if row.status in {"submitted", "pending_review"}]
    scores = [row.percentage for row in completed]
    outcomes = [outcome for outcome in (_passed(row, exam) for row in completed) if outcome is not None]
    question_stats = []
    for mapping in _exam_questions(db, exam.id):
        snapshot = decode(mapping.snapshot_json, {})
        responses = db.query(AssessmentResponse).filter_by(exam_question_id=mapping.id).all()
        correct = sum(1 for response in responses if response.is_correct is True)
        wrong = sum(1 for response in responses if response.is_correct is False)
        selections: dict[str, int] = {}
        for response in responses:
            answer = decode(response.answer_json)
            label = f"Coding · {answer.get('language')}" if isinstance(answer, dict) and "source" in answer else json.dumps(answer, sort_keys=True)
            selections[label] = selections.get(label, 0) + 1
        question_stats.append({
            "position": mapping.position, "prompt": snapshot.get("prompt"),
            "category": snapshot.get("category"), "subject_id": snapshot.get("subject_id"),
            "topic_id": snapshot.get("topic_id"), "difficulty": snapshot.get("difficulty"),
            "attempts": len(responses), "correct": correct, "incorrect": wrong,
            "unanswered": max(0, len(attempts) - len(responses)),
            "correct_rate": round(correct / max(1, len(responses)) * 100, 1),
            "average_seconds": round(sum(row.seconds_spent for row in responses) / max(1, len(responses)), 1),
            "common_answers": sorted([{"answer": key, "count": count} for key, count in selections.items()], key=lambda value: value["count"], reverse=True)[:5],
        })
    averages: dict[str, dict[str, float]] = {}
    for attempt in completed:
        result = decode(attempt.result_json, {})
        for row in result.get("subject_breakdown", []):
            item = averages.setdefault(row["name"], {"total": 0, "count": 0})
            item["total"] += row.get("percentage", 0); item["count"] += 1
    return {
        "exam": _exam_json(db, exam),
        "assigned": db.query(AssessmentAssignment.id).filter_by(exam_id=exam.id).count() if exam.audience == "selected" else db.query(User.id).filter_by(role="student").count() if exam.audience == "all" else db.query(Application.id).filter_by(job_id=exam.job_id).count(),
        "started": len(attempts), "completed": len(completed),
        "incomplete": sum(1 for attempt in attempts if attempt.status == "in_progress"),
        "pending_review": sum(1 for attempt in attempts if attempt.status == "pending_review"),
        "passed": outcomes.count(True),
        "failed": outcomes.count(False),
        "average_percentage": round(sum(scores) / len(scores), 1) if scores else None,
        "highest_percentage": max(scores) if scores else None,
        "lowest_percentage": min(scores) if scores else None,
        "pass_percentage": round(outcomes.count(True) / len(outcomes) * 100, 1) if outcomes else None,
        "subject_averages": [{"subject": name, "average_percentage": round(value["total"] / value["count"], 1)} for name, value in sorted(averages.items())],
        "question_stats": question_stats,
        "attempts": [_attempt_summary(db, attempt, admin=True) for attempt in completed],
    }


@router.get("/reports/attempts.csv")
def download_assessment_report(exam_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    exam = _exam_or_404(db, exam_id)
    attempts = db.query(AssessmentAttempt).filter_by(exam_id=exam.id).order_by(AssessmentAttempt.started_at).all()
    stream = io.StringIO()
    writer = csv.writer(stream)
    _write_csv_row(writer, ["Student", "Email", "Register number", "Attempt date", "Status", "Score", "Maximum marks", "Percentage", "Time seconds", "Pass/fail"])
    for attempt in attempts:
        student = db.get(User, attempt.user_id)
        _write_csv_row(writer, [student.name if student else "", student.email if student else "", student.register_number if student else "", attempt.started_at.isoformat(), attempt.status, attempt.score, attempt.max_marks, attempt.percentage, _time_used(attempt.time_taken_seconds, attempt, exam), {True: "Pass", False: "Fail", None: ""}[_passed(attempt, exam)]])
    stream.seek(0)
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=hirex-assessment-{exam_id}-results.csv"})


@router.get("/reports/my-attempts.csv")
def download_my_assessment_report(db: Session = Depends(get_db), user: User = Depends(current_user)):
    stream = io.StringIO()
    writer = csv.writer(stream)
    _write_csv_row(writer, ["Assessment", "Attempt date", "Status", "Score", "Maximum marks", "Percentage", "Time seconds"])
    for attempt in db.query(AssessmentAttempt).filter_by(user_id=user.id).order_by(AssessmentAttempt.started_at).all():
        exam = _exam_or_404(db, attempt.exam_id)
        _write_csv_row(writer, [exam.title, attempt.started_at.isoformat(), attempt.status, attempt.score, attempt.max_marks, attempt.percentage, _time_used(attempt.time_taken_seconds, attempt, exam)])
    stream.seek(0)
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=hirex-my-assessments.csv"})
