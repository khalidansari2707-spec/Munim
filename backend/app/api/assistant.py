from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.assistant import handle
from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.business import AuditLog
from app.models.user import User

router = APIRouter(tags=["assistant"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: str = "en"


@router.post("/assistant/message")
def message(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lang = body.language if body.language in ("en", "hi", "mr") else user.preferred_language
    return handle(db, user.business_id, user.email, body.message, lang)


@router.get("/assistant/history")
def history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.business_id == user.business_id,
                                            AuditLog.action == "assistant.message")
                      .order_by(AuditLog.created_at.desc()).limit(20)).all()
    return [{"time": r.created_at.isoformat() if r.created_at else None, "message": r.message_plain} for r in rows]
