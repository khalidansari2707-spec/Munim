from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)
    business_name: str = Field(min_length=1, max_length=200)
    preferred_language: str = Field(default="en", pattern="^(en|hi|mr)$")
    # role is deliberately NOT accepted: first user of a business is owner,
    # invited staff are created by an owner (Phase 2). Never self-promote.


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    preferred_language: str
    business_id: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


class BusinessOut(BaseModel):
    id: str
    name: str
    gstin: str | None = None
    address: str | None = None
    currency: str
    default_language: str
    auto_pay_enabled: bool = False
    auto_pay_limit: float = 0.0


class BusinessUpdate(BaseModel):
    name: str | None = None
    gstin: str | None = None
    address: str | None = None
    default_language: str | None = Field(default=None, pattern="^(en|hi|mr)$")
    auto_pay_enabled: bool | None = None
    auto_pay_limit: float | None = Field(default=None, ge=0.0)
