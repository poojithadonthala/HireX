import os
from datetime import datetime, timedelta
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from .database import get_db, User

SECRET=os.getenv('HIREX_SECRET')
if not SECRET:
    raise RuntimeError('HIREX_SECRET must be set before starting the HireX API.')
ALGORITHM='HS256'; pwd=CryptContext(schemes=['bcrypt'], deprecated='auto')
oauth=OAuth2PasswordBearer(tokenUrl='/api/auth/login')
def hash_password(value): return pwd.hash(value)
def verify_password(value, hashed): return pwd.verify(value, hashed)
SUSPENDED_MESSAGE='This account is suspended. Contact your placement team to have it reactivated.'
def is_suspended(user): return getattr(user,'suspended_at',None) is not None
def token_for(user): return jwt.encode({'sub':str(user.id),'role':user.role,'ver':int(getattr(user,'token_version',0) or 0),'exp':datetime.utcnow()+timedelta(hours=12)},SECRET,algorithm=ALGORITHM)
def current_user(token:str=Depends(oauth), db:Session=Depends(get_db)):
    try:
        claims=jwt.decode(token,SECRET,algorithms=[ALGORITHM]); uid=int(claims['sub']); version=claims.get('ver',0)
        if type(version) is not int: raise ValueError('Invalid token version')
    except Exception: raise HTTPException(401,'Invalid or expired session')
    user=db.get(User,uid)
    if not user: raise HTTPException(401,'Invalid session')
    if version != int(getattr(user,'token_version',0) or 0): raise HTTPException(401,'Invalid or expired session')
    if not user.email_verified: raise HTTPException(403,'Verify your email before using HireX.')
    if is_suspended(user): raise HTTPException(403,SUSPENDED_MESSAGE)
    return user
def require_admin(user:User=Depends(current_user)):
    if user.role!='admin': raise HTTPException(403,'Recruiter access required')
    return user
