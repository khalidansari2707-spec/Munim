from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, TimestampMixin


class Supplier(TimestampMixin, Base):
    __tablename__ = "suppliers"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="known")  # known|new|blocked
    trust_score: Mapped[float] = mapped_column(Float, default=50.0)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class SupplierBankAccount(TimestampMixin, Base):
    __tablename__ = "supplier_bank_accounts"
    supplier_id: Mapped[str] = mapped_column(String(36), ForeignKey("suppliers.id"), index=True)
    account_holder: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    account_number_masked: Mapped[str] = mapped_column(String(50))
    account_fingerprint: Mapped[str] = mapped_column(String(64))
    ifsc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    upi_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    balance: Mapped[float] = mapped_column(Float, default=0.0)


class PurchaseOrder(TimestampMixin, Base):
    __tablename__ = "purchase_orders"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    supplier_id: Mapped[str] = mapped_column(String(36), ForeignKey("suppliers.id"), index=True)
    po_number: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="open")
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expected_total: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")


class POItem(TimestampMixin, Base):
    __tablename__ = "po_items"
    po_id: Mapped[str] = mapped_column(String(36), ForeignKey("purchase_orders.id"), index=True)
    description: Mapped[str] = mapped_column(String(300))
    sku: Mapped[str | None] = mapped_column(String(50), nullable=True)
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit_price: Mapped[float] = mapped_column(Float, default=0.0)
    tax_rate: Mapped[float] = mapped_column(Float, default=0.0)
    line_total: Mapped[float] = mapped_column(Float, default=0.0)


class Invoice(TimestampMixin, Base):
    __tablename__ = "invoices"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    supplier_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("suppliers.id"), nullable=True, index=True)
    invoice_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    subtotal: Mapped[float] = mapped_column(Float, default=0.0)
    tax_total: Mapped[float] = mapped_column(Float, default=0.0)
    total_amount: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    bank_details_on_invoice: Mapped[dict] = mapped_column(JSON, default=dict)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    content_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="uploaded")
    po_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("purchase_orders.id"), nullable=True)
    extraction_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    raw_extracted_json: Mapped[dict] = mapped_column(JSON, default=dict)
    supplier_name_raw: Mapped[str | None] = mapped_column(String(300), nullable=True)
    supplier_gstin_raw: Mapped[str | None] = mapped_column(String(20), nullable=True)


class InvoiceItem(TimestampMixin, Base):
    __tablename__ = "invoice_items"
    invoice_id: Mapped[str] = mapped_column(String(36), ForeignKey("invoices.id"), index=True)
    description: Mapped[str] = mapped_column(String(300))
    sku: Mapped[str | None] = mapped_column(String(50), nullable=True)
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit_price: Mapped[float] = mapped_column(Float, default=0.0)
    tax_rate: Mapped[float] = mapped_column(Float, default=0.0)
    line_total: Mapped[float] = mapped_column(Float, default=0.0)


class VerificationResult(TimestampMixin, Base):
    __tablename__ = "verification_results"
    invoice_id: Mapped[str] = mapped_column(String(36), ForeignKey("invoices.id"), index=True)
    check_name: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))  # passed|failed|warning
    severity: Mapped[str] = mapped_column(String(20), default="low")  # low|medium|high|critical
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    plain_language_message: Mapped[str] = mapped_column(Text)


class Budget(TimestampMixin, Base):
    __tablename__ = "budgets"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    period: Mapped[str] = mapped_column(String(20), default="weekly")
    week_start: Mapped[date] = mapped_column(Date)
    limit_amount: Mapped[float] = mapped_column(Float)
    is_hard_limit: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_override: Mapped[bool] = mapped_column(Boolean, default=False)


class Expense(TimestampMixin, Base):
    __tablename__ = "expenses"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    txn_date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(100), default="general")
    amount: Mapped[float] = mapped_column(Float)
    party: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_mode: Mapped[str | None] = mapped_column(String(30), nullable=True)


class Sale(TimestampMixin, Base):
    __tablename__ = "sales"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    txn_date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(100), default="general")
    amount: Mapped[float] = mapped_column(Float)
    profit: Mapped[float | None] = mapped_column(Float, nullable=True)  # NULL for legacy sales; never guessed
    party: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_mode: Mapped[str | None] = mapped_column(String(30), nullable=True)


class CashPurchase(TimestampMixin, Base):
    """Manual cash stock purchases NOT paid via the app (never a shop expense)."""
    __tablename__ = "cash_purchases"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    txn_date: Mapped[date] = mapped_column(Date)
    party: Mapped[str | None] = mapped_column(String(200), nullable=True)
    amount: Mapped[float] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    invoice_id: Mapped[str] = mapped_column(String(36), ForeignKey("invoices.id"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), default="pending_approval")
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_budget: Mapped[bool] = mapped_column(Boolean, default=False)


class Approval(TimestampMixin, Base):
    __tablename__ = "approvals"
    payment_id: Mapped[str] = mapped_column(String(36), ForeignKey("payments.id"), index=True)
    action: Mapped[str] = mapped_column(String(20))  # approve|reject|hold
    actor_id: Mapped[str] = mapped_column(String(36))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)


class Transaction(TimestampMixin, Base):
    """Sandbox ledger — the ONLY source of truth for 'paid'."""
    __tablename__ = "transactions"
    payment_id: Mapped[str] = mapped_column(String(36), ForeignKey("payments.id"), index=True)
    sandbox_txn_id: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(30))  # simulated_success|simulated_failed
    amount: Mapped[float] = mapped_column(Float)
    simulated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    signature: Mapped[str] = mapped_column(String(128))


class AuditLog(TimestampMixin, Base):
    __tablename__ = "audit_logs"
    business_id: Mapped[str] = mapped_column(String(36), index=True)
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    message_plain: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    hash: Mapped[str] = mapped_column(String(64), default="")
