"""In-app notifications: the signed-in user's inbox and the helper other modules use to add notices."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .auth import current_user
from .database import Notification, User, get_db

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])

# App areas a notification can open; the client maps each to the right page for the user's role.
LINKS = {"applications", "interviews", "assessments"}


def notify(db: Session, user_id: int | None, title: str, body: str, link: str = "") -> None:
    """Queue a notice in the caller's transaction; the caller commits it with the change it describes."""
    if not user_id:
        return
    db.add(Notification(user_id=user_id, title=title[:160], body=body[:2000], link=link if link in LINKS else ""))


def notify_many(db: Session, user_ids, title: str, body: str, link: str = "") -> None:
    for user_id in dict.fromkeys(user_ids):
        notify(db, user_id, title, body, link)


def _json(row: Notification) -> dict:
    return {"id": row.id, "title": row.title, "body": row.body, "link": row.link or None,
            "read": row.read_at is not None, "created_at": row.created_at.isoformat() + "Z"}


@router.get("")
def list_notifications(limit: int = Query(30, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = (db.query(Notification).filter_by(user_id=user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).all())
    unread = db.query(Notification.id).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()
    return {"items": [_json(row) for row in rows], "unread": unread}


@router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db), user: User = Depends(current_user)):
    updated = (db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None))
               .update({Notification.read_at: datetime.utcnow()}, synchronize_session=False))
    db.commit()
    return {"updated": updated}


@router.post("/{notification_id}/read")
def mark_read(notification_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    row = db.get(Notification, notification_id)
    # Another user's notice is reported as missing so ids cannot be probed.
    if not row or row.user_id != user.id:
        raise HTTPException(404, "Notification not found.")
    if row.read_at is None:
        row.read_at = datetime.utcnow()
        db.commit()
    return _json(row)
