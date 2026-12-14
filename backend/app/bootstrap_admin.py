"""Promote a previously registered account to recruiter or professor from the server shell.
Usage: python -m app.bootstrap_admin candidate@example.com [recruiter|professor]
"""
import sys
from .database import SessionLocal, User
if len(sys.argv) not in (2,3):
    raise SystemExit('Usage: python -m app.bootstrap_admin <registered-email> [recruiter|professor]')
admin_type=sys.argv[2].strip().lower() if len(sys.argv)==3 else 'recruiter'
if admin_type not in {'recruiter','professor'}:
    raise SystemExit('Admin type must be recruiter or professor.')
db=SessionLocal()
try:
    from sqlalchemy import func
    user=db.query(User).filter(func.lower(User.email)==sys.argv[1].strip().casefold()).first()
    if not user: raise SystemExit('No account found for that email. Register it first.')
    user.role='admin'; user.admin_type=admin_type; db.commit(); print(f'{admin_type.title()} admin role assigned to {user.email}.')
finally: db.close()
