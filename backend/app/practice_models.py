"""Self-practice AI interviews a student runs on their own.

Kept apart from recruiter-scheduled ``interview_sessions`` so practice never appears in recruiter
interview lists, reviews or analytics.
"""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class PracticeInterview(Base):
    __tablename__ = "practice_interviews"
    __table_args__ = (Index("ix_practice_interviews_user_created", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    focus: Mapped[str] = mapped_column(String(20), default="mixed")
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")
    question_count: Mapped[int] = mapped_column(Integer, default=5)
    status: Mapped[str] = mapped_column(String(20), default="in_progress", index=True)
    context_json: Mapped[str] = mapped_column(Text, default="{}")
    summary_json: Mapped[str] = mapped_column(Text, nullable=True)
    generation_started_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)


class PracticeInterviewTurn(Base):
    __tablename__ = "practice_interview_turns"
    __table_args__ = (UniqueConstraint("practice_id", "sequence", name="uq_practice_turn_sequence"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    practice_id: Mapped[str] = mapped_column(ForeignKey("practice_interviews.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(Text)
    competency: Mapped[str] = mapped_column(String(200), default="General")
    answer: Mapped[str] = mapped_column(Text, nullable=True)
    evaluation_json: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    answered_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
