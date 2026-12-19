from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class AssessmentSubject(Base):
    __tablename__ = "assessment_subjects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    category: Mapped[str] = mapped_column(String(80), default="Technical")
    description: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AssessmentTopic(Base):
    __tablename__ = "assessment_topics"
    __table_args__ = (UniqueConstraint("subject_id", "name", name="uq_assessment_topic_subject_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("assessment_subjects.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("assessment_topics.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(140))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AssessmentQuestion(Base):
    __tablename__ = "assessment_questions"
    __table_args__ = (Index("ix_assessment_questions_lookup", "subject_id", "topic_id", "difficulty", "active"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    prompt: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80), default="Technical")
    subject_id: Mapped[int] = mapped_column(ForeignKey("assessment_subjects.id", ondelete="SET NULL"), nullable=True, index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("assessment_topics.id", ondelete="SET NULL"), nullable=True, index=True)
    difficulty: Mapped[str] = mapped_column(String(16), default="medium")
    question_type: Mapped[str] = mapped_column(String(24), default="single_choice")
    options_json: Mapped[str] = mapped_column(Text, default="[]")
    correct_answer_json: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text, default="")
    concept: Mapped[str] = mapped_column(Text, default="")
    rubric_json: Mapped[str] = mapped_column(Text, default="[]")
    # Coding questions only: languages, starter code and time limit. Test cases live in correct_answer_json.
    coding_json: Mapped[str] = mapped_column(Text, default="{}")
    marks: Mapped[float] = mapped_column(Float, default=1)
    negative_marks: Mapped[float] = mapped_column(Float, default=0)
    tolerance: Mapped[float] = mapped_column(Float, default=0)
    source: Mapped[str] = mapped_column(String(20), default="manual")
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AssessmentExam(Base):
    __tablename__ = "assessment_exams"
    __table_args__ = (Index("ix_assessment_exams_status_dates", "status", "starts_at", "ends_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="")
    assessment_type: Mapped[str] = mapped_column(String(32), default="technical")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30)
    passing_marks: Mapped[float] = mapped_column(Float, default=0)
    attempt_limit: Mapped[int] = mapped_column(Integer, default=1)
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    answer_release: Mapped[str] = mapped_column(String(20), default="immediate")
    answers_released: Mapped[bool] = mapped_column(Boolean, default=False)
    audience: Mapped[str] = mapped_column(String(20), default="all")
    audience_data: Mapped[str] = mapped_column(Text, default="{}")
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)
    is_practice: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    adaptive: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    published_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)


class AssessmentExamQuestion(Base):
    __tablename__ = "assessment_exam_questions"
    __table_args__ = (UniqueConstraint("exam_id", "position", name="uq_assessment_exam_question_position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("assessment_exams.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("assessment_questions.id", ondelete="SET NULL"), nullable=True)
    position: Mapped[int] = mapped_column(Integer)
    snapshot_json: Mapped[str] = mapped_column(Text)


class AssessmentAssignment(Base):
    __tablename__ = "assessment_assignments"
    __table_args__ = (UniqueConstraint("exam_id", "user_id", name="uq_assessment_assignment_exam_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("assessment_exams.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assigned_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AssessmentAttempt(Base):
    __tablename__ = "assessment_attempts"
    __table_args__ = (Index("ix_assessment_attempts_exam_status", "exam_id", "status"), Index("ix_assessment_attempts_user_created", "user_id", "started_at"))

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("assessment_exams.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="in_progress")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    score: Mapped[float] = mapped_column(Float, default=0)
    max_marks: Mapped[float] = mapped_column(Float, default=0)
    percentage: Mapped[float] = mapped_column(Float, default=0)
    time_taken_seconds: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, default=0)
    unanswered_count: Mapped[int] = mapped_column(Integer, default=0)
    result_json: Mapped[str] = mapped_column(Text, default="{}")


class AssessmentResponse(Base):
    __tablename__ = "assessment_responses"
    __table_args__ = (UniqueConstraint("attempt_id", "exam_question_id", name="uq_assessment_response_attempt_question"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("assessment_attempts.id", ondelete="CASCADE"), index=True)
    exam_question_id: Mapped[int] = mapped_column(ForeignKey("assessment_exam_questions.id"), index=True)
    answer_json: Mapped[str] = mapped_column(Text, default="null")
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False)
    seconds_spent: Mapped[int] = mapped_column(Integer, default=0)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=True)
    marks_awarded: Mapped[float] = mapped_column(Float, default=0)
    grader_feedback: Mapped[str] = mapped_column(Text, default="")
    # Coding questions only: the per-test-case results of the last code check.
    evaluation_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AssessmentAttemptEvent(Base):
    """A contextual event recorded during a monitored test, for human review only.

    Only the event type and how long a condition lasted are stored; no video, audio or images.
    Events never change a score or end an attempt.
    """

    __tablename__ = "assessment_attempt_events"
    __table_args__ = (Index("ix_assessment_attempt_events_attempt_time", "attempt_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("assessment_attempts.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
