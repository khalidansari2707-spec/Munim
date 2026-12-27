from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db, new_uuid
from app.models.user import Business, User
from app.schemas.auth import (
    BusinessOut,
    BusinessUpdate,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenOut,
    UserOut,
)
from app.utils.security import decode_token, hash_password, issue_tokens, verify_password

router = APIRouter(tags=["auth"])


def _user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id, email=u.email, full_name=u.full_name, role=u.role,
        preferred_language=u.preferred_language, business_id=u.business_id,
    )


def _tokens_for(u: User) -> TokenOut:
    t = issue_tokens(u.id, u.business_id, u.role)
    return TokenOut(**t, user=_user_out(u))


@router.post("/auth/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    if "@" not in body.email:
        raise HTTPException(422, "Invalid email address")
    existing = db.scalar(select(User).where(User.email == body.email.lower()))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    biz = Business(
        id=new_uuid(), name=body.business_name, default_language=body.preferred_language,
    )
    db.add(biz)
    db.flush()
    user = User(
        id=new_uuid(),
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        role="owner",  # creator of a new business is its owner; never client-supplied
        preferred_language=body.preferred_language,
        business_id=biz.id,
    )
    biz.owner_id = user.id
    db.add(user)
    db.commit()
    db.refresh(user)
    return _tokens_for(user)


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return _tokens_for(user)


@router.post("/auth/refresh", response_model=TokenOut)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token)
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
    if payload.get("type") != "refresh":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token required")
    user = db.get(User, payload.get("sub", ""))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return _tokens_for(user)


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)


@router.get("/business", response_model=BusinessOut)
def get_business(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    biz = db.get(Business, user.business_id)
    if not biz:
        raise HTTPException(404, "Business not found")
    return BusinessOut(**{f: getattr(biz, f) for f in
                           ("id", "name", "gstin", "address", "currency", "default_language",
                            "auto_pay_enabled", "auto_pay_limit")})


@router.put("/business", response_model=BusinessOut)
def update_business(
    body: BusinessUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Owner role required")
    biz = db.get(Business, user.business_id)
    if not biz:
        raise HTTPException(404, "Business not found")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(biz, field, value)
    db.commit()
    db.refresh(biz)
    return BusinessOut(**{f: getattr(biz, f) for f in
                           ("id", "name", "gstin", "address", "currency", "default_language",
                            "auto_pay_enabled", "auto_pay_limit")})
