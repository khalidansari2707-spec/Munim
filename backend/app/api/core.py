"""Suppliers, bank accounts, POs, budgets, expenses, sales, customers,
analytics, audit. All business-scoped."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_owner
from app.database.session import get_db, new_uuid, utcnow
from app.engines import audit as audit_engine
from app.engines.verification import account_fingerprint, budget_status
from app.models.business import (
    AuditLog, Budget, Customer, Expense, POItem, PurchaseOrder, Sale,
    Supplier, SupplierBankAccount,
)
from app.models.user import User
from app.schemas.core import BankAccountIn, BudgetIn, CustomerIn, MoneyIn, POIn, StaffIn, SupplierIn

router = APIRouter(tags=["core"])


def _own(db, model, _id, business_id):
    row = db.get(model, _id)
    if not row or getattr(row, "business_id", None) not in (business_id, None):
        # supplier bank accounts have no business_id; scope via supplier
        raise HTTPException(404, "Not found")
    return row


def _supplier(db, sid, biz):
    s = db.get(Supplier, sid)
    if not s or s.business_id != biz:
        raise HTTPException(404, "Supplier not found")
    return s


def ser(row, fields):
    return {f: getattr(row, f) for f in fields}


SUP_FIELDS = ["id", "name", "contact_name", "gstin", "phone", "email", "status", "trust_score"]


def _supplier_out(db: Session, row: Supplier) -> dict:
    active = db.scalar(select(SupplierBankAccount).where(
        SupplierBankAccount.supplier_id == row.id, SupplierBankAccount.is_active.is_(True)
    ))
    return {
        **ser(row, SUP_FIELDS),
        "bank_verified": bool(active and active.verified_at),
        "account_number_masked": active.account_number_masked if active else None,
        "ifsc": active.ifsc if active else None,
        "upi_id": active.upi_id if active else None,
    }


@router.get("/suppliers")
def list_suppliers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Supplier).where(Supplier.business_id == user.business_id)).all()
    return [_supplier_out(db, r) for r in rows]


@router.post("/suppliers", status_code=201)
def create_supplier(body: SupplierIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = body.model_dump()
    acct_raw = data.pop("account_number", None)
    ifsc_raw = data.pop("ifsc", None)
    upi_raw = data.pop("upi_id", None)
    bank_name = data.pop("bank_name", None)
    upi_clean = None
    if upi_raw:
        from app.engines.extraction import is_valid_upi_id
        if not is_valid_upi_id(upi_raw):
            raise HTTPException(422, "Invalid UPI ID (must be handle@psp with no dot after '@').")
        upi_clean = upi_raw.strip().lower()
    row = Supplier(id=new_uuid(), business_id=user.business_id, created_by=user.id, **data)
    db.add(row); db.flush()
    if acct_raw or upi_clean:
        clean = "".join(c for c in (acct_raw or "") if c.isdigit())
        masked = ("****" + clean[-4:]) if len(clean) >= 4 else (clean or "UPI-ONLY")
        db.add(SupplierBankAccount(
            id=new_uuid(), supplier_id=row.id, account_holder=row.name,
            bank_name=bank_name or None, account_number_masked=masked,
            account_fingerprint=account_fingerprint(clean) if clean else "",
            ifsc=(ifsc_raw or "").upper() or None, upi_id=upi_clean,
            is_active=True, verified_at=None, verified_by=None, effective_from=utcnow(),
        ))
    db.commit(); db.refresh(row)
    audit_engine.log(db, user.business_id, user.email, "supplier.created",
                     f"Supplier '{row.name}' saved.", "supplier", row.id)
    db.commit()
    return _supplier_out(db, row)


@router.get("/suppliers/{sid}")
def get_supplier(sid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = _supplier(db, sid, user.business_id)
    banks = db.scalars(select(SupplierBankAccount).where(SupplierBankAccount.supplier_id == s.id)
                       .order_by(SupplierBankAccount.created_at.desc())).all()
    return {**ser(s, SUP_FIELDS), "bank_accounts": [
        {"id": b.id, "account_holder": b.account_holder, "bank_name": b.bank_name,
         "account_number_masked": b.account_number_masked, "ifsc": b.ifsc, "upi_id": b.upi_id, "is_active": b.is_active,
         "verified_at": b.verified_at.isoformat() if b.verified_at else None,
         "effective_from": b.effective_from.isoformat() if b.effective_from else None,
         "created_at": b.created_at.isoformat() if b.created_at else None} for b in banks]}


@router.put("/suppliers/{sid}")
def update_supplier(sid: str, body: SupplierIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = _supplier(db, sid, user.business_id)
    for k, v in body.model_dump(exclude={"bank_name", "account_number", "ifsc", "upi_id"}).items():
        setattr(s, k, v)
    db.commit(); db.refresh(s)
    return _supplier_out(db, s)


@router.post("/suppliers/{sid}/bank-accounts", status_code=201)
def add_bank_account(sid: str, body: BankAccountIn, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    s = _supplier(db, sid, user.business_id)
    # versioned: deactivate previous active account, never edit in place
    for old in db.scalars(select(SupplierBankAccount).where(
            SupplierBankAccount.supplier_id == s.id, SupplierBankAccount.is_active.is_(True))).all():
        old.is_active = False
    clean = "".join(c for c in body.account_number if c.isdigit())
    upi_clean = None
    if body.upi_id:
        from app.engines.extraction import is_valid_upi_id
        if not is_valid_upi_id(body.upi_id):
            raise HTTPException(422, "Invalid UPI ID (must be handle@psp with no dot after '@').")
        upi_clean = body.upi_id.strip().lower()
    row = SupplierBankAccount(
        id=new_uuid(), supplier_id=s.id, account_holder=body.account_holder, bank_name=body.bank_name,
        account_number_masked="****" + clean[-4:], account_fingerprint=account_fingerprint(clean),
        ifsc=(body.ifsc or "").upper() or None, upi_id=upi_clean, is_active=True,
        verified_at=utcnow(), verified_by=user.id, effective_from=utcnow(),
    )
    db.add(row); db.commit(); db.refresh(row)
    audit_engine.log(db, user.business_id, user.email, "supplier.bank_changed",
                     f"Bank account for '{s.name}' updated (…{clean[-4:]}). Previous account deactivated.",
                     "supplier", s.id, {"ifsc": row.ifsc, "upi_id": row.upi_id})
    db.commit()
    return {"id": row.id, "account_number_masked": row.account_number_masked, "ifsc": row.ifsc, "upi_id": row.upi_id, "is_active": True}


@router.post("/suppliers/{sid}/verify")
def verify_supplier(sid: str, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    s = _supplier(db, sid, user.business_id)
    s.status = "known"
    active = db.scalar(select(SupplierBankAccount).where(
        SupplierBankAccount.supplier_id == s.id, SupplierBankAccount.is_active.is_(True)
    ))
    if active:
        active.verified_at = utcnow()
        active.verified_by = user.id
    db.commit()
    audit_engine.log(db, user.business_id, user.email, "supplier.verified",
                     f"Supplier '{s.name}' and bank/UPI details verified by owner.", "supplier", s.id)
    db.commit()
    return _supplier_out(db, s)


@router.get("/purchase-orders")
def list_pos(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PurchaseOrder).where(PurchaseOrder.business_id == user.business_id)
                      .order_by(PurchaseOrder.created_at.desc())).all()
    out = []
    for r in rows:
        items = db.scalars(select(POItem).where(POItem.po_id == r.id)).all()
        out.append({**ser(r, ["id", "supplier_id", "po_number", "status", "expected_total", "currency"]),
                    "issue_date": str(r.issue_date) if r.issue_date else None,
                    "items": [ser(i, ["description", "sku", "quantity", "unit_price", "tax_rate", "line_total"]) for i in items]})
    return out


@router.post("/purchase-orders", status_code=201)
def create_po(body: POIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _supplier(db, body.supplier_id, user.business_id)
    total = round(sum(i.line_total for i in body.items), 2)
    internal_po_no = (body.po_number or "").strip() or f"ORD-{new_uuid()[:8].upper()}"
    po = PurchaseOrder(id=new_uuid(), business_id=user.business_id, supplier_id=body.supplier_id,
                       po_number=internal_po_no, status=body.status, issue_date=body.issue_date, expected_total=total)
    db.add(po); db.flush()
    for i in body.items:
        db.add(POItem(id=new_uuid(), po_id=po.id, description=i.description, sku=i.sku, quantity=i.quantity,
                      unit_price=i.unit_price, tax_rate=i.tax_rate, line_total=i.line_total))
    db.commit(); db.refresh(po)
    audit_engine.log(db, user.business_id, user.email, "po.created", f"Order created for ₹{total:,.2f}.", "purchase_order", po.id)
    db.commit()
    return {"id": po.id, "po_number": po.po_number, "expected_total": total, "status": po.status}


@router.get("/budgets/status")
def get_budget_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return budget_status(db, user.business_id)


@router.get("/budgets/weekly")
def get_weekly_budget(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    today = utcnow().date()
    week_start = today - timedelta(days=today.weekday())
    b = db.scalar(select(Budget).where(Budget.business_id == user.business_id, Budget.week_start == week_start))
    hist = db.scalars(select(Budget).where(Budget.business_id == user.business_id).order_by(Budget.week_start.desc()).limit(12)).all()
    return {"current": ser(b, ["id", "limit_amount", "is_hard_limit", "allow_override"]) if b else None,
            "week_start": str(week_start),
            "history": [{"week_start": str(h.week_start), "limit_amount": h.limit_amount} for h in hist]}


@router.put("/budgets/weekly")
def put_weekly_budget(body: BudgetIn, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    today = utcnow().date()
    week_start = body.week_start or (today - timedelta(days=today.weekday()))
    b = db.scalar(select(Budget).where(Budget.business_id == user.business_id, Budget.week_start == week_start))
    if b:
        b.limit_amount, b.is_hard_limit, b.allow_override = body.limit_amount, body.is_hard_limit, body.allow_override
    else:
        b = Budget(id=new_uuid(), business_id=user.business_id, period="weekly", week_start=week_start,
                   limit_amount=body.limit_amount, is_hard_limit=body.is_hard_limit, allow_override=body.allow_override)
        db.add(b)
    db.commit()
    audit_engine.log(db, user.business_id, user.email, "budget.updated",
                     f"Weekly budget set to ₹{body.limit_amount:,.2f} (hard limit={body.is_hard_limit}, override={body.allow_override}).", "budget", b.id)
    db.commit()
    return budget_status(db, user.business_id)


def _money_router(prefix, model):
    r = APIRouter(tags=[prefix])

    @r.get(f"/{prefix}")
    def lst(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        rows = db.scalars(select(model).where(model.business_id == user.business_id)
                          .order_by(model.txn_date.desc())).all()
        return [{"id": x.id, "txn_date": str(x.txn_date), "category": x.category, "amount": x.amount,
                 "party": x.party, "notes": x.notes, "payment_mode": x.payment_mode} for x in rows]

    @r.post(f"/{prefix}", status_code=201)
    def create(body: MoneyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        row = model(id=new_uuid(), business_id=user.business_id, txn_date=body.txn_date, category=body.category,
                    amount=body.amount, party=body.party, notes=body.notes, payment_mode=body.payment_mode)
        db.add(row); db.commit(); db.refresh(row)
        return {"id": row.id, "amount": row.amount}

    return r


router.include_router(_money_router("expenses", Expense))
router.include_router(_money_router("sales", Sale))


@router.get("/customers")
def list_customers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": c.id, "name": c.name, "phone": c.phone, "balance": c.balance}
            for c in db.scalars(select(Customer).where(Customer.business_id == user.business_id)).all()]


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = Customer(id=new_uuid(), business_id=user.business_id, **body.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "name": row.name, "balance": row.balance}


@router.post("/business/staff", status_code=201)
def create_staff(body: StaffIn, user: User = Depends(require_owner), db: Session = Depends(get_db)):
    from app.utils.security import hash_password
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    row = User(id=new_uuid(), email=body.email.lower(), password_hash=hash_password(body.password),
               full_name=body.full_name, role="staff", preferred_language=user.preferred_language,
               business_id=user.business_id)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "email": row.email, "role": row.role}


@router.get("/dashboard/alerts")
def dashboard_alerts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.business import Invoice, Payment, VerificationResult
    biz = user.business_id
    alerts = []
    blocked = db.scalars(select(Invoice).where(Invoice.business_id == biz, Invoice.status == "blocked")).all()
    for inv in blocked:
        alerts.append({"level": "critical", "title": "Blocked invoice", "path": f"/invoices/{inv.id}",
                       "message": f"Invoice {inv.invoice_number or ''} is BLOCKED (duplicate / blocked supplier / receipt-only). Open to see checks."})
    holds = db.scalars(select(Invoice).where(Invoice.business_id == biz, Invoice.status == "on_hold")).all()
    for inv in holds:
        alerts.append({"level": "high", "title": "Invoice on hold", "path": f"/invoices/{inv.id}",
                       "message": f"Invoice {inv.invoice_number or ''} needs review (unknown supplier or bank mismatch)."})
    pending = db.scalar(select(func.count()).select_from(Payment).where(
        Payment.business_id == biz, Payment.status == "pending_approval")) or 0
    if pending:
        alerts.append({"level": "medium", "title": "Approvals waiting", "path": "/payments",
                       "message": f"{pending} payment(s) waiting for your decision."})
    approved = db.scalar(select(func.count()).select_from(Payment).where(
        Payment.business_id == biz, Payment.status == "approved")) or 0
    if approved:
        alerts.append({"level": "medium", "title": "Ready to simulate", "path": "/payments",
                       "message": f"{approved} approved payment(s) not yet simulated in sandbox."})
    bs = budget_status(db, biz)
    if bs["configured"] and bs["limit"] and bs["used"] / bs["limit"] >= 0.8:
        alerts.append({"level": "high", "title": "Weekly budget almost used", "path": "/budgets",
                       "message": f"Used ₹{bs['used']:,.0f} of ₹{bs['limit']:,.0f} this week. Remaining ₹{bs['remaining']:,.0f}."})
    for s in db.scalars(select(Supplier).where(Supplier.business_id == biz, Supplier.status == "blocked")).all():
        alerts.append({"level": "critical", "title": "Blocked supplier", "path": "/suppliers",
                       "message": f"Supplier '{s.name}' is blocked. Do not pay them."})
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    alerts.sort(key=lambda a: rank.get(a["level"], 9))
    return {"alerts": alerts, "count": len(alerts)}


@router.get("/analytics/summary")
def analytics_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    biz = user.business_id
    exp = db.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).where(Expense.business_id == biz)) or 0
    sal = db.scalar(select(func.coalesce(func.sum(Sale.amount), 0)).where(Sale.business_id == biz)) or 0
    inv_count = db.scalar(select(func.count()).select_from(Supplier).where(Supplier.business_id == biz)) or 0
    from app.models.business import Invoice, Payment
    pending = db.scalar(select(func.count()).select_from(Payment).where(
        Payment.business_id == biz, Payment.status == "pending_approval")) or 0
    paid = db.scalar(select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
        Invoice.business_id == biz, Invoice.status == "paid_mock")) or 0
    return {"total_sales": float(sal), "total_expenses": float(exp), "profit": round(float(sal) - float(exp), 2),
            "suppliers": int(inv_count), "pending_approvals": int(pending), "mock_paid_total": float(paid)}


@router.get("/analytics/weekly-spend")
def weekly_spend(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Expense.txn_date, func.sum(Expense.amount)).where(Expense.business_id == user.business_id)
                      .group_by(Expense.txn_date)).all()
    weeks: dict[str, float] = {}
    for d, amt in rows:
        ws = d - timedelta(days=d.weekday())
        weeks[str(ws)] = weeks.get(str(ws), 0) + float(amt or 0)
    return [{"week_start": k, "amount": round(v, 2)} for k, v in sorted(weeks.items())]


@router.get("/analytics/pnl")
def pnl(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = analytics_summary(user=user, db=db)
    cats = db.execute(select(Expense.category, func.sum(Expense.amount)).where(Expense.business_id == user.business_id)
                      .group_by(Expense.category)).all()
    return {**s, "expenses_by_category": {c: float(a or 0) for c, a in cats}}


@router.get("/analytics/cashflow")
def cashflow(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """CASHFLOW TWIN (basic): 4-week projection from recent weekly averages."""
    ws = weekly_spend(user=user, db=db)
    avg_sale = (sum(x["amount"] for x in ws) / len(ws)) if ws else 0
    # sales weekly
    rows = db.execute(select(Sale.txn_date, func.sum(Sale.amount)).where(Sale.business_id == user.business_id)
                      .group_by(Sale.txn_date)).all()
    sweeks: dict[str, float] = {}
    for d, amt in rows:
        key = str(d - timedelta(days=d.weekday()))
        sweeks[key] = sweeks.get(key, 0) + float(amt or 0)
    avg_exp = (sum(x["amount"] for x in ws) / len(ws)) if ws else 0
    avg_sal = (sum(sweeks.values()) / len(sweeks)) if sweeks else 0
    projection, bal = [], 0.0
    bs = budget_status(db, user.business_id)
    for i in range(4):
        bal = round(bal + avg_sal - avg_exp, 2)
        projection.append({"week_offset": i + 1, "projected_sales": round(avg_sal, 2),
                           "projected_expenses": round(avg_exp, 2), "projected_balance": bal,
                           "low_liquidity_warning": bal < 0})
    return {"weekly_avg_sales": round(avg_sal, 2), "weekly_avg_expenses": round(avg_exp, 2),
            "budget": bs, "projection": projection}


@router.get("/audit")
def list_audit(user: User = Depends(get_current_user), db: Session = Depends(get_db),
               limit: int = Query(100, le=500), q: str | None = None):
    stmt = select(AuditLog).where(AuditLog.business_id == user.business_id)
    if q:
        stmt = stmt.where(AuditLog.message_plain.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [{"id": r.id, "created_at": r.created_at.isoformat() if r.created_at else None,
             "actor": r.actor, "action": r.action, "message": r.message_plain,
             "entity_type": r.entity_type, "entity_id": r.entity_id} for r in rows]


@router.get("/audit/verify")
def audit_verify(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return audit_engine.verify_chain(db, user.business_id)


@router.get("/audit/export")
def audit_export(format: str = Query("csv"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.business_id == user.business_id)
                      .order_by(AuditLog.created_at)).all()
    if format == "txt":
        body = "\n".join(f"{r.created_at} [{r.actor}] {r.action}: {r.message_plain}" for r in rows)
        return PlainTextResponse(body, headers={"Content-Disposition": "attachment; filename=audit.txt"})
    import io, csv as csvmod
    buf = io.StringIO()
    w = csvmod.writer(buf)
    w.writerow(["time", "actor", "action", "message", "hash", "prev_hash"])
    for r in rows:
        w.writerow([r.created_at, r.actor, r.action, r.message_plain, r.hash, r.prev_hash])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=audit.csv"})
