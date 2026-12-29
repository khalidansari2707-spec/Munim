"""Invoice upload, extraction, correction, verification."""
import hashlib
import os
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.config import get_settings
from app.database.session import get_db, new_uuid
from app.engines import audit as audit_engine
from app.engines.extraction import extract_invoice, extract_text_with_eng_pass
from app.engines.verification import account_fingerprint, match_supplier, verify_invoice
from app.models.business import Invoice, InvoiceItem, Payment, PurchaseOrder, Supplier, VerificationResult
from app.models.user import User
from app.schemas.core import InvoiceFieldsUpdate

router = APIRouter(tags=["invoices"])
settings = get_settings()
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "uploads")
ALLOWED = {".pdf", ".jpg", ".jpeg", ".png", ".txt", ".json"}


def _invoice_out(db, inv: Invoice):
    items = db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id)).all()
    checks = db.scalars(select(VerificationResult).where(VerificationResult.invoice_id == inv.id)).all()
    po = db.get(PurchaseOrder, inv.po_id) if inv.po_id else None
    return {
        "id": inv.id, "invoice_number": inv.invoice_number, "status": inv.status,
        "supplier_id": inv.supplier_id, "supplier_name": inv.supplier_name_raw,
        "invoice_date": str(inv.invoice_date) if inv.invoice_date else None,
        "due_date": str(inv.due_date) if inv.due_date else None,
        "subtotal": inv.subtotal, "tax_total": inv.tax_total, "total_amount": inv.total_amount,
        "currency": inv.currency, "po_id": inv.po_id, "po_number": po.po_number if po else None,
        "extraction_confidence": inv.extraction_confidence, "file_sha256": inv.file_sha256,
        "bank_details_on_invoice": {k: v for k, v in (inv.bank_details_on_invoice or {}).items() if k != "account_number"},
        "has_bank_on_invoice": bool(
            (inv.bank_details_on_invoice or {}).get("account_fingerprint")
            or (inv.bank_details_on_invoice or {}).get("account_number")
            or (inv.bank_details_on_invoice or {}).get("upi_id")
        ),
        "items": [{"description": i.description, "quantity": i.quantity, "unit_price": i.unit_price,
                   "tax_rate": i.tax_rate, "line_total": i.line_total} for i in items],
        "checks": [{"name": c.check_name, "status": c.status, "severity": c.severity,
                    "message": c.plain_language_message, "details": c.details} for c in checks],
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
    }


def _own_invoice(db, iid, biz):
    inv = db.get(Invoice, iid)
    if not inv or inv.business_id != biz:
        raise HTTPException(404, "Invoice not found")
    return inv


@router.post("/invoices/upload", status_code=201)
async def upload_invoice(
    file: UploadFile = File(...),
    supplier_id: str | None = Form(None),
    po_id: str | None = Form(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(422, f"Unsupported file type '{ext}'. Upload PDF, JPG, PNG, TXT or JSON.")
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(422, "File too large (max 10 MB).")
    if not data:
        raise HTTPException(422, "Empty file.")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(UPLOAD_DIR, stored)
    with open(path, "wb") as f:
        f.write(data)

    sha = hashlib.sha256(data).hexdigest()
    text, engine, ocr_conf, eng_code_text = extract_text_with_eng_pass(file.filename or stored, data)
    ex = extract_invoice(text, engine, ocr_confidence=ocr_conf, eng_code_text=eng_code_text)

    inv = Invoice(
        id=new_uuid(), business_id=user.business_id, supplier_id=supplier_id,
        invoice_number=ex.invoice_number, invoice_date=ex.invoice_date, due_date=ex.due_date,
        subtotal=ex.subtotal or 0.0, tax_total=ex.tax_total or 0.0, total_amount=ex.total_amount or 0.0,
        bank_details_on_invoice={
            "account_number": ex.bank_account, "ifsc": ex.bank_ifsc, "bank_name": ex.bank_name,
            "upi_id": ex.upi_id,
            "account_fingerprint": account_fingerprint(ex.bank_account) if ex.bank_account else None,
        },
        file_path=path, file_sha256=sha, status="extracted", po_id=po_id,
        extraction_confidence=ex.confidence,
        raw_extracted_json={"po_number": ex.po_number, "injection_flag": ex.injection_flag,
                            "total_from_fallback": ex.total_from_fallback,
                            "raw_text_preview": ex.raw_text_preview, "engine": ex.engine},
        supplier_name_raw=ex.supplier_name, supplier_gstin_raw=ex.supplier_gstin,
    )
    if not ex.items and ex.subtotal is None and ex.total_amount:
        ex.subtotal = ex.total_amount
    db.add(inv); db.flush()
    for it in ex.items:
        db.add(InvoiceItem(id=new_uuid(), invoice_id=inv.id, description=it.description, quantity=it.quantity,
                           unit_price=it.unit_price, tax_rate=it.tax_rate, line_total=it.line_total))
    matched = match_supplier(db, user.business_id, inv)
    if matched and not inv.supplier_id:
        inv.supplier_id = matched.id
    db.commit(); db.refresh(inv)
    audit_engine.log(db, user.business_id, user.email, "invoice.uploaded",
                     f"Invoice '{inv.invoice_number or 'unknown'}' uploaded and read (confidence {ex.confidence:.0%}).",
                     "invoice", inv.id, {"engine": ex.engine, "sha256": sha})
    db.commit()
    return _invoice_out(db, inv)


@router.get("/invoices")
def list_invoices(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                  status: str | None = Query(None), q: str | None = Query(None)):
    stmt = select(Invoice).where(Invoice.business_id == user.business_id)
    if status:
        stmt = stmt.where(Invoice.status == status)
    rows = db.scalars(stmt.order_by(Invoice.created_at.desc())).all()
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r.invoice_number or "").lower() or ql in (r.supplier_name_raw or "").lower()]
    return [_invoice_out(db, r) for r in rows]


@router.get("/invoices/{iid}/file")
def invoice_file(iid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = _own_invoice(db, iid, user.business_id)
    if not inv.file_path or not os.path.exists(inv.file_path):
        raise HTTPException(404, "Original file not available for this invoice (seeded demo entry).")
    ext = os.path.splitext(inv.file_path)[1].lower()
    media = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
             ".jpeg": "image/jpeg", ".txt": "text/plain", ".json": "application/json"}.get(ext, "application/octet-stream")
    return FileResponse(inv.file_path, media_type=media, filename=f"invoice{ext}")


@router.get("/invoices/{iid}")
def get_invoice(iid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _invoice_out(db, _own_invoice(db, iid, user.business_id))


@router.put("/invoices/{iid}/fields")
def update_fields(iid: str, body: InvoiceFieldsUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = _own_invoice(db, iid, user.business_id)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        if k == "supplier_name":
            inv.supplier_name_raw = v
        elif k == "supplier_gstin":
            inv.supplier_gstin_raw = v
        elif k == "bank_account":
            inv.bank_details_on_invoice = {**(inv.bank_details_on_invoice or {}),
                                           "account_number": v, "account_fingerprint": account_fingerprint(v)}
        elif k == "bank_ifsc":
            inv.bank_details_on_invoice = {**(inv.bank_details_on_invoice or {}), "ifsc": v}
        elif k == "upi_id":
            inv.bank_details_on_invoice = {**(inv.bank_details_on_invoice or {}), "upi_id": v.strip().lower() if v else None}
        elif k in ("invoice_number", "invoice_date", "due_date", "subtotal", "tax_total", "total_amount", "po_id", "supplier_id"):
            setattr(inv, k, v)
    inv.raw_extracted_json = {**(inv.raw_extracted_json or {}), "owner_corrected": True}
    db.commit(); db.refresh(inv)
    audit_engine.log(db, user.business_id, user.email, "invoice.corrected",
                     f"Invoice '{inv.invoice_number}' fields corrected by owner.", "invoice", inv.id,
                     {"fields": sorted(changes.keys())})
    db.commit()
    return _invoice_out(db, inv)


@router.post("/invoices/{iid}/verify")
def verify(iid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = _own_invoice(db, iid, user.business_id)
    if inv.status == "paid_mock":
        return {"invoice": _invoice_out(db, inv), "decision": "PAID", "risk_level": "LOW",
                "checks": [], "already_paid": True}
    result = verify_invoice(db, inv)
    if result["decision"] in ("PENDING_OWNER_APPROVAL", "REVIEW", "HOLD"):
        existing = db.scalar(select(Payment).where(
            Payment.invoice_id == inv.id,
            Payment.status.in_(["pending_approval", "approved", "simulated_success"]),
        ))
        if not existing:
            db.add(Payment(id=new_uuid(), business_id=user.business_id, invoice_id=inv.id,
                           amount=inv.total_amount, status="pending_approval"))
    db.commit()
    # Owner-configured auto-pay (TEST MODE only): fires ONLY for 100% clean invoices within per-payment limit
    from app.api.payments import maybe_auto_pay_sandbox
    from app.models.user import Business
    biz = db.get(Business, user.business_id)
    auto_txn = maybe_auto_pay_sandbox(db, biz, inv, result) if biz else None
    final_decision = "AUTO_APPROVED" if auto_txn else result["decision"]
    audit_engine.log(db, user.business_id, user.email, "invoice.verified",
                     f"Invoice '{inv.invoice_number}': {final_decision} (risk {result['risk_level']}).",
                     "invoice", inv.id, {"decision": final_decision, "risk": result["risk_level"]})
    db.commit()
    pay_row = db.scalar(select(Payment).where(
        Payment.invoice_id == inv.id,
        Payment.status.in_(["pending_approval", "approved", "simulated_success"]),
    ).order_by(Payment.created_at.desc()))
    out = {"invoice": _invoice_out(db, inv), **result, "decision": final_decision}
    if pay_row:
        out["payment_id"] = pay_row.id
    if auto_txn:
        out["auto_paid"] = True
        out["transaction"] = auto_txn
    return out


@router.get("/invoices/{iid}/verification")
def get_verification(iid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = _own_invoice(db, iid, user.business_id)
    checks = db.scalars(select(VerificationResult).where(VerificationResult.invoice_id == inv.id)).all()
    return [{"name": c.check_name, "status": c.status, "severity": c.severity,
             "message": c.plain_language_message, "details": c.details} for c in checks]
