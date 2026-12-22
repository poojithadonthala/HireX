from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse, RedirectResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, EmailStr, Field, field_validator
from pathlib import Path
from dotenv import load_dotenv
from datetime import datetime, date, time, timedelta, timezone
from typing import Literal
from uuid import uuid4
from email.message import EmailMessage
from urllib.parse import urlencode, quote, urlsplit
from urllib.request import Request as UrlRequest, urlopen
from jose import jwt, JWTError
import base64, hashlib, hmac, json, re, io, os, secrets, smtplib, ssl
import textwrap

# Load backend/.env before importing modules that capture configuration during
# import (notably auth.py, which reads HIREX_SECRET at module initialization).
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)

from .database import get_db, User, Job, Application, Resume, ATSResult, PasswordResetCode, EmailVerificationCode, OAuthLoginState, HRInterview, CLOSED_DECISIONS
from .auth import hash_password, verify_password, token_for, current_user, require_admin, is_suspended, SUSPENDED_MESSAGE
from .auth_protection import auth_rate_limit
from .config import validate_runtime_config
from .error_handling import ErrorResponses, maintenance_enabled
from .request_limits import RequestSizeLimit
from .services.scoring import analyze
from .services.documents import extract_document_text
from .assessment_api import router as assessment_router
from .interview_api import router as interview_router
from .interview_models import InterviewSession, InterviewTurn
from .assessment_models import AssessmentAttempt, AssessmentExam, AssessmentExamQuestion, AssessmentResponse
from .assessment_api import _delivered_mappings, _snapshot_for
from .services import ranking as candidate_ranking_service
from .practice_models import PracticeInterview
from .student_tools_api import router as student_tools_router
from .services.readiness import compute_readiness
from .notifications_api import router as notifications_router, notify

RUNTIME_ENV=validate_runtime_config()
app=FastAPI(title='HireX ATS API', version='1.0.0', docs_url=None if RUNTIME_ENV=='production' else '/docs', redoc_url=None if RUNTIME_ENV=='production' else '/redoc', openapi_url=None if RUNTIME_ENV=='production' else '/openapi.json')
default_cors_origins=['http://localhost:5173','http://127.0.0.1:5173','http://localhost:5174','http://127.0.0.1:5174']
cors_origins=[origin.strip().rstrip('/') for origin in os.getenv('HIREX_CORS_ORIGINS', ','.join(default_cors_origins)).split(',') if origin.strip()]
# The last one added runs first, so CORS wraps the other two and its headers also reach their error answers.
app.add_middleware(RequestSizeLimit)
app.add_middleware(ErrorResponses)
app.add_middleware(CORSMiddleware, allow_origins=cors_origins, allow_credentials=False, allow_methods=['*'], allow_headers=['*'], expose_headers=['Retry-After'])
app.include_router(assessment_router)
app.include_router(interview_router)
app.include_router(notifications_router)
app.include_router(student_tools_router)
UPLOADS=Path(__file__).resolve().parents[1]/'uploads'; UPLOADS.mkdir(exist_ok=True)
PHONE_MESSAGE='Enter a valid phone number (6 to 15 digits).'
def clean_phone(value):
    """Trimmed phone number or None; digits with + ( ) - . and spaces, 6 to 15 digits."""
    if value is None: return None
    value=str(value).strip()
    if not value: return None
    if not re.fullmatch(r'[0-9+()\-.\s]+',value) or not 6<=sum(ch.isdigit() for ch in value)<=15: raise ValueError(PHONE_MESSAGE)
    return value
PASSWORD_RULE_MESSAGE='Use at least 8 characters, including a letter and a number.'
def check_new_password(value):
    """New passwords need a letter and a digit on top of the 8-128 length the models enforce."""
    if not re.search(r'[A-Za-z]',value or '') or not re.search(r'\d',value or ''): raise HTTPException(422,PASSWORD_RULE_MESSAGE)
MIN_STUDENT_AGE=16
def check_profile_dates(date_of_birth,academic_year):
    """Shared sign-up/profile rules: a realistic birth date and an academic period that ends after it starts."""
    if date_of_birth:
        today=date.today()
        if date_of_birth>=today: raise HTTPException(422,'Date of birth must be in the past.')
        age=today.year-date_of_birth.year-((today.month,today.day)<(date_of_birth.month,date_of_birth.day))
        if age<MIN_STUDENT_AGE: raise HTTPException(422,f'You must be at least {MIN_STUDENT_AGE} years old.')
        if age>100: raise HTTPException(422,'Enter a valid date of birth.')
    text=(academic_year or '').strip()
    if text:
        match=re.fullmatch(r'(\d{4})-(\d{4})',text)
        if not match: raise HTTPException(422,'Academic year must use the format 2023-2027.')
        start,end=int(match.group(1)),int(match.group(2))
        if start<1950 or end>today_year()+10 or end<=start or end-start>6:
            raise HTTPException(422,'Academic year must end after it starts and span at most 6 years, for example 2023-2027.')
def today_year(): return date.today().year
class Registration(BaseModel):
    name:str=Field(min_length=2,max_length=120); email:EmailStr; password:str=Field(min_length=8,max_length=128); department:str=Field(min_length=1,max_length=120); register_number:str=Field(min_length=1,max_length=80)
    date_of_birth:date|None=None; academic_year:str|None=Field(default=None,max_length=40); study_level:str|None=Field(default=None,max_length=20); branch:str|None=Field(default=None,max_length=120); department_description:str|None=Field(default=None,max_length=2000); about:str|None=Field(default=None,max_length=2000); address:str|None=Field(default=None,max_length=1000); section:str|None=Field(default=None,max_length=40); institution:str|None=Field(default=None,max_length=180); additional_email:EmailStr|None=None; phone_number:str|None=Field(default=None,max_length=40); gender:str|None=Field(default=None,max_length=40); guardian_name:str|None=Field(default=None,max_length=160)
    @field_validator('date_of_birth','additional_email',mode='before')
    @classmethod
    def blank_optional_values(cls,value): return None if value=='' else value
class JobInput(BaseModel): title:str; description:str; minimum_score:int=Field(ge=0,le=100); required_skills:list[str]; optional_skills:list[str]=[]; active:bool=True
class Login(BaseModel): email:EmailStr; password:str
class ProfileInput(BaseModel):
    name:str=Field(min_length=2,max_length=120); department:str|None=Field(default=None,max_length=120); register_number:str|None=Field(default=None,max_length=80)
    date_of_birth:date|None=None; academic_year:str|None=Field(default=None,max_length=40); study_level:str|None=Field(default=None,max_length=20); branch:str|None=Field(default=None,max_length=120); department_description:str|None=Field(default=None,max_length=2000); about:str|None=Field(default=None,max_length=2000); address:str|None=Field(default=None,max_length=1000); section:str|None=Field(default=None,max_length=40); institution:str|None=Field(default=None,max_length=180); additional_email:EmailStr|None=None; phone_number:str|None=Field(default=None,max_length=40); gender:str|None=Field(default=None,max_length=40); guardian_name:str|None=Field(default=None,max_length=160)
    @field_validator('date_of_birth','additional_email',mode='before')
    @classmethod
    def blank_optional_values(cls,value): return None if value=='' else value
class PasswordInput(BaseModel): current_password:str; new_password:str=Field(min_length=8,max_length=128); confirm_password:str
class PasswordResetRequest(BaseModel): email:EmailStr
class PasswordResetConfirm(BaseModel): email:EmailStr; otp:str=Field(min_length=6,max_length=6,pattern=r'^\d{6}$'); new_password:str=Field(min_length=8,max_length=128); confirm_password:str
class EmailVerificationConfirm(BaseModel): email:EmailStr; otp:str=Field(min_length=6,max_length=6,pattern=r'^\d{6}$')
class GoogleCodeExchange(BaseModel): code:str=Field(min_length=20,max_length=256)
class ApplicationDetailsInput(BaseModel):
    phone:str|None=Field(default=None,max_length=40); experience_summary:str|None=Field(default=None,max_length=4000); cover_letter:str|None=Field(default=None,max_length=5000)
    portfolio_url:str|None=Field(default=None,max_length=500); availability:str|None=Field(default=None,max_length=120)
class DecisionInput(BaseModel): decision:Literal['shortlisted','rejected','hired']
class HRInterviewInput(BaseModel):
    starts_at:datetime; ends_at:datetime; meeting_url:str=Field(min_length=1,max_length=500); note:str=Field(default='',max_length=1000)

def user_json(u,include_private=False):
    result={'id':u.id,'name':u.name,'email':u.email,'role':u.role,'admin_type':u.admin_type,'department':u.department,'register_number':u.register_number,'photo_url':f'/api/profile/photo?v={Path(u.profile_photo).name}' if u.profile_photo else None}
    if include_private:
        result.update({key:getattr(u,key) for key in ('date_of_birth','academic_year','study_level','branch','department_description','about','address','section','institution','additional_email','phone_number','gender','guardian_name')})
    return result
def job_json(j): return {'id':j.id,'title':j.title,'description':j.description,'minimum_score':j.minimum_score,'required_skills':j.required_skills.splitlines(),'optional_skills':j.optional_skills.splitlines(),'active':j.active,'created_at':_utc_iso(j.created_at)}
def _job_criteria_snapshot(job):
    return {
        'title':job.title or '',
        'description':job.description or '',
        'minimum_score':60 if job.minimum_score is None else int(job.minimum_score),
        'required_skills':[value.strip() for value in (job.required_skills or '').splitlines() if value.strip()],
        'preferred_skills':[value.strip() for value in (job.optional_skills or '').splitlines() if value.strip()],
    }
def _job_criteria_hash(job):
    payload=json.dumps(_job_criteria_snapshot(job),ensure_ascii=False,sort_keys=True,separators=(',',':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()
def _resume_fingerprint(application):
    text=application.resume.extracted_text if application.resume else None
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest() if text is not None else None
def _analysis_details(application):
    details=json.loads(application.result.details)
    context=details.get('job_context') or {}
    stale=(not context.get('criteria_hash') or context.get('criteria_hash')!=_job_criteria_hash(application.job)
           or not details.get('resume_fingerprint') or details.get('resume_fingerprint')!=_resume_fingerprint(application))
    details['is_stale']=bool(stale)
    if stale:
        details['analyzed_qualification_status']=details.get('qualification_status',application.result.qualification_status)
        details['qualification_status']='STALE'
        details['stale_reason']='The job criteria or resume changed after this analysis. Run the analysis again to refresh it.'
    else:
        details['analyzed_qualification_status']=details.get('qualification_status',application.result.qualification_status)
    return details
DECISION_LABELS={'shortlisted':'Shortlisted','rejected':'Not selected','hired':'Hired'}
def _utc_iso(value): return value.isoformat()+'Z' if value else None
def hr_interview_json(row):
    if not row: return None
    return {'starts_at':_utc_iso(row.starts_at),'ends_at':_utc_iso(row.ends_at),'meeting_url':row.meeting_url,'note':row.note or '','cancelled':row.cancelled_at is not None,'updated_at':_utc_iso(row.updated_at)}
def app_json(a):
    return {**_app_core_json(a),
            'decision':a.decision,'decision_label':DECISION_LABELS.get(a.decision),'decision_at':_utc_iso(a.decision_at),'closed':a.decision in CLOSED_DECISIONS,
            'details':{'phone':a.phone,'experience_summary':a.experience_summary,'cover_letter':a.cover_letter,'portfolio_url':a.portfolio_url,'availability':a.availability},
            'hr_interview':hr_interview_json(a.hr_interview)}
def _display_stage(a):
    """Stage shown to people: a recruiter decision moves the application past ATS screening."""
    if a.decision=='hired': return 'Hired'
    if a.decision=='rejected': return 'Not selected'
    if a.decision=='shortlisted':
        invite=a.hr_interview
        return 'HR interview' if invite is not None and invite.cancelled_at is None else 'Shortlisted'
    return a.current_stage
def _app_core_json(a):
    details=_analysis_details(a) if a.result else None
    stale=bool(details and details['is_stale'])
    return {'id':a.id,'student_id':a.student_id,'student_name':a.student.name,'student_email':a.student.email,'department':a.student.department,'register_number':a.student.register_number,'photo_url':'/api/profile/photo' if a.student.profile_photo else None,'job_id':a.job_id,'job_title':a.job.title,'analysis_job_title':(details or {}).get('job_context',{}).get('title',a.job.title),'status':'Reanalysis Required' if stale else a.status,'current_stage':'ATS Reanalysis Required' if stale else _display_stage(a),'created_at':_utc_iso(a.created_at),'score':None if stale else (a.result.overall_score if a.result else None),'historical_score':a.result.overall_score if stale else None,'qualification_status':'STALE' if stale else (a.result.qualification_status if a.result else 'Pending'),'analysis_stale':stale,'has_resume':bool(a.resume),'assessment_at':_utc_iso(a.result.created_at) if a.result else None}
@app.get('/api/health')
@app.get('/health')
def health(): return {'status':'maintenance' if maintenance_enabled() else 'ok'}
@app.post('/api/auth/register', dependencies=[Depends(auth_rate_limit('register',ip_limit=5,window_seconds=3600))])
def register(data:Registration,db:Session=Depends(get_db)):
    email=str(data.email).strip().casefold()
    email_exists=db.query(User).filter(func.lower(User.email)==email).first() is not None
    name=data.name.strip(); department=data.department.strip()
    register_number=data.register_number.strip()
    if len(name)<2: raise HTTPException(422,'Full name is required.')
    if not department: raise HTTPException(422,'Department is required.')
    if not register_number: raise HTTPException(422,'Register number is required.')
    if db.query(User).filter(User.role=='student',func.lower(User.register_number)==register_number.lower()).first(): raise HTTPException(409,'That register number is already in use.')
    check_new_password(data.password)
    check_profile_dates(data.date_of_birth,data.academic_year)
    if data.additional_email and str(data.additional_email).strip().casefold()==email: raise HTTPException(422,'Additional email must be different from your login email.')
    try: clean_phone(data.phone_number)
    except ValueError: raise HTTPException(422,PHONE_MESSAGE)
    fields=('date_of_birth','academic_year','study_level','branch','department_description','about','address','section','institution','phone_number','gender','guardian_name')
    if data.study_level and data.study_level not in {'UG','PG'}: raise HTTPException(422,'Choose UG or PG for study level.')
    if email_exists: return {'message':'If an account can be created, verification instructions will be sent.','email':email,'verification_required':True}
    values={key:(getattr(data,key).strip() if isinstance(getattr(data,key),str) else getattr(data,key)) for key in fields}
    values['additional_email']=str(data.additional_email).strip().casefold() if data.additional_email else None
    u=User(name=name,email=email,password_hash=hash_password(data.password),role='student',email_verified=False,department=department,register_number=register_number,**values); db.add(u)
    try: db.commit()
    except IntegrityError:
        db.rollback(); return {'message':'If an account can be created, verification instructions will be sent.','email':email,'verification_required':True}
    db.refresh(u)
    code=create_email_verification(db,email)
    try: delivery=deliver_auth_code(email,code,'Verify your HireX email','Your HireX email verification code is {code}. It expires in 10 minutes. If you did not create this account, you can ignore this message.')
    except HTTPException:
        db.delete(u); db.query(EmailVerificationCode).filter_by(email=email).delete(synchronize_session=False); db.commit(); raise
    except Exception:
        db.delete(u); db.query(EmailVerificationCode).filter_by(email=email).delete(synchronize_session=False); db.commit()
        return {'message':'If an account can be created, verification instructions will be sent.','email':email,'verification_required':True}
    message='A verification code was sent to your email. Enter it below to continue.' if delivery['delivered'] else 'Email delivery is not configured in local development. Use the verification code shown below.'
    result={'message':message,'email':email,'verification_required':True}
    if delivery['dev_code']: result['dev_code']=delivery['dev_code']
    return result

@app.post('/api/auth/verify-email', dependencies=[Depends(auth_rate_limit('verify-email',ip_limit=20,window_seconds=900,account_limit=8))])
def verify_email(data:EmailVerificationConfirm,db:Session=Depends(get_db)):
    email=str(data.email).strip().casefold(); record=db.query(EmailVerificationCode).filter_by(email=email).first()
    if not record or record.expires_at<=datetime.utcnow() or record.attempts>=5:
        if record: db.delete(record); db.commit()
        raise HTTPException(400,'The code is invalid or expired. Request a new code.')
    if not hmac.compare_digest(record.code_hash,email_verification_hash(email,data.otp)):
        record.attempts+=1; db.commit()
        raise HTTPException(400,'The code is invalid or expired. Request a new code.')
    user=db.query(User).filter(func.lower(User.email)==email).first()
    if not user: db.delete(record); db.commit(); raise HTTPException(400,'The code is invalid or expired. Request a new code.')
    user.email_verified=True; db.delete(record); db.commit(); db.refresh(user)
    return {'access_token':token_for(user),'token_type':'bearer','user':user_json(user,include_private=True)}

@app.post('/api/auth/verify-email/resend', dependencies=[Depends(auth_rate_limit('verify-resend',ip_limit=10,window_seconds=3600,account_limit=4))])
def resend_email_verification(data:PasswordResetRequest,db:Session=Depends(get_db)):
    email=str(data.email).strip().casefold(); now=datetime.utcnow()
    record=db.query(EmailVerificationCode).filter_by(email=email).first()
    if record and record.created_at>now-timedelta(seconds=60):
        return {'message':'If the account requires verification, a new code will be sent when the resend delay has passed.'}
    user=db.query(User).filter(func.lower(User.email)==email).first()
    if user and not user.email_verified:
        if record: db.delete(record); db.commit()
        code=create_email_verification(db,email)
        try: delivery=deliver_auth_code(email,code,'Verify your HireX email','Your HireX email verification code is {code}. It expires in 10 minutes. If you did not request this code, you can ignore this message.')
        except HTTPException:
            db.query(EmailVerificationCode).filter_by(email=email).delete(synchronize_session=False); db.commit(); raise
        except Exception:
            return {'message':'If the account requires verification and mail is available, instructions will be sent.'}
        message='A new verification code was sent to your email.' if delivery['delivered'] else 'Email delivery is not configured in local development. Use the verification code shown below.'
        result={'message':message}
        if delivery['dev_code']: result['dev_code']=delivery['dev_code']
        return result
    return {'message':'If the account requires verification, a new code has been sent.'}
@app.post('/api/auth/login', dependencies=[Depends(auth_rate_limit('login',ip_limit=30,window_seconds=900,account_limit=10))])
def login(data:Login,db:Session=Depends(get_db)):
    u=db.query(User).filter(func.lower(User.email)==str(data.email).strip().casefold()).first()
    if not u or not verify_password(data.password,u.password_hash) or not u.email_verified: raise HTTPException(401,'Incorrect email or password, or account verification is incomplete.')
    if is_suspended(u): raise HTTPException(403,SUSPENDED_MESSAGE)
    return {'access_token':token_for(u),'token_type':'bearer','user':user_json(u,include_private=True)}
@app.post('/api/auth/logout')
def logout(db:Session=Depends(get_db),u:User=Depends(current_user)):
    u.token_version=int(u.token_version or 0)+1; db.commit()
    return {'message':'Signed out. Existing HireX sessions have been revoked.'}
@app.get('/api/auth/me')
def me(u:User=Depends(current_user)): return user_json(u,include_private=True)
@app.get('/api/profile')
def profile(u:User=Depends(current_user)): return user_json(u,include_private=True)
@app.put('/api/profile')
def update_profile(data:ProfileInput,db:Session=Depends(get_db),u:User=Depends(current_user)):
    name=data.name.strip(); department=(data.department or '').strip() or None; register_number=(data.register_number or '').strip() or None
    if not name: raise HTTPException(422,'Full name is required.')
    if u.role=='student' and not department: raise HTTPException(422,'Department is required for student accounts.')
    if u.role=='student' and not register_number: raise HTTPException(422,'Register number is required for student accounts.')
    if register_number and db.query(User).filter(User.id!=u.id,User.role=='student',func.lower(User.register_number)==register_number.lower()).first(): raise HTTPException(409,'That register number is already in use.')
    check_profile_dates(data.date_of_birth,data.academic_year)
    try: clean_phone(data.phone_number)
    except ValueError: raise HTTPException(422,PHONE_MESSAGE)
    # Only compared with the user's own login email: refusing another account's address would reveal which emails are registered.
    if data.additional_email and str(data.additional_email).strip().casefold()==(u.email or '').casefold():
        raise HTTPException(422,'Additional email must be different from your login email.')
    u.name=name; u.department=department; u.register_number=register_number
    if data.study_level and data.study_level not in {'UG','PG'}: raise HTTPException(422,'Choose UG or PG for study level.')
    for key in ('date_of_birth','academic_year','study_level','branch','department_description','about','address','section','institution','phone_number','gender','guardian_name'):
        value=getattr(data,key); setattr(u,key,value.strip() if isinstance(value,str) else value)
    u.additional_email=str(data.additional_email).strip().casefold() if data.additional_email else None
    db.commit(); db.refresh(u); return user_json(u,include_private=True)
@app.post('/api/profile/password')
def change_password(data:PasswordInput,db:Session=Depends(get_db),u:User=Depends(current_user)):
    if not verify_password(data.current_password,u.password_hash): raise HTTPException(400,'Current password is incorrect.')
    if data.new_password!=data.confirm_password: raise HTTPException(422,'New password and confirmation do not match.')
    check_new_password(data.new_password)
    if verify_password(data.new_password,u.password_hash): raise HTTPException(422,'Choose a new password different from your current password.')
    u.password_hash=hash_password(data.new_password); u.token_version=int(u.token_version or 0)+1; db.commit(); return {'message':'Password changed successfully. Sign in again to continue.'}
def password_reset_hash(email,code):
    secret=os.getenv('HIREX_SECRET','').encode()
    return hmac.new(secret,f'{email}:{code}'.encode(),hashlib.sha256).hexdigest()
def send_password_reset_email(email,code):
    host=os.getenv('HIREX_SMTP_HOST'); sender=os.getenv('HIREX_SMTP_FROM'); username=os.getenv('HIREX_SMTP_USER'); password=os.getenv('HIREX_SMTP_PASSWORD')
    if not host or not sender or not username or not password:
        if dev_email_delivery_allowed():
            print(f'[HireX DEV AUTH] Password reset for {email}: {code}')
            return {'delivered':False,'dev_code':code}
        raise HTTPException(503,'Email OTP is not configured. Contact the HireX administrator.')
    port=int(os.getenv('HIREX_SMTP_PORT','587')); message=EmailMessage(); message['Subject']='Your HireX password reset code'; message['From']=sender; message['To']=email
    message.set_content(f'Your HireX verification code is {code}. It expires in 10 minutes. If you did not request this code, you can ignore this email.')
    context=ssl.create_default_context()
    if os.getenv('HIREX_SMTP_SSL','').lower()=='true':
        with smtplib.SMTP_SSL(host,port,context=context,timeout=12) as smtp: smtp.login(username,password); smtp.send_message(message)
    else:
        with smtplib.SMTP(host,port,timeout=12) as smtp:
            if os.getenv('HIREX_SMTP_STARTTLS','true').lower()=='true': smtp.starttls(context=context)
            smtp.login(username,password); smtp.send_message(message)
    return {'delivered':True,'dev_code':None}

def smtp_configured():
    return all(os.getenv(key) for key in ('HIREX_SMTP_HOST','HIREX_SMTP_FROM','HIREX_SMTP_USER','HIREX_SMTP_PASSWORD'))

def dev_email_delivery_allowed():
    enabled=os.getenv('HIREX_DEV_AUTH_CODES','').strip().lower() in {'1','true','yes'}
    return enabled and os.getenv('HIREX_ENV','development').strip().lower()!='production'

def deliver_auth_code(email,code,subject,body):
    if smtp_configured():
        send_auth_email(email,code,subject,body)
        return {'delivered':True,'dev_code':None}
    if not dev_email_delivery_allowed():
        raise HTTPException(503,'Email delivery is not configured. Contact the HireX administrator.')
    print(f'[HireX DEV AUTH] {subject} for {email}: {code}')
    return {'delivered':False,'dev_code':code}

def email_verification_hash(email,code):
    secret=os.getenv('HIREX_SECRET','').encode()
    return hmac.new(secret,f'verify:{email}:{code}'.encode(),hashlib.sha256).hexdigest()

def create_email_verification(db,email):
    code=f'{secrets.randbelow(1000000):06d}'
    db.query(EmailVerificationCode).filter_by(email=email).delete(synchronize_session=False)
    db.add(EmailVerificationCode(email=email,code_hash=email_verification_hash(email,code),expires_at=datetime.utcnow()+timedelta(minutes=10),attempts=0))
    db.commit()
    return code

def send_auth_email(email,code,subject,body_template):
    if not smtp_configured(): raise RuntimeError('SMTP is not configured.')
    host=os.environ['HIREX_SMTP_HOST']; sender=os.environ['HIREX_SMTP_FROM']; username=os.environ['HIREX_SMTP_USER']; password=os.environ['HIREX_SMTP_PASSWORD']
    port=int(os.getenv('HIREX_SMTP_PORT','587')); message=EmailMessage(); message['Subject']=subject; message['From']=sender; message['To']=email
    message.set_content(body_template.format(code=code))
    context=ssl.create_default_context()
    if os.getenv('HIREX_SMTP_SSL','').lower()=='true':
        with smtplib.SMTP_SSL(host,port,context=context,timeout=12) as smtp: smtp.login(username,password); smtp.send_message(message)
    else:
        with smtplib.SMTP(host,port,timeout=12) as smtp:
            if os.getenv('HIREX_SMTP_STARTTLS','true').lower()=='true': smtp.starttls(context=context)
            smtp.login(username,password); smtp.send_message(message)

GOOGLE_AUTHORIZATION_ENDPOINT='https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN_ENDPOINT='https://oauth2.googleapis.com/token'
GOOGLE_JWKS_ENDPOINT='https://www.googleapis.com/oauth2/v3/certs'
GOOGLE_ISSUERS=('https://accounts.google.com','accounts.google.com')
_google_jwks_cache={'keys':None,'expires_at':0}

def google_oauth_config():
    config={key:os.getenv(key) for key in ('HIREX_GOOGLE_CLIENT_ID','HIREX_GOOGLE_CLIENT_SECRET','HIREX_GOOGLE_REDIRECT_URI')}
    if not all(config.values()): raise HTTPException(503,'Google sign-in is not configured. Contact the HireX administrator.')
    return config

def google_frontend_url():
    frontend=os.getenv('HIREX_FRONTEND_URL','http://localhost:5173').rstrip('/')
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::\d+)?|http://(?:localhost|127\.0\.0\.1)(?::\d+)?',frontend):
        raise HTTPException(503,'The HireX frontend URL is not configured safely.')
    return frontend

GOOGLE_CALLBACK_PATH='/api/auth/google/callback'
def _google_error_redirect(request,status):
    """Google sends the browser itself to the callback, so a failure there returns to the sign-in page.
    Only the status code travels in the address; the page has its own wording for each one."""
    if request.url.path!=GOOGLE_CALLBACK_PATH or 'text/html' not in request.headers.get('accept',''): return None
    try: return RedirectResponse(google_frontend_url()+f'/#google_error={status}',status_code=303)
    except HTTPException: return None

@app.exception_handler(HTTPException)
async def http_error(request:Request,exc:HTTPException):
    return _google_error_redirect(request,exc.status_code) or await http_exception_handler(request,exc)

@app.exception_handler(RequestValidationError)
async def validation_error(request:Request,exc:RequestValidationError):
    return _google_error_redirect(request,400) or await request_validation_exception_handler(request,exc)

def oauth_digest(value):
    return hmac.new(os.getenv('HIREX_SECRET','').encode(),value.encode(),hashlib.sha256).hexdigest()

def _google_exchange_code(code,redirect_uri,verifier):
    config=google_oauth_config()
    body=urlencode({'code':code,'client_id':config['HIREX_GOOGLE_CLIENT_ID'],'client_secret':config['HIREX_GOOGLE_CLIENT_SECRET'],'redirect_uri':redirect_uri,'grant_type':'authorization_code','code_verifier':verifier}).encode()
    request=UrlRequest(GOOGLE_TOKEN_ENDPOINT,data=body,headers={'Content-Type':'application/x-www-form-urlencoded'},method='POST')
    with urlopen(request,timeout=12) as response: return json.loads(response.read())

def _google_jwks():
    import time as _time
    if _google_jwks_cache['keys'] and _google_jwks_cache['expires_at']>_time.time(): return _google_jwks_cache['keys']
    with urlopen(GOOGLE_JWKS_ENDPOINT,timeout=12) as response: data=json.loads(response.read())
    keys=data.get('keys')
    if not isinstance(keys,list) or not keys: raise ValueError('Google signing keys are unavailable.')
    _google_jwks_cache.update(keys=keys,expires_at=_time.time()+3600)
    return keys

def _google_verify_identity(id_token,expected_nonce,client_id):
    header=jwt.get_unverified_header(id_token)
    if header.get('alg')!='RS256' or not header.get('kid'): raise ValueError('Unsupported Google token signing key.')
    key=next((item for item in _google_jwks() if item.get('kid')==header['kid'] and item.get('kty')=='RSA' and item.get('use','sig')=='sig' and item.get('alg','RS256')=='RS256' and ('key_ops' not in item or 'verify' in item['key_ops'])),None)
    if key is None: raise ValueError('Google signing key was not found.')
    claims=jwt.decode(id_token,key,algorithms=['RS256'],audience=client_id,issuer=list(GOOGLE_ISSUERS),options={'require_exp':True,'require_iat':True,'require_sub':True,'require_aud':True,'require_iss':True})
    if isinstance(claims.get('aud'),list) and len(claims['aud'])>1 and claims.get('azp')!=client_id: raise ValueError('Google authorized-party claim is invalid.')
    if not isinstance(claims.get('sub'),str) or not claims['sub'] or not isinstance(claims.get('email'),str): raise ValueError('Google account claims are incomplete.')
    if claims.get('email_verified') is not True: raise ValueError('Google email is not verified.')
    if not hmac.compare_digest(str(claims.get('nonce','')),expected_nonce): raise ValueError('Google nonce validation failed.')
    try: email=str(Login(email=claims['email'],password='oauth-claim-validation').email).strip().casefold()
    except Exception as exc: raise ValueError('Google email claim is invalid.') from exc
    return {'sub':claims['sub'],'email':email}

@app.get('/api/auth/google/start', dependencies=[Depends(auth_rate_limit('google-start',ip_limit=20,window_seconds=900))])
def google_start(db:Session=Depends(get_db)):
    config=google_oauth_config(); google_frontend_url(); state=secrets.token_urlsafe(32); nonce=secrets.token_urlsafe(32); verifier=secrets.token_urlsafe(48)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    db.query(OAuthLoginState).filter(OAuthLoginState.expires_at<datetime.utcnow()-timedelta(minutes=10)).delete(synchronize_session=False)
    db.add(OAuthLoginState(state_hash=oauth_digest(state),nonce=nonce,pkce_verifier=verifier,expires_at=datetime.utcnow()+timedelta(minutes=10)))
    db.commit()
    params={'client_id':config['HIREX_GOOGLE_CLIENT_ID'],'redirect_uri':config['HIREX_GOOGLE_REDIRECT_URI'],'response_type':'code','scope':'openid email profile','state':state,'nonce':nonce,'code_challenge':challenge,'code_challenge_method':'S256','prompt':'select_account'}
    from fastapi.responses import RedirectResponse
    response=RedirectResponse(GOOGLE_AUTHORIZATION_ENDPOINT+'?'+urlencode(params),status_code=302)
    response.set_cookie('hirex_oauth_state',state,max_age=600,path='/api/auth/google/callback',secure=config['HIREX_GOOGLE_REDIRECT_URI'].lower().startswith('https://'),httponly=True,samesite='lax')
    return response

@app.get('/api/auth/google/callback')
def google_callback(request:Request,code:str=Query(min_length=1,max_length=2048),state:str=Query(min_length=20,max_length=256),db:Session=Depends(get_db)):
    config=google_oauth_config(); frontend=google_frontend_url(); row=db.query(OAuthLoginState).filter_by(state_hash=oauth_digest(state)).first(); now=datetime.utcnow()
    cookie_state=request.cookies.get('hirex_oauth_state','')
    if not hmac.compare_digest(cookie_state,state) or not row or row.used_at or row.expires_at<=now: raise HTTPException(400,'Google sign-in could not be validated. Start again.')
    nonce=row.nonce; verifier=row.pkce_verifier; row.used_at=now; db.commit()
    try:
        tokens=_google_exchange_code(code,config['HIREX_GOOGLE_REDIRECT_URI'],verifier)
        claims=_google_verify_identity(tokens['id_token'],nonce,config['HIREX_GOOGLE_CLIENT_ID'])
    except Exception:
        raise HTTPException(401,'Google sign-in could not be verified. Start again.')
    user=db.query(User).filter_by(google_sub=claims['sub']).first()
    if user and user.email.casefold()!=claims['email']:
        raise HTTPException(403,'This Google identity is linked to a different HireX email.')
    if user and not user.email_verified:
        raise HTTPException(403,'Verify your HireX email before signing in.')
    if not user:
        user=db.query(User).filter(func.lower(User.email)==claims['email']).first()
        if not user:
            raise HTTPException(403,'Create and verify a HireX account before linking Google sign-in.')
        if not user.email_verified:
            raise HTTPException(403,'Verify your HireX email before linking Google sign-in.')
        if user.google_sub and user.google_sub!=claims['sub']:
            raise HTTPException(409,'A different Google account is already linked to this HireX account.')
        user.google_sub=claims['sub']; db.commit()
    handoff=secrets.token_urlsafe(32); row.login_code_hash=oauth_digest(handoff); row.login_code_expires_at=datetime.utcnow()+timedelta(minutes=2); row.user_id=user.id; db.commit()
    from fastapi.responses import RedirectResponse
    response=RedirectResponse(frontend+'/#google_code='+quote(handoff,safe=''),status_code=303)
    response.delete_cookie('hirex_oauth_state',path='/api/auth/google/callback',secure=config['HIREX_GOOGLE_REDIRECT_URI'].lower().startswith('https://'),httponly=True,samesite='lax')
    return response

@app.post('/api/auth/google/exchange', dependencies=[Depends(auth_rate_limit('google-exchange',ip_limit=10,window_seconds=900))])
def google_exchange(data:GoogleCodeExchange,db:Session=Depends(get_db)):
    row=db.query(OAuthLoginState).filter_by(login_code_hash=oauth_digest(data.code)).first(); now=datetime.utcnow()
    if not row or not row.login_code_expires_at or row.login_code_expires_at<=now:
        raise HTTPException(400,'Google sign-in code is invalid or expired.')
    user=db.get(User,row.user_id) if row.user_id else None
    row.login_code_hash=None; row.login_code_expires_at=None; row.user_id=None; db.commit()
    if not user or not user.email_verified: raise HTTPException(400,'Google sign-in code is invalid or expired.')
    if is_suspended(user): raise HTTPException(403,SUSPENDED_MESSAGE)
    return {'access_token':token_for(user),'token_type':'bearer','user':user_json(user,include_private=True)}

@app.post('/api/auth/password-reset/request', dependencies=[Depends(auth_rate_limit('password-reset-request',ip_limit=10,window_seconds=3600,account_limit=5))])
def request_password_reset(data:PasswordResetRequest,db:Session=Depends(get_db)):
    email=str(data.email).strip().casefold()
    recent=db.query(PasswordResetCode).filter(PasswordResetCode.email==email,PasswordResetCode.created_at>datetime.utcnow()-timedelta(seconds=60)).first()
    if recent: return {'message':'If an account uses that email, a verification code has been sent.'}
    user=db.query(User).filter(func.lower(User.email)==email).first()
    delivery=None
    if user:
        code=f'{secrets.randbelow(1000000):06d}'
        db.query(PasswordResetCode).filter_by(email=email).delete(synchronize_session=False)
        record=PasswordResetCode(email=email,code_hash=password_reset_hash(email,code),expires_at=datetime.utcnow()+timedelta(minutes=10),attempts=0)
        db.add(record); db.commit()
        try:
            delivery=send_password_reset_email(email,code)
        except HTTPException:
            db.delete(record); db.commit(); raise
        except Exception:
            db.delete(record); db.commit()
            return {'message':'If an account uses that email and mail is available, a verification code will be sent.'}
    if delivery and not delivery.get('delivered'):
        return {'message':'Email delivery is not configured in local development. Use the verification code shown below.','dev_code':delivery.get('dev_code')}
    return {'message':'If an account uses that email and mail is available, a verification code will be sent.'}

@app.post('/api/auth/password-reset/confirm', dependencies=[Depends(auth_rate_limit('password-reset-confirm',ip_limit=20,window_seconds=900,account_limit=8))])
def confirm_password_reset(data:PasswordResetConfirm,db:Session=Depends(get_db)):
    email=str(data.email).strip().casefold()
    if data.new_password!=data.confirm_password: raise HTTPException(422,'New password and confirmation do not match.')
    check_new_password(data.new_password)
    record=db.query(PasswordResetCode).filter_by(email=email).first()
    if not record or record.expires_at<datetime.utcnow() or record.attempts>=5:
        if record: db.delete(record); db.commit()
        raise HTTPException(400,'The code is invalid or expired. Request a new code.')
    if not hmac.compare_digest(record.code_hash,password_reset_hash(email,data.otp)):
        record.attempts+=1; db.commit()
        raise HTTPException(400,'The code is invalid or expired. Request a new code.')
    user=db.query(User).filter(func.lower(User.email)==email).first()
    if not user: db.delete(record); db.commit(); raise HTTPException(400,'The code is invalid or expired. Request a new code.')
    user.password_hash=hash_password(data.new_password); user.token_version=int(user.token_version or 0)+1; db.delete(record); db.commit()
    return {'message':'Password updated successfully. You can now sign in with your new password.'}
PROFILE_DIR=UPLOADS/'profile'; PROFILE_DIR.mkdir(exist_ok=True)
PROFILE_TYPES={'.jpg':('image/jpeg',b'\xff\xd8\xff'),'.jpeg':('image/jpeg',b'\xff\xd8\xff'),'.png':('image/png',b'\x89PNG\r\n\x1a\n')}
@app.post('/api/profile/photo')
def upload_profile_photo(file:UploadFile=File(...),db:Session=Depends(get_db),u:User=Depends(current_user)):
    ext=Path(file.filename or '').suffix.lower(); spec=PROFILE_TYPES.get(ext)
    if not spec or file.content_type!=spec[0]: raise HTTPException(400,'Choose a JPG, JPEG, or PNG image.')
    data=file.file.read(3*1024*1024+1)
    if len(data)>3*1024*1024: raise HTTPException(413,'Profile images must be 3 MB or smaller.')
    if not data.startswith(spec[1]): raise HTTPException(400,'The image content does not match its file type.')
    filename=f'{u.id}_{uuid4().hex}{ext}'; destination=PROFILE_DIR/filename; destination.write_bytes(data)
    if u.profile_photo:
        old=Path(u.profile_photo)
        if old.parent.resolve()==PROFILE_DIR.resolve(): old.unlink(missing_ok=True)
    u.profile_photo=str(destination); db.commit(); return user_json(u,include_private=True)
@app.get('/api/profile/photo')
def get_profile_photo(u:User=Depends(current_user)):
    if not u.profile_photo or not Path(u.profile_photo).is_file(): raise HTTPException(404,'No profile photo is available.')
    path=Path(u.profile_photo); ext=path.suffix.lower()
    if path.parent.resolve()!=PROFILE_DIR.resolve() or ext not in PROFILE_TYPES: raise HTTPException(404,'No profile photo is available.')
    return FileResponse(path,media_type=PROFILE_TYPES[ext][0],headers={'Cache-Control':'private, no-store'})
@app.delete('/api/profile/photo')
def delete_profile_photo(db:Session=Depends(get_db),u:User=Depends(current_user)):
    if u.profile_photo:
        path=Path(u.profile_photo)
        if path.parent.resolve()==PROFILE_DIR.resolve(): path.unlink(missing_ok=True)
        u.profile_photo=None; db.commit()
    return user_json(u,include_private=True)
@app.get('/api/jobs')
def jobs(include_closed:bool=False,db:Session=Depends(get_db),u:User=Depends(current_user)):
    """Open roles for everyone; recruiters may add include_closed=true to also see closed roles."""
    query=db.query(Job)
    if not (include_closed and u.role=='admin'): query=query.filter_by(active=True)
    return [job_json(j) for j in query.order_by(Job.created_at.desc()).all()]
JOB_TITLE_MAX=160; JOB_SKILL_MAX=80
def _clean_skills(values,exclude=()):
    """Trim skills, drop blanks and case-insensitive repeats (and any already listed in exclude)."""
    seen={skill.casefold() for skill in exclude}; cleaned=[]
    for value in values or []:
        skill=' '.join(str(value).split())
        if not skill or skill.casefold() in seen: continue
        if len(skill)>JOB_SKILL_MAX: raise HTTPException(422,f'Each skill must be {JOB_SKILL_MAX} characters or fewer.')
        seen.add(skill.casefold()); cleaned.append(skill)
    return cleaned
def _clean_job(data,db,existing=None,blank_status=422):
    """Validated job values shared by create and update; refuses blank fields and duplicate active titles."""
    title=' '.join(data.title.split()); description=data.description.strip()
    if not title: raise HTTPException(blank_status,'Job title is required.')
    if len(title)>JOB_TITLE_MAX: raise HTTPException(422,f'Job title must be {JOB_TITLE_MAX} characters or fewer.')
    if not description: raise HTTPException(blank_status,'Job description is required.')
    required=_clean_skills(data.required_skills)
    if not required: raise HTTPException(blank_status,'At least one required skill is required.')
    optional=_clean_skills(data.optional_skills,exclude=required)
    unchanged=existing is not None and existing.active and (existing.title or '').strip().lower()==title.lower()
    if data.active and not unchanged:
        clash=db.query(Job).filter(Job.active.is_(True),func.lower(Job.title)==title.lower())
        if existing is not None: clash=clash.filter(Job.id!=existing.id)
        if clash.first(): raise HTTPException(409,'An active job role with this title already exists.')
    return {'title':title,'description':description,'minimum_score':data.minimum_score,'required_skills':'\n'.join(required),'optional_skills':'\n'.join(optional),'active':data.active}
@app.post('/api/jobs')
def create_job(data:JobInput,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    j=Job(**_clean_job(data,db,blank_status=400),created_by=u.id); db.add(j); db.commit(); db.refresh(j); return job_json(j)
@app.get('/api/jobs/{jid}')
def get_job(jid:int,db:Session=Depends(get_db),u:User=Depends(current_user)):
    j=db.get(Job,jid)
    if not j or (u.role!='admin' and not j.active): raise HTTPException(404,'Job not found')
    return job_json(j)
@app.put('/api/jobs/{jid}')
def update_job(jid:int,data:JobInput,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    j=db.get(Job,jid)
    if not j: raise HTTPException(404,'Job not found')
    for k,v in _clean_job(data,db,existing=j).items(): setattr(j,k,v)
    db.commit(); db.refresh(j); return job_json(j)
@app.delete('/api/jobs/{jid}')
def delete_job(jid:int,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    j=db.get(Job,jid)
    if not j: raise HTTPException(404,'Job not found')
    j.active=False; db.commit(); return {'ok':True}
def _application_details(data):
    """Trimmed optional application details; blank answers are stored as empty (NULL)."""
    if data is None: return {}
    values={key:(value.strip() or None) if isinstance(value,str) else value for key,value in data.model_dump().items()}
    phone=values.get('phone')
    if phone:
        try: values['phone']=clean_phone(phone)
        except ValueError: raise HTTPException(422,PHONE_MESSAGE)
    url=values.get('portfolio_url')
    if url:
        parts=urlsplit(url)
        if parts.scheme not in ('http','https') or not parts.hostname or parts.username or parts.password:
            raise HTTPException(422,'Enter a portfolio link that starts with http:// or https://.')
    return values
@app.post('/api/applications')
def apply(job_id:int,data:ApplicationDetailsInput|None=None,db:Session=Depends(get_db),u:User=Depends(current_user)):
    if u.role!='student': raise HTTPException(403,'Candidate access required')
    job=db.get(Job,job_id)
    if not job or not job.active: raise HTTPException(404,'Job not found')
    if db.query(Application).filter_by(student_id=u.id,job_id=job_id).first(): raise HTTPException(409,'You have already applied for this job.')
    a=Application(student_id=u.id,job_id=job_id,**_application_details(data)); db.add(a)
    notify(db,job.created_by,'New application',f'{u.name} applied for {job.title}.','applications')
    db.commit(); db.refresh(a); return {'id':a.id,'message':'Application submitted. Upload a resume to begin screening.'}
def owned(a,u):
    if not a: raise HTTPException(404,'Application not found')
    if u.role!='admin' and a.student_id!=u.id: raise HTTPException(403,'You can only access your own application.')
def ensure_open(a):
    if a.decision in CLOSED_DECISIONS: raise HTTPException(409,f'This application is closed ({DECISION_LABELS[a.decision]}).')
def _admin_application(db,aid):
    a=db.get(Application,aid)
    if not a: raise HTTPException(404,'Application not found')
    return a
@app.post('/api/applications/{aid}/decision')
def decide_application(aid:int,data:DecisionInput,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    a=_admin_application(db,aid); ensure_open(a)
    if a.decision==data.decision: return app_json(a)
    now=datetime.utcnow(); a.decision=data.decision; a.decision_at=now; a.decided_by=u.id
    if data.decision=='rejected':
        # A rejected candidate should not be able to join interviews that have not started yet.
        db.query(InterviewSession).filter_by(application_id=a.id,status='scheduled').update({InterviewSession.status:'cancelled'},synchronize_session=False)
        if a.hr_interview and a.hr_interview.cancelled_at is None: a.hr_interview.cancelled_at=now; a.hr_interview.updated_at=now
    notify(db,a.student_id,'Application update',f'Your application for {a.job.title} is now marked “{DECISION_LABELS[data.decision]}”.','applications')
    db.commit(); db.refresh(a); return app_json(a)
def _as_utc(value): return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
def _google_meet_url(value):
    url=value.strip(); parts=urlsplit(url)
    if parts.scheme!='https' or (parts.hostname or '').lower()!='meet.google.com' or parts.port or parts.username or parts.password or len(parts.path.strip('/'))<3:
        raise HTTPException(422,'Enter a Google Meet link that starts with https://meet.google.com/.')
    return url
@app.put('/api/applications/{aid}/hr-interview')
def schedule_hr_interview(aid:int,data:HRInterviewInput,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    a=_admin_application(db,aid); ensure_open(a)
    url=_google_meet_url(data.meeting_url); starts=_as_utc(data.starts_at); ends=_as_utc(data.ends_at); now=datetime.utcnow()
    if starts<=now: raise HTTPException(422,'Choose a start time in the future.')
    if starts>now+timedelta(days=365): raise HTTPException(422,'Choose a start time within the next year.')
    if ends<=starts: raise HTTPException(422,'The end time must be after the start time.')
    if ends-starts>timedelta(hours=8): raise HTTPException(422,'An HR interview can last at most 8 hours.')
    row=a.hr_interview; is_new=row is None or row.cancelled_at is not None
    if row is None:
        row=HRInterview(application_id=a.id,candidate_id=a.student_id,created_by=u.id,starts_at=starts,ends_at=ends,meeting_url=url,note=data.note.strip(),created_at=now,updated_at=now); db.add(row)
    else:
        row.starts_at=starts; row.ends_at=ends; row.meeting_url=url; row.note=data.note.strip(); row.cancelled_at=None; row.updated_at=now
    notify(db,a.student_id,'HR interview invitation' if is_new else 'HR interview updated',f'{a.job.title}: live HR interview on Google Meet. Open your application for the time and meeting link.','applications')
    db.commit(); db.refresh(a); return app_json(a)
@app.delete('/api/applications/{aid}/hr-interview')
def cancel_hr_interview(aid:int,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    a=_admin_application(db,aid); row=a.hr_interview
    if not row or row.cancelled_at is not None: raise HTTPException(404,'There is no active HR interview to cancel.')
    now=datetime.utcnow(); row.cancelled_at=now; row.updated_at=now
    notify(db,a.student_id,'HR interview cancelled',f'The live HR interview for {a.job.title} has been cancelled.','applications')
    db.commit(); db.refresh(a); return app_json(a)
@app.get('/api/applications/my')
def my_apps(db:Session=Depends(get_db),u:User=Depends(current_user)):
    q=db.query(Application)
    if u.role!='admin': q=q.filter_by(student_id=u.id)
    return [app_json(a) for a in q.order_by(Application.created_at.desc()).all()]
@app.get('/api/applications/{aid}')
def application(aid:int,db:Session=Depends(get_db),u:User=Depends(current_user)):
    a=db.get(Application,aid); owned(a,u); return app_json(a)
@app.post('/api/resumes/upload')
def upload(application_id:int=Form(...),file:UploadFile=File(...),db:Session=Depends(get_db),u:User=Depends(current_user)):
    a=db.get(Application,application_id); owned(a,u); ensure_open(a)
    if a.student_id!=u.id and u.role!='admin': raise HTTPException(403,'You can only upload to your application.')
    ext=Path(file.filename or '').suffix.lower()
    if ext not in ['.pdf','.docx'] or file.content_type not in ['application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/octet-stream']: raise HTTPException(400,'Please upload a PDF or DOCX resume.')
    data=file.file.read(8*1024*1024+1)
    if len(data)>8*1024*1024: raise HTTPException(413,'Resume must be smaller than 8 MB.')
    if not data: raise HTTPException(400,'Unable to read this resume. Please upload a valid PDF or DOCX file.')
    safe=f'{u.id}_{application_id}_{datetime.utcnow().timestamp():.0f}{ext}'; path=UPLOADS/safe; path.write_bytes(data)
    try:
        text=extract_document_text(data,ext)
        if len(text.strip())<30: raise ValueError('empty')
    except Exception:
        path.unlink(missing_ok=True); raise HTTPException(400,'Unable to read this resume. Please upload a valid PDF or DOCX file.')
    old=db.query(Resume).filter_by(application_id=application_id).first()
    if old: Path(old.file_path).unlink(missing_ok=True); db.delete(old); db.flush()
    res=Resume(student_id=a.student_id,application_id=application_id,filename=Path(file.filename).name,file_path=str(path),extracted_text=text); db.add(res); a.status='Resume uploaded'; db.commit(); return {'filename':res.filename,'characters':len(text),'status':'Resume processed'}
@app.post('/api/ats/analyze/{aid}')
def screen(aid:int,db:Session=Depends(get_db),u:User=Depends(current_user)):
    a=db.get(Application,aid); owned(a,u); ensure_open(a)
    if not a.resume: raise HTTPException(400,'Upload a resume before starting analysis.')
    j=db.get(Job,a.job_id); total,detail=analyze(a.resume.extracted_text,j)
    detail['job_context']={**detail.get('job_context',{}),**_job_criteria_snapshot(j),'criteria_hash':_job_criteria_hash(j)}
    detail['resume_fingerprint']=_resume_fingerprint(a)
    result=db.query(ATSResult).filter_by(application_id=aid).first()
    if result: result.overall_score=total; result.details=json.dumps(detail); result.qualification_status=detail['qualification_status']; result.created_at=datetime.utcnow()
    else: result=ATSResult(application_id=aid,overall_score=total,details=json.dumps(detail),qualification_status=detail['qualification_status']); db.add(result)
    a.status=detail['qualification_status'].title().replace(' ',' '); a.current_stage='Aptitude Assessment' if detail['qualification_status']=='QUALIFIED' else 'ATS Screening'; db.commit(); return {'application_id':aid,'score':total,**detail,'is_stale':False}
@app.get('/api/ats/{aid}')
def get_result(aid:int,db:Session=Depends(get_db),u:User=Depends(current_user)):
    a=db.get(Application,aid); owned(a,u)
    if not a.result: raise HTTPException(404,'Analysis is not available yet.')
    return {'application_id':aid,'score':a.result.overall_score,**_analysis_details(a)}
@app.get('/api/student-tools/readiness')
def placement_readiness(db:Session=Depends(get_db),u:User=Depends(current_user)):
    """The student's own readiness indicator from results already in HireX. Not available to recruiters."""
    if u.role!='student': raise HTTPException(403,'Placement readiness is shown to students for their own results.')
    def decoded(value,default):
        try: return json.loads(value) if value else default
        except (TypeError,ValueError): return default
    current=[]
    for a in db.query(Application).filter_by(student_id=u.id).all():
        if not a.result: continue
        details=_analysis_details(a)
        if not details['is_stale']: current.append((a,details))
    latest=max(current,key=lambda item:item[0].result.created_at,default=None)
    attempts=(db.query(AssessmentAttempt).filter(AssessmentAttempt.user_id==u.id,AssessmentAttempt.status=='submitted')
              .order_by(AssessmentAttempt.submitted_at.desc()).limit(20).all())
    weak=[]
    for attempt in attempts:
        for topic in (decoded(attempt.result_json,{}) or {}).get('weak_topics') or []:
            if isinstance(topic,str) and topic not in weak: weak.append(topic)
    interview_scores=[]
    sessions=(db.query(InterviewSession).filter_by(candidate_id=u.id,status='completed')
              .order_by(InterviewSession.completed_at.desc()).limit(20).all())
    for session in sessions:
        scores=[evaluation['score'] for turn in db.query(InterviewTurn).filter_by(session_id=session.id).all()
                if isinstance((evaluation:=decoded(turn.evaluation_json,{}) or {}).get('score'),(int,float))]
        if scores: interview_scores.append(sum(scores)/len(scores))
    practice=(db.query(PracticeInterview).filter_by(user_id=u.id,status='completed')
              .order_by(PracticeInterview.completed_at.desc()).limit(20).all())
    interview_scores.extend(score for row in practice if isinstance(score:=(decoded(row.summary_json,{}) or {}).get('overall_score'),(int,float)))
    return compute_readiness(resume_score=latest[0].result.overall_score if latest else None,
                             resume_job_title=latest[0].job.title if latest else None,
                             missing_skills=((latest[1].get('missing_skills') or {}).get('critical') or []) if latest else [],
                             assessment_percentages=[attempt.percentage for attempt in attempts if attempt.percentage is not None],
                             weak_topics=weak,interview_scores=interview_scores)
def like_term(text):
    """A case-folded LIKE pattern for a 'contains' search; % _ and \\ in the text match literally (use escape='\\')."""
    cleaned=text.strip().lower().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
    return f'%{cleaned}%'
def admin_application_query(db,department=None,register_number=None,search=None,job_id=None,status=None,min_score=None,max_score=None,date_from=None,date_to=None):
    q=db.query(Application).join(User,Application.student_id==User.id).join(Job,Application.job_id==Job.id).outerjoin(ATSResult,ATSResult.application_id==Application.id)
    if department: q=q.filter(func.lower(User.department)==department.lower())
    if register_number: q=q.filter(func.lower(User.register_number).contains(register_number.lower(),autoescape=True))
    if search:
        term=like_term(search)
        q=q.filter(or_(func.lower(User.name).like(term,escape='\\'),func.lower(User.email).like(term,escape='\\'),func.lower(func.coalesce(User.register_number,'')).like(term,escape='\\'),func.lower(func.coalesce(User.department,'')).like(term,escape='\\'),func.lower(Job.title).like(term,escape='\\')))
    if job_id is not None: q=q.filter(Application.job_id==job_id)
    if status:
        if status.lower()=='pending': q=q.filter(ATSResult.id.is_(None))
        else: q=q.filter(func.lower(ATSResult.qualification_status)==status.lower())
    if min_score is not None: q=q.filter(ATSResult.overall_score>=min_score)
    if max_score is not None: q=q.filter(ATSResult.overall_score<=max_score)
    event_date=func.coalesce(ATSResult.created_at,Application.created_at)
    if date_from: q=q.filter(event_date>=datetime.combine(date_from,time.min))
    if date_to: q=q.filter(event_date<datetime.combine(date_to+timedelta(days=1),time.min))
    return q

@app.get('/api/admin/candidates')
def candidates(db:Session=Depends(get_db),u:User=Depends(require_admin),department:str|None=None,register_number:str|None=None,search:str|None=None,job_id:int|None=None,status:str|None=None,min_score:float|None=Query(default=None,ge=0,le=100),max_score:float|None=Query(default=None,ge=0,le=100),date_from:date|None=None,date_to:date|None=None,limit:int=Query(default=25,ge=1,le=100),offset:int=Query(default=0,ge=0)):
    q=db.query(User,func.max(Application.id).label('latest_aid')).outerjoin(Application,Application.student_id==User.id).outerjoin(Job,Job.id==Application.job_id).outerjoin(ATSResult,ATSResult.application_id==Application.id).filter(User.role=='student')
    if department: q=q.filter(func.lower(User.department)==department.lower())
    if register_number: q=q.filter(func.lower(User.register_number).contains(register_number.lower(),autoescape=True))
    if search:
        term=like_term(search); q=q.filter(or_(func.lower(User.name).like(term,escape='\\'),func.lower(User.email).like(term,escape='\\'),func.lower(func.coalesce(User.register_number,'')).like(term,escape='\\'),func.lower(func.coalesce(User.department,'')).like(term,escape='\\'),func.lower(func.coalesce(Job.title,'')).like(term,escape='\\')))
    if job_id is not None: q=q.filter(Application.job_id==job_id)
    if status:
        if status.lower()=='pending': q=q.filter(ATSResult.id.is_(None))
        else: q=q.filter(func.lower(ATSResult.qualification_status)==status.lower())
    if min_score is not None: q=q.filter(ATSResult.overall_score>=min_score)
    if max_score is not None: q=q.filter(ATSResult.overall_score<=max_score)
    event_date=func.coalesce(ATSResult.created_at,Application.created_at)
    if date_from: q=q.filter(event_date>=datetime.combine(date_from,time.min))
    if date_to: q=q.filter(event_date<datetime.combine(date_to+timedelta(days=1),time.min))
    matched_users=q.with_entities(User.id.label('student_id'),User.name.label('student_name'),func.max(Application.created_at).label('latest_activity')).group_by(User.id,User.name).subquery()
    total=db.query(func.count()).select_from(matched_users).scalar() or 0
    page_ids=[row[0] for row in db.query(matched_users.c.student_id).order_by(matched_users.c.latest_activity.desc().nullslast(),matched_users.c.student_name.asc()).offset(offset).limit(limit).all()]
    rows_by_id={person.id:(person,latest_aid) for person,latest_aid in q.filter(User.id.in_(page_ids)).group_by(User.id).all()} if page_ids else {}
    rows=[rows_by_id[student_id] for student_id in page_ids if student_id in rows_by_id]
    result=[]
    for person,latest_aid in rows:
        selected_aid=latest_aid
        if not any([job_id is not None,status,min_score is not None,max_score is not None,date_from,date_to]):
            latest_screening=db.query(Application.id).join(ATSResult,ATSResult.application_id==Application.id).filter(Application.student_id==person.id).order_by(ATSResult.created_at.desc()).first()
            if latest_screening: selected_aid=latest_screening[0]
        app_row=db.get(Application,selected_aid) if selected_aid else None
        if app_row:
            item=app_json(app_row)
        else:
            item={'student_id':person.id,'student_name':person.name,'student_email':person.email,'department':person.department,'register_number':person.register_number,'job_id':None,'job_title':'No application yet','status':'Registered','current_stage':'Not started','created_at':_utc_iso(person.created_at),'score':None,'qualification_status':'Pending','has_resume':False,'assessment_at':None}
        item.update({'photo_url':f'/api/admin/candidates/{person.id}/photo?v={Path(person.profile_photo).name}' if person.profile_photo else None,'applications_count':db.query(Application).filter_by(student_id=person.id).count(),'account_status':'suspended' if is_suspended(person) else 'active'}); result.append(item)
    return {'items':result,'total':total,'limit':limit,'offset':offset}

@app.get('/api/admin/candidates/{student_id}')
def candidate_detail(student_id:int,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    person=db.get(User,student_id)
    if not person or person.role!='student': raise HTTPException(404,'Candidate not found.')
    applications=db.query(Application).outerjoin(ATSResult,ATSResult.application_id==Application.id).filter(Application.student_id==student_id).order_by(ATSResult.created_at.desc().nullslast(),Application.created_at.desc()).all()
    results=[]
    for app_row in applications:
        item=app_json(app_row)
        if app_row.result:
            item['analysis']={'application_id':app_row.id,'score':app_row.result.overall_score,**_analysis_details(app_row)}
        results.append(item)
    profile_data=user_json(person); profile_data['photo_url']=f'/api/admin/candidates/{person.id}/photo?v={Path(person.profile_photo).name}' if person.profile_photo else None
    profile_data.update(_account_json(person))
    return {'profile':profile_data,'applications':results}
@app.get('/api/admin/candidates/{student_id}/photo')
def admin_candidate_photo(student_id:int,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    person=db.get(User,student_id)
    if not person or person.role!='student': raise HTTPException(404,'Candidate not found.')
    if not person.profile_photo or not Path(person.profile_photo).is_file(): raise HTTPException(404,'No profile photo is available.')
    path=Path(person.profile_photo); ext=path.suffix.lower()
    if path.parent.resolve()!=PROFILE_DIR.resolve() or ext not in PROFILE_TYPES: raise HTTPException(404,'No profile photo is available.')
    return FileResponse(path,media_type=PROFILE_TYPES[ext][0],headers={'Cache-Control':'private, no-store'})

# ---------- account suspension (recruiters, student accounts only) ----------
class SuspendInput(BaseModel):
    reason:str=Field(default='',max_length=500)
def _account_json(person):
    suspended=is_suspended(person)
    return {'account_status':'suspended' if suspended else 'active',
            'suspended_at':person.suspended_at.isoformat()+'Z' if suspended else None,
            'suspended_reason':(person.suspended_reason or '') if suspended else ''}
def _student_account(db,student_id):
    person=db.get(User,student_id)
    if not person or person.role!='student': raise HTTPException(404,'Student not found.')
    return person
@app.post('/api/admin/students/{student_id}/suspend')
def suspend_student(student_id:int,data:SuspendInput,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    person=_student_account(db,student_id)
    if is_suspended(person): raise HTTPException(409,'This account is already suspended.')
    person.suspended_at=datetime.utcnow(); person.suspended_by=u.id
    person.suspended_reason=' '.join(data.reason.split())[:500] or None
    person.token_version=int(person.token_version or 0)+1  # signs the student out of every open session
    db.commit()
    return {'student_id':person.id,**_account_json(person)}
@app.post('/api/admin/students/{student_id}/reactivate')
def reactivate_student(student_id:int,db:Session=Depends(get_db),u:User=Depends(require_admin)):
    person=_student_account(db,student_id)
    if not is_suspended(person): raise HTTPException(409,'This account is not suspended.')
    person.suspended_at=None; person.suspended_reason=None; person.suspended_by=None
    db.commit()
    return {'student_id':person.id,**_account_json(person)}

# ---------- candidate ranking (recruiters) ----------
@app.get('/api/admin/ranking')
def candidate_ranking(db:Session=Depends(get_db),u:User=Depends(require_admin),job_id:int|None=None,
                      department:str|None=Query(default=None,max_length=120),batch:str|None=Query(default=None,max_length=40),
                      ats_weight:int=Query(default=25,ge=0,le=100),aptitude_weight:int=Query(default=25,ge=0,le=100),
                      coding_weight:int=Query(default=25,ge=0,le=100),interview_weight:int=Query(default=25,ge=0,le=100),
                      complete_only:bool=False,limit:int=Query(default=100,ge=1,le=500)):
    """Rank students by a weighted average of results HireX already stores. Practice tests and practice interviews are never used."""
    svc=candidate_ranking_service
    weights={'ats':ats_weight,'aptitude':aptitude_weight,'coding':coding_weight,'interview':interview_weight}
    try: shares=svc.normalized_weights(weights)
    except ValueError as exc: raise HTTPException(422,str(exc))
    job=None
    if job_id is not None:
        job=db.get(Job,job_id)
        if not job: raise HTTPException(404,'Job not found.')
    def decoded(value,default):
        try: return json.loads(value) if value else default
        except (TypeError,ValueError): return default
    students=db.query(User).filter(User.role=='student')
    if department and department.strip(): students=students.filter(func.lower(func.trim(User.department))==department.strip().lower())
    if batch and batch.strip(): students=students.filter(func.trim(User.academic_year)==batch.strip())
    if job: students=students.filter(User.id.in_(db.query(Application.student_id).filter(Application.job_id==job.id)))
    people=students.all(); ids=[person.id for person in people]
    ats,aptitude,coding,interviews,tests,decisions={},{},{},{},{},{}
    if ids:
        # Recruiter decisions, so closed candidates are marked (for the chosen job when one is selected).
        decision_rows=db.query(Application.student_id,Application.decision).filter(Application.student_id.in_(ids))
        if job: decision_rows=decision_rows.filter(Application.job_id==job.id)
        for student_id,decision in decision_rows.all(): decisions.setdefault(student_id,[]).append(decision)
        # Latest up-to-date ATS analysis (for the chosen job when one is selected).
        applications=db.query(Application).filter(Application.student_id.in_(ids))
        if job: applications=applications.filter(Application.job_id==job.id)
        for application in applications.all():
            if not application.result or application.result.overall_score is None or _analysis_details(application)['is_stale']: continue
            current=ats.get(application.student_id)
            if current is None or application.result.created_at>current[1]:
                ats[application.student_id]=(float(application.result.overall_score),application.result.created_at,application.job.title)
        # Submitted, graded tests. Practice tests are left out; with a job, only that job's tests and tests for everyone.
        attempts=(db.query(AssessmentAttempt,AssessmentExam).join(AssessmentExam,AssessmentExam.id==AssessmentAttempt.exam_id)
                  .filter(AssessmentAttempt.user_id.in_(ids),AssessmentAttempt.status=='submitted',
                          or_(AssessmentExam.is_practice.is_(False),AssessmentExam.is_practice.is_(None))))
        if job: attempts=attempts.filter(or_(AssessmentExam.job_id==job.id,AssessmentExam.job_id.is_(None)))
        attempts=attempts.all()
        exam_ids={exam.id for _,exam in attempts}
        coding_exams={mapping.exam_id for mapping in db.query(AssessmentExamQuestion).filter(AssessmentExamQuestion.exam_id.in_(exam_ids)).all()
                      if (decoded(mapping.snapshot_json,{}) or {}).get('question_type')=='coding'} if exam_ids else set()
        for attempt,exam in attempts:
            state=decoded(attempt.result_json,{})
            if not isinstance(state,dict): state={}
            tests[attempt.user_id]=tests.get(attempt.user_id,0)+1
            value=svc.aptitude_percentage(state)
            if value is not None: aptitude.setdefault(attempt.user_id,[]).append(value)
            if exam.id in coding_exams:
                awarded={row.exam_question_id:row.marks_awarded for row in db.query(AssessmentResponse).filter_by(attempt_id=attempt.id).all()}
                chosen=state.get('_variant_snapshots') if isinstance(state.get('_variant_snapshots'),dict) else {}
                value=svc.coding_percentage((_snapshot_for(mapping,chosen),awarded.get(mapping.id)) for mapping in _delivered_mappings(db,exam,state))
                if value is not None: coding.setdefault(attempt.user_id,[]).append(value)
        # Completed recruiter AI interviews: the average answer score of each session.
        sessions=db.query(InterviewSession).filter(InterviewSession.candidate_id.in_(ids),InterviewSession.status=='completed')
        if job: sessions=sessions.join(Application,Application.id==InterviewSession.application_id).filter(Application.job_id==job.id)
        sessions=sessions.all()
        if sessions:
            scores={}
            for turn in db.query(InterviewTurn).filter(InterviewTurn.session_id.in_([row.id for row in sessions])).all():
                evaluation=decoded(turn.evaluation_json,{})
                score=evaluation.get('score') if isinstance(evaluation,dict) else None
                if isinstance(score,(int,float)) and not isinstance(score,bool): scores.setdefault(turn.session_id,[]).append(float(score))
            for row in sessions:
                if scores.get(row.id): interviews.setdefault(row.candidate_id,[]).append(sum(scores[row.id])/len(scores[row.id]))
    def decision_for(values):
        if not values: return None
        if 'hired' in values: return 'hired'
        if all(value=='rejected' for value in values): return 'rejected'
        return 'shortlisted' if 'shortlisted' in values else None
    rows=[]
    for person in people:
        components={'ats':round(ats[person.id][0],1) if person.id in ats else None,'aptitude':svc.mean(aptitude.get(person.id,[])),
                    'coding':svc.mean(coding.get(person.id,[])),'interview':svc.mean(interviews.get(person.id,[]))}
        rows.append({'student_id':person.id,'name':person.name,'register_number':person.register_number,
                     'department':(person.department or '').strip() or None,'batch':(person.academic_year or '').strip() or None,
                     'account_status':'suspended' if is_suspended(person) else 'active','decision':decision_for(decisions.get(person.id)),'components':components,
                     'evidence':{'ats_job':ats[person.id][2] if person.id in ats else None,'tests':tests.get(person.id,0),
                                 'aptitude_tests':len(aptitude.get(person.id,[])),'coding_tests':len(coding.get(person.id,[])),
                                 'interviews':len(interviews.get(person.id,[]))},
                     **svc.combine(components,weights)})
    ranked=svc.rank(rows,complete_only=complete_only)
    departments=sorted({value.strip() for (value,) in db.query(User.department).filter(User.role=='student',User.department.isnot(None)).distinct() if value and value.strip()},key=str.casefold)
    batches=sorted({value.strip() for (value,) in db.query(User.academic_year).filter(User.role=='student',User.academic_year.isnot(None)).distinct() if value and value.strip()})
    return {'weights':weights,'weight_shares':shares,'labels':svc.LABELS,'job':{'id':job.id,'title':job.title} if job else None,
            'filters':{'department':(department or '').strip() or None,'batch':(batch or '').strip() or None,'complete_only':complete_only},
            'total':len(ranked),'limit':limit,'rows':ranked[:limit],'groups':svc.group_averages(ranked),
            'options':{'departments':departments,'batches':batches},
            'note':'Scores combine results already stored in HireX using the weights you chose. Candidates with more of the weighted results are listed first, then by score. Practice tests and practice interviews are not used. Use the ranking to decide whom to review first, not as a hiring decision.'}

@app.get('/api/admin/analytics')
def analytics(db:Session=Depends(get_db),u:User=Depends(require_admin),department:str|None=None,register_number:str|None=None,search:str|None=None,job_id:int|None=None,status:str|None=None,min_score:float|None=Query(default=None,ge=0,le=100),max_score:float|None=Query(default=None,ge=0,le=100),date_from:date|None=None,date_to:date|None=None):
    filters=dict(department=department,register_number=register_number,search=search,job_id=job_id,status=status,min_score=min_score,max_score=max_score,date_from=date_from,date_to=date_to)
    records=admin_application_query(db,**filters).options(joinedload(Application.student),joinedload(Application.job),joinedload(Application.result)).order_by(Application.created_at.asc()).all()
    stale_ids={a.id for a in records if a.result and _analysis_details(a)['is_stale']}
    stale_results=[a for a in records if a.id in stale_ids]
    screened=[a for a in records if a.result and a.id not in stale_ids]; scores=[a.result.overall_score for a in screened]
    qualified=sum(a.result.qualification_status=='QUALIFIED' for a in screened); active_jobs=db.query(Job).filter(Job.active.is_(True))
    if job_id is not None: active_jobs=active_jobs.filter(Job.id==job_id)
    ranges=[(0,20),(21,40),(41,60),(61,80),(81,100)]
    distribution=[{'range':f'{low}–{high}','count':sum(low<=a.result.overall_score<=high for a in screened)} for low,high in ranges]
    departments={}
    for app_row in screened:
        label=app_row.student.department or 'Not provided'; data=departments.setdefault(label,{'department':label,'candidates':set(),'scores':[]}); data['candidates'].add(app_row.student_id); data['scores'].append(app_row.result.overall_score)
    department_analysis=[{'department':name,'candidates':len(data['candidates']),'screened':len(data['scores']),'average_score':round(sum(data['scores'])/len(data['scores']),1)} for name,data in departments.items()]
    jobs={}
    for app_row in screened:
        data=jobs.setdefault(app_row.job_id,{'job_id':app_row.job_id,'title':app_row.job.title,'screened':0,'scores':[]}); data['screened']+=1; data['scores'].append(app_row.result.overall_score)
    component_values={key:[] for key in ['required','optional','semantic_relevance','experience','projects','certifications','resume_quality','technical_expression']}
    trend=[]
    for app_row in screened:
        details=json.loads(app_row.result.details)
        for key,values in component_values.items():
            value=details.get('scores',{}).get(key)
            if isinstance(value,(int,float)): values.append(value)
        trend.append({'date':_utc_iso(app_row.result.created_at),'score':app_row.result.overall_score,'student_id':app_row.student_id,'job_id':app_row.job_id})
    components=[{'component':key,'average_score':round(sum(values)/len(values),1),'count':len(values)} for key,values in component_values.items() if values]
    by_job=[{'job_id':v['job_id'],'title':v['title'],'screened':v['screened'],'count':v['screened'],'average_score':round(sum(v['scores'])/len(v['scores']),1)} for v in jobs.values()]
    application_restricted=any([job_id is not None,status,min_score is not None,max_score is not None,date_from,date_to,search])
    if application_restricted:
        candidate_count=len({a.student_id for a in records})
    else:
        users=db.query(User).filter(User.role=='student')
        if department: users=users.filter(func.lower(User.department)==department.lower())
        if register_number: users=users.filter(func.lower(User.register_number).contains(register_number.lower(),autoescape=True))
        if search:
            term=like_term(search); users=users.filter(or_(func.lower(User.name).like(term,escape='\\'),func.lower(User.email).like(term,escape='\\'),func.lower(func.coalesce(User.register_number,'')).like(term,escape='\\'),func.lower(func.coalesce(User.department,'')).like(term,escape='\\')))
        candidate_count=users.count()
    return {'candidates':candidate_count,'total_resumes_screened':len(screened),'stale_analyses':len(stale_results),'qualified':qualified,'not_qualified':len(screened)-qualified,'average_score':round(sum(scores)/len(scores),1) if scores else None,'highest_score':max(scores) if scores else None,'active_job_roles':active_jobs.count(),'score_distribution':distribution,'qualification':{'qualified':qualified,'not_qualified':len(screened)-qualified},'department_analysis':department_analysis,'by_job':by_job,'component_performance':components,'trend':trend,'applications':len(records),'students':candidate_count,'jobs':active_jobs.count(),'screened':len(screened),'rejected':len(screened)-qualified,'filter_options':{'departments':[x[0] for x in db.query(User.department).filter(User.role=='student',User.department.is_not(None)).distinct().order_by(User.department).all()],'jobs':[{'id':j.id,'title':j.title if j.active else f'{j.title} (closed)'} for j in db.query(Job).filter(or_(Job.active.is_(True),Job.id.in_(db.query(Application.job_id)))).order_by(Job.title).all() if (j.title or '').strip()]}}
def report_data(aid,db,u):
    a=db.get(Application,aid); owned(a,u)
    if not a.result: raise HTTPException(404,'Analysis is not available yet.')
    return a,_analysis_details(a)
def _report_compact(value, limit=170):
    if value is None:
        return ''
    if isinstance(value, dict):
        pieces=[]
        for key,item in list(value.items())[:4]:
            if item is None or item == '' or item == [] or item == {}:
                continue
            label=str(key).replace('_',' ')
            pieces.append(f"{label}: {_report_compact(item,55)}")
        text='; '.join(pieces)
    elif isinstance(value, (list,tuple,set)):
        text='; '.join(_report_compact(item,65) for item in list(value)[:4] if item is not None)
    else:
        text=re.sub(r'\s+',' ',str(value)).strip()
    if len(text)>limit:
        text=text[:limit-1].rsplit(' ',1)[0].rstrip(' ,;')+'…'
    return text

def _report_items(value, limit=4, chars=150):
    if value is None:
        return []
    if isinstance(value, dict):
        items=[f"{str(key).replace('_',' ')}: {_report_compact(item,chars)}" for key,item in value.items() if item is not None][:limit]
    elif isinstance(value, (list,tuple,set)):
        items=[_report_compact(item,chars) for item in list(value)[:limit] if item is not None]
    else:
        items=[_report_compact(value,chars)]
    return [item for item in items if item]

def _report_skill_items(items, limit):
    rows=[]
    for item in (items or [])[:limit]:
        if not isinstance(item,dict):
            rows.append(_report_compact(item,150)); continue
        name=item.get('skill') or item.get('name') or 'Skill'
        match=item.get('match_type') or ('Exact evidence' if item.get('exact_match') else 'No explicit evidence')
        score=item.get('evidence_score')
        line=f"{name} — {match}"
        if score is not None:
            line+=f" · Evidence score {score}/100"
        evidence=item.get('detailed_evidence') or item.get('reason')
        if evidence:
            line+=f" · {_report_compact(evidence,75)}"
        rows.append(_report_compact(line,165))
    return rows

def _ats_export_pages(application, details):
    score=application.result.overall_score
    threshold=details.get('minimum_required_score',details.get('minimum_score'))
    try:
        threshold=float(threshold) if threshold is not None else None
    except (TypeError,ValueError):
        threshold=None
    difference=f"{score-threshold:+.0f}" if threshold is not None else 'Not configured'
    score_lines=_report_items(details.get('scores'),limit=7,chars=130)
    required=_report_skill_items(details.get('required_skills'),7)
    preferred=_report_skill_items(details.get('optional_skills'),4)
    experience=_report_items(details.get('experience_analysis'),limit=2,chars=125)
    certifications=_report_items(details.get('certification_analysis'),limit=2,chars=125)
    projects=[]
    for project in (details.get('project_analysis') or {}).get('projects',[])[:3]:
        if not isinstance(project,dict):
            projects.append(_report_compact(project,160)); continue
        name=project.get('project_name','Project')
        fields=[]
        for label,key in [('Domain','project_domain'),('Tech','programming_languages'),('Frameworks','frameworks'),('Tools','tools'),('Outcome','results_metrics')]:
            value=project.get(key)
            if value:
                fields.append(f"{label}: {_report_compact(value,42)}")
        projects.append(_report_compact(f"{name} — {'; '.join(fields) or 'Project details recorded'}",145))
    quality=_report_items(details.get('resume_quality_analysis'),limit=1,chars=120)
    technical=_report_items(details.get('technical_expression'),limit=1,chars=120)
    education=_report_items(details.get('education_eligibility'),limit=1,chars=120)
    strengths=_report_items(details.get('strengths'),limit=3,chars=125)
    weaknesses=_report_items(details.get('weaknesses'),limit=3,chars=125)
    recommendations=_report_items(details.get('recommendations'),limit=3,chars=130)
    corrections=_report_items(details.get('corrections'),limit=2,chars=120)
    analyzed_job=(details.get('job_context') or {}).get('title') or application.job.title
    analysis_freshness=('Stale — job criteria or resume changed after analysis; reanalysis is required.'
                        if details.get('is_stale') else 'Current')
    analyzed_qualification=details.get('analyzed_qualification_status') or details.get('qualification_status') or application.result.qualification_status or 'Pending'
    pages=[
        ('Overview',[
            ('Candidate',[application.student.name]),('Role as analyzed',[analyzed_job]),
            ('Analysis freshness',[analysis_freshness]),
            ('Overall ATS score',[f'{score:.0f}/100']),('Qualification at analysis',[analyzed_qualification]),
            ('Minimum required score',[f"{threshold}/100 · Difference {difference} points" if threshold is not None else 'Not configured']),
            ('Score breakdown',score_lines or ['Component scores are not available.'])]),
        ('Skills match',[
            ('Required skills',required or ['No required skill evidence is available.']),
            ('Preferred skills',preferred or ['No preferred skills are configured.'])]),
        ('Experience & projects',[
            ('Experience',experience or ['No structured experience details were recorded.']),
            ('Projects',projects or ['No project details were recorded.']),
            ('Certifications',certifications or ['No certification details were recorded.']),
            ('Resume quality',quality or ['No separate resume quality notes were recorded.']),
            ('Technical expression',technical or ['No separate technical expression notes were recorded.']),
            ('Education eligibility',education or ['No education eligibility notes were recorded.'])]),
        ('Feedback & next steps',[
            ('Strengths',strengths or ['No strengths were recorded.']),
            ('Areas to improve',weaknesses or ['No areas to improve were recorded.']),
            ('Recommendations',recommendations or ['No recommendations were recorded.']),
            ('Resume corrections',corrections or ['No corrections were recorded.']),
            ('Review note',['This is an evidence-based screening aid. A recruiter should review the resume and role criteria before making a hiring decision.'])])]
    seen=set()
    for _,sections in pages:
        for index,(label,items) in enumerate(sections):
            unique=[]
            for item in items:
                normalized=re.sub(r'\W+',' ',str(item)).strip().casefold()
                if normalized and normalized not in seen:
                    seen.add(normalized); unique.append(item)
            sections[index]=(label,unique or ['No additional distinct details recorded.'])
    return pages

@app.get('/api/reports/{aid}/docx')
def docx_report(aid:int,db:Session=Depends(get_db),u:User=Depends(current_user)):
    a,d=report_data(aid,db,u)
    try:
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor
        doc=Document()
        section=doc.sections[0]
        section.top_margin=Inches(.55); section.bottom_margin=Inches(.55)
        section.left_margin=Inches(.65); section.right_margin=Inches(.65)
        normal=doc.styles['Normal']; normal.font.name='Aptos'; normal.font.size=Pt(12); normal.font.color.rgb=RGBColor(51,65,85)
        normal.paragraph_format.space_after=Pt(4); normal.paragraph_format.line_spacing=1.05
        for style_name,size,color in [('Title',24,RGBColor(23,37,84)),('Heading 1',19,RGBColor(37,99,235)),('Heading 2',14,RGBColor(185,28,28))]:
            style=doc.styles[style_name]; style.font.name='Aptos Display'; style.font.size=Pt(size); style.font.bold=True; style.font.color.rgb=color
            style.paragraph_format.space_before=Pt(7); style.paragraph_format.space_after=Pt(4); style.paragraph_format.keep_with_next=True
        doc.add_heading('HireX · ATS Resume Report',0)
        pages=_ats_export_pages(a,d)
        for page_index,(title,sections) in enumerate(pages):
            if page_index:
                doc.add_page_break()
            doc.add_heading(title,level=1)
            for label,items in sections:
                doc.add_heading(label,level=2)
                for item in items:
                    paragraph=doc.add_paragraph(item,style='List Bullet' if len(items)>1 and label not in {'Candidate','Job role','Overall ATS score','Qualification','Minimum required score'} else 'Normal')
                    paragraph.paragraph_format.keep_together=True
        stream=io.BytesIO(); doc.save(stream); stream.seek(0)
        return StreamingResponse(stream,media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Content-Disposition':f'attachment; filename=hirex-report-{aid}.docx'})
    except ImportError: raise HTTPException(501,'DOCX reporting dependency is not installed.')

@app.get('/api/reports/{aid}/pdf')
def pdf_report(aid:int,db:Session=Depends(get_db),u:User=Depends(current_user)):
    a,d=report_data(aid,db,u)
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        from reportlab.lib import colors
        stream=io.BytesIO(); c=canvas.Canvas(stream,pagesize=letter); width,height=letter
        pages=_ats_export_pages(a,d)
        navy=colors.HexColor('#172554'); blue=colors.HexColor('#2563EB'); red=colors.HexColor('#DC2626'); ink=colors.HexColor('#334155')
        for page_index,(title,sections) in enumerate(pages):
            y=height-54
            c.setFillColor(navy); c.setFont('Helvetica-Bold',18)
            c.drawString(48,y,'HireX')
            c.setFillColor(blue); c.setFont('Helvetica',10)
            c.drawRightString(width-48,y,'ATS RESUME SCREENING')
            y-=30
            c.setStrokeColor(colors.HexColor('#dbe3ef')); c.line(48,y,width-48,y); y-=25
            c.setFillColor(blue if page_index%2==0 else red); c.setFont('Helvetica-Bold',17)
            c.drawString(48,y,title); y-=25
            stop=False
            def draw_line(text,bold=False):
                nonlocal y,stop
                if stop: return
                c.setFillColor(ink); c.setFont('Helvetica-Bold' if bold else 'Helvetica',12)
                safe=str(text).encode('latin-1','replace').decode('latin-1')
                wrapped=textwrap.wrap(safe,width=78,break_long_words=True,break_on_hyphens=False) or ['']
                for wrapped_line in wrapped:
                    if y<63:
                        stop=True; break
                    c.drawString(53 if not bold else 48,y,wrapped_line); y-=16
            for label,items in sections:
                if y<85: stop=True
                if stop: break
                y-=4; c.setFillColor(red); c.setFont('Helvetica-Bold',12)
                c.drawString(48,y,label); y-=18
                for item in items:
                    draw_line(('• ' if len(items)>1 and label not in {'Candidate','Job role','Overall ATS score','Qualification','Minimum required score'} else '')+str(item))
            c.setFillColor(colors.HexColor('#64748b')); c.setFont('Helvetica',10)
            c.drawRightString(width-48,35,f'Page {page_index+1} of 4')
            if page_index < len(pages)-1: c.showPage()
        c.save(); stream.seek(0)
        return StreamingResponse(stream,media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename=hirex-report-{aid}.pdf'})
    except ImportError: raise HTTPException(501,'PDF reporting dependency is not installed.')
