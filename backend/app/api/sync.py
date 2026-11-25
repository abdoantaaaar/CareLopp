from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services.state import build_state

router = APIRouter(prefix="/api/v1/sync", tags=["sync"])


@router.get("/state")
def state(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_state(db, user)
