from datetime import datetime, date
from sqlalchemy import create_engine, String, Integer, Float, Boolean, DateTime, Date, ForeignKey, Text, UniqueConstraint, Index
from sqlalchemy.orm import DeclarativeBase, sessionmaker, mapped_column, Mapped, relationship
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
DB_URL = os.getenv('HIREX_DATABASE_URL', 'sqlite:///' + str(ROOT / 'hirex.db'))
if not DB_URL.startswith('sqlite:'):
    raise RuntimeError('HireX currently supports SQLite database URLs only.')
engine = create_engine(DB_URL, connect_args={'check_same_thread': False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
class Base(DeclarativeBase): pass

def get_db():
    db=SessionLocal()
    try: yield db
    finally: db.close()

class User(Base):
    __tablename__='users'
    id: Mapped[int]=mapped_column(primary_key=True)
    name: Mapped[str]=mapped_column(String(120))
    email: Mapped[str]=mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str]=mapped_column(String(255))
    role: Mapped[str]=mapped_column(String(20), default='student')
    email_verified: Mapped[bool]=mapped_column(Boolean, default=False, nullable=False)
    token_version: Mapped[int]=mapped_column(Integer, default=0, nullable=False)
    google_sub: Mapped[str]=mapped_column(String(255), nullable=True)
    department: Mapped[str]=mapped_column(String(120), nullable=True)
    register_number: Mapped[str]=mapped_column(String(80), nullable=True)
    profile_photo: Mapped[str]=mapped_column(String(500), nullable=True)
    date_of_birth: Mapped[date]=mapped_column(Date, nullable=True)
    academic_year: Mapped[str]=mapped_column(String(40), nullable=True)
    study_level: Mapped[str]=mapped_column(String(20), nullable=True)
    branch: Mapped[str]=mapped_column(String(120), nullable=True)
    department_description: Mapped[str]=mapped_column(Text, nullable=True)
    about: Mapped[str]=mapped_column(Text, nullable=True)
    address: Mapped[str]=mapped_column(Text, nullable=True)
    section: Mapped[str]=mapped_column(String(40), nullable=True)
    institution: Mapped[str]=mapped_column(String(180), nullable=True)
    additional_email: Mapped[str]=mapped_column(String(255), nullable=True)
    phone_number: Mapped[str]=mapped_column(String(40), nullable=True)
    gender: Mapped[str]=mapped_column(String(40), nullable=True)
    guardian_name: Mapped[str]=mapped_column(String(160), nullable=True)
    admin_type: Mapped[str]=mapped_column(String(30), nullable=True)
    # Set while a recruiter has suspended the account; login and every API call are refused until it is reactivated.
    suspended_at: Mapped[datetime]=mapped_column(DateTime, nullable=True)
    suspended_reason: Mapped[str]=mapped_column(String(500), nullable=True)
    suspended_by: Mapped[int]=mapped_column(ForeignKey('users.id'), nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class AuthRateLimit(Base):
    __tablename__='auth_rate_limits'
    scope: Mapped[str]=mapped_column(String(48), primary_key=True)
    subject_hash: Mapped[str]=mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[int]=mapped_column(Integer, primary_key=True)
    attempts: Mapped[int]=mapped_column(Integer, default=0, nullable=False)

class PasswordResetCode(Base):
    __tablename__='password_reset_codes'
    id: Mapped[int]=mapped_column(primary_key=True)
    email: Mapped[str]=mapped_column(String(255), index=True)
    code_hash: Mapped[str]=mapped_column(String(64))
    expires_at: Mapped[datetime]=mapped_column(DateTime)
    attempts: Mapped[int]=mapped_column(Integer, default=0)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class EmailVerificationCode(Base):
    __tablename__='email_verification_codes'
    __table_args__=(UniqueConstraint('email',name='uq_email_verification_email'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    email: Mapped[str]=mapped_column(String(255),index=True)
    code_hash: Mapped[str]=mapped_column(String(64))
    expires_at: Mapped[datetime]=mapped_column(DateTime)
    attempts: Mapped[int]=mapped_column(Integer,default=0)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)

class OAuthLoginState(Base):
    __tablename__='oauth_login_states'
    id: Mapped[int]=mapped_column(primary_key=True)
    state_hash: Mapped[str]=mapped_column(String(64),unique=True,index=True)
    nonce: Mapped[str]=mapped_column(String(128))
    pkce_verifier: Mapped[str]=mapped_column(String(128))
    expires_at: Mapped[datetime]=mapped_column(DateTime)
    used_at: Mapped[datetime]=mapped_column(DateTime,nullable=True)
    login_code_hash: Mapped[str]=mapped_column(String(64),nullable=True,index=True,unique=True)
    login_code_expires_at: Mapped[datetime]=mapped_column(DateTime,nullable=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'),nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=datetime.utcnow)

class Job(Base):
    __tablename__='jobs'
    id: Mapped[int]=mapped_column(primary_key=True)
    title: Mapped[str]=mapped_column(String(160))
    description: Mapped[str]=mapped_column(Text)
    minimum_score: Mapped[int]=mapped_column(Integer, default=70)
    required_skills: Mapped[str]=mapped_column(Text)
    optional_skills: Mapped[str]=mapped_column(Text, default='')
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    created_by: Mapped[int]=mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

DECISIONS=('shortlisted','rejected','hired')
CLOSED_DECISIONS=frozenset({'rejected','hired'})

class Application(Base):
    __tablename__='applications'
    id: Mapped[int]=mapped_column(primary_key=True)
    student_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    job_id: Mapped[int]=mapped_column(ForeignKey('jobs.id'), index=True)
    status: Mapped[str]=mapped_column(String(40), default='Applied')
    current_stage: Mapped[str]=mapped_column(String(40), default='ATS Screening')
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    # Recruiter decision, kept apart from `status`, which the ATS pipeline rewrites on upload/analysis.
    decision: Mapped[str]=mapped_column(String(20), nullable=True)
    decision_at: Mapped[datetime]=mapped_column(DateTime, nullable=True)
    decided_by: Mapped[int]=mapped_column(ForeignKey('users.id'), nullable=True)
    # Optional details the candidate gives when applying.
    phone: Mapped[str]=mapped_column(String(40), nullable=True)
    experience_summary: Mapped[str]=mapped_column(Text, nullable=True)
    cover_letter: Mapped[str]=mapped_column(Text, nullable=True)
    portfolio_url: Mapped[str]=mapped_column(String(500), nullable=True)
    availability: Mapped[str]=mapped_column(String(120), nullable=True)
    student: Mapped['User']=relationship(foreign_keys=[student_id])
    job: Mapped['Job']=relationship(foreign_keys=[job_id])
    resume: Mapped['Resume']=relationship(back_populates='application', uselist=False)
    result: Mapped['ATSResult']=relationship(back_populates='application', uselist=False)
    hr_interview: Mapped['HRInterview']=relationship(back_populates='application', uselist=False)

class Resume(Base):
    __tablename__='resumes'
    id: Mapped[int]=mapped_column(primary_key=True)
    student_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    application_id: Mapped[int]=mapped_column(ForeignKey('applications.id'), unique=True)
    filename: Mapped[str]=mapped_column(String(255))
    file_path: Mapped[str]=mapped_column(String(500))
    extracted_text: Mapped[str]=mapped_column(Text)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    application: Mapped[Application]=relationship(back_populates='resume')

class ATSResult(Base):
    __tablename__='ats_results'
    id: Mapped[int]=mapped_column(primary_key=True)
    application_id: Mapped[int]=mapped_column(ForeignKey('applications.id'), unique=True)
    overall_score: Mapped[float]=mapped_column(Float)
    details: Mapped[str]=mapped_column(Text)
    qualification_status: Mapped[str]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    application: Mapped[Application]=relationship(back_populates='result')

class HRInterview(Base):
    """A live HR interview the recruiter runs outside HireX (Google Meet); HireX stores and shows the invitation."""
    __tablename__='hr_interviews'
    id: Mapped[int]=mapped_column(primary_key=True)
    application_id: Mapped[int]=mapped_column(ForeignKey('applications.id'), unique=True)
    candidate_id: Mapped[int]=mapped_column(ForeignKey('users.id'), index=True)
    created_by: Mapped[int]=mapped_column(ForeignKey('users.id'))
    starts_at: Mapped[datetime]=mapped_column(DateTime)
    ends_at: Mapped[datetime]=mapped_column(DateTime)
    meeting_url: Mapped[str]=mapped_column(String(500))
    note: Mapped[str]=mapped_column(Text, default='')
    cancelled_at: Mapped[datetime]=mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    application: Mapped[Application]=relationship(back_populates='hr_interview')

class Notification(Base):
    """In-app notice for one user. `link` names an app area (applications, interviews, assessments), not a URL."""
    __tablename__='notifications'
    __table_args__=(Index('ix_notifications_user_created','user_id','created_at'),)
    id: Mapped[int]=mapped_column(primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey('users.id'))
    title: Mapped[str]=mapped_column(String(160))
    body: Mapped[str]=mapped_column(Text, default='')
    link: Mapped[str]=mapped_column(String(40), default='')
    read_at: Mapped[datetime]=mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

