from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import get_settings

_ph = PasswordHasher()


def hash_password(raw: str) -> str:
    return _ph.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, raw)
    except (VerifyMismatchError, Exception):
        return False


def _issue(user_id: str, business_id: str, role: str, kind: str, delta: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "biz": business_id,
        "role": role,
        "type": kind,
        "iat": now,
        "exp": now + delta,
    }
    return jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


def issue_tokens(user_id: str, business_id: str, role: str) -> dict[str, str]:
    s = get_settings()
    return {
        "access_token": _issue(user_id, business_id, role, "access", timedelta(minutes=s.jwt_access_minutes)),
        "refresh_token": _issue(user_id, business_id, role, "refresh", timedelta(days=s.jwt_refresh_days)),
        "token_type": "bearer",
    }


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
