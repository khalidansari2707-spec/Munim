import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import new_uuid
from app.models.business import AuditLog


def _hash(payload: str, prev: str) -> str:
    return hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest()


def log(db: Session, business_id: str, actor: str, action: str, message: str,
        entity_type: str | None = None, entity_id: str | None = None, data: dict | None = None) -> AuditLog:
    prev = db.scalar(
        select(AuditLog.hash).where(AuditLog.business_id == business_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    ) or ""
    data = data or {}
    payload = json.dumps({"actor": actor, "action": action, "msg": message, "data": data}, sort_keys=True, default=str)
    row = AuditLog(
        id=new_uuid(), business_id=business_id, actor=actor, action=action,
        entity_type=entity_type, entity_id=entity_id, message_plain=message,
        data=data, prev_hash=prev, hash=_hash(payload, prev),
    )
    db.add(row)
    db.flush()
    return row


def verify_chain(db: Session, business_id: str) -> dict:
    rows = db.scalars(
        select(AuditLog).where(AuditLog.business_id == business_id).order_by(AuditLog.created_at, AuditLog.id)
    ).all()
    prev, ok = "", True
    for r in rows:
        payload = json.dumps({"actor": r.actor, "action": r.action, "msg": r.message_plain, "data": r.data}, sort_keys=True, default=str)
        expected = _hash(payload, prev)
        if r.prev_hash != prev or r.hash != expected:
            ok = False
            break
        prev = r.hash
    return {"valid": ok, "entries": len(rows)}
