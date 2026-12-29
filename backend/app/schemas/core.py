from datetime import date

from pydantic import BaseModel, Field, field_validator, model_validator

from app.engines.earnings import normalize_expense_category


class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    contact_name: str | None = None
    gstin: str | None = None
    phone: str | None = None
    email: str | None = None
    status: str = Field(default="known", pattern="^(known|new|blocked)$")
    trust_score: float = 70.0
    # Optional saved-once bank/UPI details on initial supplier creation
    bank_name: str | None = None
    account_number: str | None = None
    ifsc: str | None = None
    upi_id: str | None = None


class BankAccountIn(BaseModel):
    account_holder: str | None = None
    bank_name: str | None = None
    account_number: str = Field(min_length=6, max_length=30)
    ifsc: str | None = None
    upi_id: str | None = None


class POItemIn(BaseModel):
    description: str
    sku: str | None = None
    quantity: float = 1
    unit_price: float = 0.0
    tax_rate: float = 0.0

    @property
    def line_total(self):
        return round(self.quantity * self.unit_price * (1 + self.tax_rate / 100), 2)


class POIn(BaseModel):
    supplier_id: str
    po_number: str | None = None  # optional internal ID; auto-generated when omitted
    issue_date: date | None = None
    status: str = "open"
    items: list[POItemIn] = []


class BudgetIn(BaseModel):
    limit_amount: float = Field(gt=0)
    is_hard_limit: bool = True
    allow_override: bool = False
    week_start: date | None = None


class MoneyIn(BaseModel):
    txn_date: date
    category: str = "general"
    amount: float = Field(gt=0)
    party: str | None = None
    notes: str | None = None
    payment_mode: str | None = None


class SaleIn(BaseModel):
    txn_date: date
    category: str = "general"
    amount: float = Field(gt=0)
    profit: float  # Required for new sales; negative allowed (loss)
    party: str | None = None
    notes: str | None = None
    payment_mode: str | None = None

    @model_validator(mode="after")
    def _check_profit(self):
        if self.profit > self.amount:
            raise ValueError("Profit cannot exceed the sale amount.")
        return self


class SaleUpdate(BaseModel):
    txn_date: date | None = None
    category: str | None = None
    amount: float | None = Field(default=None, gt=0)
    profit: float | None = None
    party: str | None = None
    notes: str | None = None
    payment_mode: str | None = None


class ExpenseIn(BaseModel):
    txn_date: date
    category: str
    amount: float = Field(gt=0)
    party: str | None = None
    notes: str | None = None
    payment_mode: str | None = None

    @field_validator("category")
    @classmethod
    def _check_cat(cls, v: str) -> str:
        return normalize_expense_category(v)


class ExpenseUpdate(BaseModel):
    txn_date: date | None = None
    category: str | None = None
    amount: float | None = Field(default=None, gt=0)
    party: str | None = None
    notes: str | None = None
    payment_mode: str | None = None

    @field_validator("category")
    @classmethod
    def _check_cat(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return normalize_expense_category(v)


class CashPurchaseIn(BaseModel):
    txn_date: date
    party: str | None = None
    amount: float = Field(gt=0)
    notes: str | None = None


class CashPurchaseUpdate(BaseModel):
    txn_date: date | None = None
    party: str | None = None
    amount: float | None = Field(default=None, gt=0)
    notes: str | None = None


class CustomerIn(BaseModel):
    name: str
    phone: str | None = None
    balance: float = 0.0


class InvoiceFieldsUpdate(BaseModel):
    invoice_number: str | None = None
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    subtotal: float | None = None
    tax_total: float | None = None
    total_amount: float | None = None
    po_id: str | None = None
    supplier_id: str | None = None
    bank_account: str | None = None
    bank_ifsc: str | None = None
    upi_id: str | None = None


class DecisionIn(BaseModel):
    action: str = Field(pattern="^(approve|reject|hold)$")
    reason: str | None = None
    override_budget: bool = False
    confirmed_supplier_call: bool = False  # required when approving changed/unverified bank or UPI details
    pay_destination: str = Field(default="saved_verified", pattern="^(saved_verified|invoice_new)$")
    order_id: str | None = None  # owner picks which open order to close when multiple orders match


class StaffIn(BaseModel):
    email: str
    password: str = Field(min_length=8)
    full_name: str
