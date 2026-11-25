from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import Notification, User
from app.schemas.api import MessageOut

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get("")
def list_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {"id": str(item.id), "role": user.role.value, "title": item.title, "body": item.body, "createdAt": item.created_at.isoformat(), "read": item.read_at is not None, "kind": item.type}
        for item in db.query(Notification).filter_by(recipient_user_id=user.id).order_by(Notification.created_at.desc()).all()
    ]


@router.patch("/{notification_id}/read", response_model=MessageOut)
def mark_read(notification_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notification = db.query(Notification).filter_by(id=notification_id, recipient_user_id=user.id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.read_at = datetime.now(timezone.utc)
    db.commit()
    return MessageOut(message="Notification marked as read")
