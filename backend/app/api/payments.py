"""Payments: owner decision, VERISWARM gate, sandbox simulation.

VERISWARM can only DENY. It never creates an approval. Sandbox transactions
are the only source of truth for 'paid'; screenshots never count.
"""
import hashlib
import hmac
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.config import get_settings
from app.database.session import get_db, new_uuid, utcnow
from app.engines import audit as audit_engine
from app.engines.verification import budget_status
from app.models.business import (
    Approval, Invoice, Payment, Supplier, SupplierBankAccount, Transaction, VerificationResult,
)
from app.models.user import User
from app.schemas.core import DecisionIn

router = APIRouter(tags=["payments"])
settings = get_settings()


def _own_payment(db, pid, biz):
    p = db.get(Payment, pid)
    if not p or p.business_id != biz:
        raise HTTPException(404, "Payment not found")
    return p


def _destination_info(db: Session, inv: Invoice, p: Payment | None = None) -> dict:
    """Resolve the exact destination account/UPI being paid (never guess or hide)."""
    dest_choice = "saved_verified"
    if p:
        appr = db.scalar(select(Approval).where(Approval.payment_id == p.id, Approval.action == "approve")
                         .order_by(Approval.created_at.desc()))
        if appr and (appr.risk_snapshot or {}).get("pay_destination") == "invoice_new":
            dest_choice = "invoice_new"
    bank_inv = inv.bank_details_on_invoice or {}
    if dest_choice == "invoice_new":
        acct = "".join(c for c in (bank_inv.get("account_number") or "") if c.isdigit())
        return {
            "source": "invoice_new",
            "label": "NEW account/UPI from invoice (owner confirmed call)",
            "account_number_masked": ("****" + acct[-4:]) if len(acct) >= 4 else (acct or None),
            "ifsc": bank_inv.get("ifsc"),
            "upi_id": (bank_inv.get("upi_id") or "").strip().lower() or None,
        }
    active = None
    if inv.supplier_id:
        active = db.scalar(select(SupplierBankAccount).where(
            SupplierBankAccount.supplier_id == inv.supplier_id, SupplierBankAccount.is_active.is_(True)))
    return {
        "source": "saved_verified",
        "label": "SAVED verified supplier account/UPI",
        "account_number_masked": active.account_number_masked if active else None,
        "ifsc": active.ifsc if active else None,
        "upi_id": (active.upi_id or "").strip().lower() or None if active else None,
    }


def _out(db, p: Payment):
    inv = db.get(Invoice, p.invoice_id)
    dest = _destination_info(db, inv, p) if inv else None
    return {"id": p.id, "invoice_id": p.invoice_id, "invoice_number": inv.invoice_number if inv else None,
            "amount": p.amount, "status": p.status, "decision_note": p.decision_note,
            "decided_by": p.decided_by, "decided_at": p.decided_at.isoformat() if p.decided_at else None,
            "override_budget": p.override_budget,
            "supplier_id": inv.supplier_id if inv else None,
            "invoice_status": inv.status if inv else None,
            "destination": dest}


def _bank_snapshot(db, inv: Invoice) -> dict:
    snap = {"invoice_bank_fingerprint": (inv.bank_details_on_invoice or {}).get("account_fingerprint"),
            "invoice_ifsc": (inv.bank_details_on_invoice or {}).get("ifsc"),
            "invoice_upi_id": ((inv.bank_details_on_invoice or {}).get("upi_id") or "").strip().lower() or None}
    if inv.supplier_id:
        active = db.scalar(select(SupplierBankAccount).where(
            SupplierBankAccount.supplier_id == inv.supplier_id, SupplierBankAccount.is_active.is_(True)))
        snap["registered_fingerprint"] = active.account_fingerprint if active else None
        snap["registered_account_id"] = active.id if active else None
        snap["registered_upi_id"] = (active.upi_id or "").strip().lower() or None if active else None
    return snap


@router.get("/payments")
def list_payments(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                  status: str | None = None, invoice_id: str | None = None):
    stmt = select(Payment).where(Payment.business_id == user.business_id)
    if status:
        stmt = stmt.where(Payment.status == status)
    if invoice_id:
        stmt = stmt.where(Payment.invoice_id == invoice_id)
    rows = db.scalars(stmt.order_by(Payment.created_at.desc())).all()
    return [_out(db, p) for p in rows]


@router.get("/payments/pending")
def pending(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Payment).where(Payment.business_id == user.business_id,
                                            Payment.status == "pending_approval")).all()
    return [_out(db, p) for p in rows]


@router.get("/payments/{pid}")
def get_payment(pid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(db, _own_payment(db, pid, user.business_id))


@router.get("/transactions")
def list_transactions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Transaction, Payment)
        .join(Payment, Transaction.payment_id == Payment.id)
        .where(Payment.business_id == user.business_id)
        .order_by(Transaction.simulated_at.desc())
    ).all()
    out = []
    for t, p in rows:
        inv = db.get(Invoice, p.invoice_id)
        sup = db.get(Supplier, inv.supplier_id) if (inv and inv.supplier_id) else None
        dest = _destination_info(db, inv, p) if inv else None
        out.append({
            "id": t.id,
            "payment_id": t.payment_id,
            "invoice_id": p.invoice_id,
            "invoice_number": inv.invoice_number if inv else None,
            "supplier_name": sup.name if sup else (inv.supplier_name_raw if inv else None),
            "sandbox_txn_id": t.sandbox_txn_id,
            "status": t.status,
            "amount": t.amount,
            "simulated_at": t.simulated_at.isoformat() if t.simulated_at else None,
            "destination": dest,
            "auto_paid": t.sandbox_txn_id.startswith("SBX-AUTO-"),
        })
    return out


@router.post("/payments/{pid}/decision")
def decide(pid: str, body: DecisionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _own_payment(db, pid, user.business_id)
    inv = db.get(Invoice, p.invoice_id)
    if body.action in ("approve", "hold", "reject") and user.role != "owner":
        raise HTTPException(403, "Only the business owner can approve, reject or hold a payment.")
    if p.status not in ("pending_approval", "held"):
        raise HTTPException(409, f"Payment is already {p.status}; no further decision allowed.")
    checks = db.scalars(select(VerificationResult).where(VerificationResult.invoice_id == inv.id)).all()
    blocked = any(c.check_name == "duplicate" and c.status == "failed" for c in checks)
    if body.action == "approve":
        if blocked or inv.status == "blocked":
            raise HTTPException(403, "Cannot approve a BLOCKED invoice (duplicate / blocked supplier / receipt-only proof).")
        bank_or_upi_changed = any(c.check_name in ("bank", "upi") and c.status == "failed" for c in checks)
        if bank_or_upi_changed and not body.confirmed_supplier_call:
            raise HTTPException(
                422,
                "Changed or unverified bank/UPI details require confirming that you called the supplier on their saved phone number before approving.",
            )
        if body.order_id:
            from app.models.business import PurchaseOrder
            chosen_po = db.get(PurchaseOrder, body.order_id)
            if not chosen_po or chosen_po.business_id != user.business_id or chosen_po.status != "open":
                raise HTTPException(422, "Selected order is invalid or already closed.")
            inv.po_id = chosen_po.id
        owner_corrected = bool((inv.raw_extracted_json or {}).get("owner_corrected"))
        if any(c.check_name == "extraction" and c.status == "failed" for c in checks):
            raise HTTPException(403, "Cannot approve invoice with missing required fields. Correct the invoice fields and re-verify first.")
        if inv.extraction_confidence < 0.5 and not owner_corrected:
            raise HTTPException(403, "Cannot approve a low-confidence invoice until the owner reviews and corrects its fields.")
        bs = budget_status(db, user.business_id, exclude_payment_id=p.id)
        exceeds_budget = bool(bs["configured"] and inv.total_amount > bs["remaining"] + 0.01)
        if body.override_budget:
            if bs["configured"] and not bs["allow_override"]:
                raise HTTPException(403, "Weekly budget override is disabled by policy. This invoice exceeds the remaining budget.")
            if not body.reason:
                raise HTTPException(422, "A reason is mandatory when overriding the weekly budget.")
        elif exceeds_budget:
            raise HTTPException(
                403,
                f"Weekly budget exceeded: remaining ₹{bs['remaining']:,.2f} of ₹{bs['limit']:,.2f}, "
                f"invoice is ₹{inv.total_amount:,.2f}. Cannot approve without an authorized budget override and reason.",
            )
        p.status, p.override_budget = "approved", body.override_budget
        inv.status = "approved"
    elif body.action == "reject":
        p.status = "rejected"; inv.status = "rejected"
    else:
        p.status = "held"; inv.status = "on_hold"
    p.decided_by, p.decided_at, p.decision_note = user.id, utcnow(), body.reason
    chosen_dest = body.pay_destination if (body.confirmed_supplier_call or body.pay_destination == "saved_verified") else "saved_verified"
    db.add(Approval(id=new_uuid(), payment_id=p.id, action=body.action, actor_id=user.id,
                    reason=body.reason, risk_snapshot={
                        **_bank_snapshot(db, inv),
                        "confirmed_supplier_call": body.confirmed_supplier_call,
                        "pay_destination": chosen_dest,
                        "chosen_order_id": body.order_id or inv.po_id,
                    }))
    db.flush()
    dest = _destination_info(db, inv, p)
    call_note = " (owner confirmed supplier call)" if body.confirmed_supplier_call else ""
    dest_note = f" Destination: {dest['label']} [acct={dest['account_number_masked'] or '-'}, ifsc={dest['ifsc'] or '-'}, upi={dest['upi_id'] or '-'}]."
    audit_engine.log(db, user.business_id, user.email, "payment.decided",
                     f"Payment for invoice '{inv.invoice_number}' (₹{p.amount:,.2f}) {body.action}d by {user.full_name}{call_note}.{dest_note}"
                     + (f" Reason: {body.reason}" if body.reason else ""),
                     "payment", p.id, {"action": body.action, "confirmed_supplier_call": body.confirmed_supplier_call, "destination": dest})
    db.commit()
    return _out(db, p)


def veriswap_gate(db: Session, user: User, p: Payment, inv: Invoice) -> tuple[bool, str]:
    """VERISWARM: final deterministic permission check. Can only deny."""
    if user.role != "owner":
        return False, "Only the owner can execute a payment."
    if p.status != "approved":
        return False, "Payment has not been approved by the owner."
    owner_corrected = bool((inv.raw_extracted_json or {}).get("owner_corrected"))
    if inv.extraction_confidence < 0.5 and not owner_corrected:
        return False, "Low-confidence invoice has not been corrected by the owner."
    if abs(p.amount - inv.total_amount) > 0.01:
        return False, "Payment amount does not match the invoice amount."
    checks = db.scalars(select(VerificationResult).where(VerificationResult.invoice_id == inv.id)).all()
    if any(c.severity == "critical" and c.status == "failed" and c.check_name in ("duplicate", "supplier", "contradiction") for c in checks):
        # budget critical is handled separately (override may have been granted)
        budget_crit = [c for c in checks if c.check_name == "budget" and c.status == "failed"]
        non_budget = [c for c in checks if c.severity == "critical" and c.status == "failed" and c.check_name != "budget"]
        if non_budget:
            return False, "A critical verification check is failing."
        if budget_crit and not p.override_budget:
            return False, "Weekly budget is exceeded and no authorized override was recorded."
    approval = db.scalar(select(Approval).where(Approval.payment_id == p.id, Approval.action == "approve")
                         .order_by(Approval.created_at.desc()))
    if not approval:
        return False, "No owner approval found."
    # bank details unchanged since approval?
    now_snap = _bank_snapshot(db, inv)
    snap = approval.risk_snapshot or {}
    if snap.get("invoice_bank_fingerprint") and now_snap.get("registered_fingerprint") \
            and snap.get("registered_fingerprint") != now_snap.get("registered_fingerprint"):
        return False, "Supplier bank account changed after approval. Re-verify before paying."
    if snap.get("registered_account_id") and now_snap.get("registered_account_id") \
            and snap["registered_account_id"] != now_snap["registered_account_id"]:
        return False, "Supplier bank account changed after approval. Re-verify before paying."
    if snap.get("registered_upi_id") and now_snap.get("registered_upi_id") \
            and snap["registered_upi_id"] != now_snap["registered_upi_id"]:
        return False, "Supplier UPI ID changed after approval. Re-verify before paying."
    # Check remaining budget excluding this payment (no double-counting when status='approved')
    bs = budget_status(db, user.business_id, exclude_payment_id=p.id)
    if bs["configured"] and inv.total_amount > bs["remaining"] + 0.01 and not p.override_budget:
        return (
            False,
            f"Weekly budget exceeded: remaining ₹{bs['remaining']:,.2f} of ₹{bs['limit']:,.2f}, "
            f"invoice is ₹{inv.total_amount:,.2f}. No authorized budget override was recorded.",
        )
    return True, "ok"


@router.post("/payments/{pid}/simulate")
def simulate(pid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _own_payment(db, pid, user.business_id)
    inv = db.get(Invoice, p.invoice_id)
    # Idempotency: a replayed simulate returns the existing transaction, never creates a second one.
    existing = db.scalar(select(Transaction).where(Transaction.payment_id == p.id))
    if existing:
        return {"transaction": {"id": existing.id, "sandbox_txn_id": existing.sandbox_txn_id,
                                 "status": existing.status, "amount": existing.amount},
                "payment": _out(db, p), "idempotent_replay": True}
    ok, reason = veriswap_gate(db, user, p, inv)
    if not ok:
        audit_engine.log(db, user.business_id, user.email, "payment.denied_by_veriswap",
                         f"Sandbox payment for invoice '{inv.invoice_number}' DENIED by VERISWARM: {reason}",
                         "payment", p.id, {"reason": reason})
        db.commit()
        raise HTTPException(403, f"VERISWARM denied: {reason}")
    txn_id = "SBX-" + uuid.uuid4().hex[:16].upper()
    sig_src = f"{txn_id}|{p.id}|{p.amount}|sandbox-only"
    signature = hmac.new(settings.jwt_secret.encode(), sig_src.encode(), hashlib.sha256).hexdigest()
    txn = Transaction(id=new_uuid(), payment_id=p.id, sandbox_txn_id=txn_id, status="simulated_success",
                      amount=p.amount, simulated_at=utcnow(), signature=signature)
    db.add(txn)
    p.status = "simulated_success"
    inv.status = "paid_mock"
    if inv.po_id:
        from app.models.business import PurchaseOrder
        po_obj = db.get(PurchaseOrder, inv.po_id)
        if po_obj:
            po_obj.status = "closed"
    db.flush()
    dest = _destination_info(db, inv, p)
    audit_engine.log(db, user.business_id, "sandbox-engine", "payment.simulated",
                     f"SANDBOX payment simulated for invoice '{inv.invoice_number}': ₹{p.amount:,.2f} ({txn_id}) -> {dest['label']} [acct={dest['account_number_masked'] or '-'}, ifsc={dest['ifsc'] or '-'}, upi={dest['upi_id'] or '-'}]. No real money moved.",
                     "payment", p.id, {"sandbox_txn_id": txn_id, "destination": dest})
    db.commit()
    return {"transaction": {"id": txn.id, "sandbox_txn_id": txn_id, "status": txn.status, "amount": txn.amount, "destination": dest},
            "payment": _out(db, p), "sandbox": True}


def maybe_auto_pay_sandbox(db: Session, biz, inv: Invoice, ver_result: dict) -> dict | None:
    """Owner-controlled TEST MODE auto-pay for 100% clean, low-risk invoices within per-payment limit.

    Never fires if ANY check failed or warned, if confidence < 0.8, if budget is unconfigured
    or exceeded, if prompt injection flag is set, or if invoice exceeds biz.auto_pay_limit.
    """
    if not biz or not getattr(biz, "auto_pay_enabled", False):
        return None
    limit = float(getattr(biz, "auto_pay_limit", 0.0) or 0.0)
    if limit <= 0 or inv.total_amount <= 0 or inv.total_amount > limit:
        return None
    if ver_result.get("decision") != "PENDING_OWNER_APPROVAL" or ver_result.get("risk_level") != "LOW":
        return None
    checks = ver_result.get("checks") or []
    if not checks or not all(c.get("status") == "passed" for c in checks):
        return None
    if inv.extraction_confidence < 0.8:
        return None
    raw = inv.raw_extracted_json or {}
    if raw.get("injection_flag") or raw.get("total_from_fallback") or raw.get("owner_corrected"):
        return None
    # Require explicit passing supplier, bank/upi, duplicate, po_match, AND budget checks
    names = {c.get("name") for c in checks}
    if not {"supplier", "duplicate", "po_match", "budget"}.issubset(names):
        return None
    # Idempotency across ALL payments for this invoice (never double-pay!)
    existing_txn = db.scalar(
        select(Transaction).join(Payment, Transaction.payment_id == Payment.id)
        .where(Payment.invoice_id == inv.id)
    )
    if existing_txn:
        return {"id": existing_txn.id, "sandbox_txn_id": existing_txn.sandbox_txn_id,
                "status": existing_txn.status, "amount": existing_txn.amount, "idempotent_replay": True}
    p = db.scalar(select(Payment).where(Payment.invoice_id == inv.id).order_by(Payment.created_at.desc()))
    # Belt-and-suspenders live remaining budget check (excluding this payment — no double-counting)
    bs = budget_status(db, biz.id, exclude_payment_id=p.id if p else None)
    if not bs["configured"] or inv.total_amount > bs["remaining"] + 0.01:
        return None
    if not p:
        p = Payment(id=new_uuid(), business_id=biz.id, invoice_id=inv.id,
                    amount=inv.total_amount, status="pending_approval")
        db.add(p); db.flush()
    now = utcnow()
    p.status = "simulated_success"
    p.decided_by = biz.owner_id
    p.decided_at = now
    p.decision_note = f"Auto-paid in TEST MODE (clean low-risk invoice <= ₹{limit:,.2f} limit)"
    inv.status = "paid_mock"
    if inv.po_id:
        from app.models.business import PurchaseOrder
        po_obj = db.get(PurchaseOrder, inv.po_id)
        if po_obj:
            po_obj.status = "closed"
    db.add(Approval(id=new_uuid(), payment_id=p.id, action="auto_approve",
                    actor_id=biz.owner_id or "system",
                    reason=p.decision_note, risk_snapshot=_bank_snapshot(db, inv)))
    txn_id = "SBX-AUTO-" + uuid.uuid4().hex[:12].upper()
    sig_src = f"{txn_id}|{p.id}|{p.amount}|sandbox-auto"
    signature = hmac.new(settings.jwt_secret.encode(), sig_src.encode(), hashlib.sha256).hexdigest()
    txn = Transaction(id=new_uuid(), payment_id=p.id, sandbox_txn_id=txn_id,
                      status="simulated_success", amount=p.amount, simulated_at=now, signature=signature)
    db.add(txn); db.flush()
    audit_engine.log(db, biz.id, "auto-pay-rule", "payment.auto_simulated",
                     f"SANDBOX auto-payment executed for clean invoice '{inv.invoice_number}': ₹{p.amount:,.2f} ({txn_id}). TEST MODE only; no real money moved.",
                     "payment", p.id, {"sandbox_txn_id": txn_id, "auto_pay_limit": limit})
    sup = db.get(Supplier, inv.supplier_id) if inv.supplier_id else None
    dest = _destination_info(db, inv, p)
    return {
        "id": txn.id,
        "payment_id": p.id,
        "invoice_id": inv.id,
        "invoice_number": inv.invoice_number,
        "supplier_name": sup.name if sup else inv.supplier_name_raw,
        "sandbox_txn_id": txn_id,
        "status": txn.status,
        "amount": txn.amount,
        "simulated_at": now.isoformat(),
        "destination": dest,
        "auto_paid": True,
    }
