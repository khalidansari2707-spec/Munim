from sqlalchemy import Boolean, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, TimestampMixin


class Business(TimestampMixin, Base):
    __tablename__ = "businesses"
    name: Mapped[str] = mapped_column(String(200))
    owner_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    default_language: Mapped[str] = mapped_column(String(5), default="en")
    auto_pay_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_pay_limit: Mapped[float] = mapped_column(Float, default=0.0)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="staff")  # owner | staff
    preferred_language: Mapped[str] = mapped_column(String(5), default="en")
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id"), index=True)
