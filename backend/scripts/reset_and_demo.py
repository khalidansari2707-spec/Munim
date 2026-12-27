"""Reset a SEPARATE demo database (munim_demo.db) and run a deterministic one-week scenario.

SAFETY:
- NEVER touches munim_dev.db (explicit guard raises SystemExit if violated).
- Sandbox/mock payments only. No real money moves.

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\reset_and_demo.py
"""
import hashlib
import os
import sys
import uuid
from datetime import timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND = os.path.join(ROOT, "backend")
sys.path.insert(0, BACKEND)

DEMO_DB_PATH = os.path.abspath(os.path.join(BACKEND, "munim_demo.db"))
DEV_DB_PATH = os.path.abspath(os.path.join(BACKEND, "munim_dev.db"))

# Hard safety guard: NEVER reset munim_dev.db
if os.path.normcase(DEMO_DB_PATH) == os.path.normcase(DEV_DB_PATH) or DEMO_DB_PATH.lower().endswith("munim_dev.db"):
    raise SystemExit("SAFETY ABORT: reset_and_demo.py refuses to touch munim_dev.db!")

os.environ["DATABASE_URL"] = f"sqlite:///{DEMO_DB_PATH.replace(os.sep, '/')}"

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.session import Base, new_uuid, utcnow
import app.models.user  # noqa: F401
from app.models.user import Business, User
from app.models.business import (
    Approval, Budget, Invoice, InvoiceItem, Payment, POItem, PurchaseOrder,
    Supplier, SupplierBankAccount, Transaction,
)
from app.engines import audit as audit_engine
from app.engines.extraction import extract_invoice, extract_text_with_confidence
from app.engines.verification import account_fingerprint, match_supplier, verify_invoice
from app.utils.security import hash_password


def _add_and_verify(db, biz_id: str, actor: str, filename: str, data: bytes):
    text, engine_name, ocr_conf = extract_text_with_confidence(filename, data)
    ex = extract_invoice(text, engine_name, ocr_confidence=ocr_conf)
    sha = hashlib.sha256(data).hexdigest()
    inv = Invoice(
        id=new_uuid(), business_id=biz_id,
        invoice_number=ex.invoice_number, invoice_date=ex.invoice_date, due_date=ex.due_date,
        subtotal=ex.subtotal or 0.0, tax_total=ex.tax_total or 0.0, total_amount=ex.total_amount or 0.0,
        bank_details_on_invoice={
            "account_number": ex.bank_account, "ifsc": ex.bank_ifsc, "bank_name": ex.bank_name,
            "upi_id": ex.upi_id,
            "account_fingerprint": account_fingerprint(ex.bank_account) if ex.bank_account else None,
        },
        file_path=None, file_sha256=sha, status="extracted",
        extraction_confidence=ex.confidence,
        raw_extracted_json={
            "po_number": ex.po_number, "injection_flag": ex.injection_flag,
            "total_from_fallback": ex.total_from_fallback,
            "raw_text_preview": ex.raw_text_preview, "engine": ex.engine,
        },
        supplier_name_raw=ex.supplier_name, supplier_gstin_raw=ex.supplier_gstin,
    )
    db.add(inv); db.flush()
    for it in ex.items:
        db.add(InvoiceItem(
            id=new_uuid(), invoice_id=inv.id, description=it.description,
            quantity=it.quantity, unit_price=it.unit_price, tax_rate=it.tax_rate, line_total=it.line_total,
        ))
    matched = match_supplier(db, biz_id, inv)
    if matched:
        inv.supplier_id = matched.id
    db.commit()
    res = verify_invoice(db, inv)
    if res["decision"] in ("PENDING_OWNER_APPROVAL", "REVIEW", "HOLD"):
        db.add(Payment(id=new_uuid(), business_id=biz_id, invoice_id=inv.id,
                       amount=inv.total_amount, status="pending_approval"))
    audit_engine.log(db, biz_id, actor, "invoice.verified",
                     f"Invoice '{inv.invoice_number}': {res['decision']} (risk {res['risk_level']}).",
                     "invoice", inv.id)
    db.commit()
    return inv, ex, res


def run_demo():
    # Reset ONLY munim_demo.db
    if os.path.exists(DEMO_DB_PATH):
        os.remove(DEMO_DB_PATH)
    engine = create_engine(f"sqlite:///{DEMO_DB_PATH.replace(os.sep, '/')}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    today = utcnow().date()
    d_str = today.strftime("%d-%m-%Y")
    week_start = today - timedelta(days=today.weekday())

    # Totals used to compute the weekly budget deterministically
    clean_total = 15000.0
    mr_total = 6800.0
    budget_limit = clean_total + mr_total  # ₹21,800 (so clean ₹15,000 paid leaves ₹6,800 < ₹10,000!)

    summary = []
    with Session() as db:
        biz = Business(id=new_uuid(), name="Sharma Kirana Store (DEMO DB)", gstin="27AAECM1234F1Z5",
                       address="MG Road, Pune (synthetic)", currency="INR", default_language="en")
        db.add(biz); db.flush()
        owner = User(id=new_uuid(), email="demo@munim.local", password_hash=hash_password("password123"),
                     full_name="Demo Owner", role="owner", preferred_language="en", business_id=biz.id)
        biz.owner_id = owner.id
        db.add(owner); db.flush()

        # Suppliers with versioned bank + UPI (backdated 90 days)
        old_ts = utcnow() - timedelta(days=90)
        pac = Supplier(id=new_uuid(), business_id=biz.id, name="Pacific Wholesale Foods",
                       gstin="27AAKCP5678A1Z2", status="known", trust_score=90, created_by=owner.id)
        sah = Supplier(id=new_uuid(), business_id=biz.id, name="सह्याद्री धान्य व्यापारी",
                       gstin="27AAECS3010K1Z9", status="known", trust_score=85, created_by=owner.id)
        db.add_all([pac, sah]); db.flush()
        db.add(SupplierBankAccount(
            id=new_uuid(), supplier_id=pac.id, account_holder=pac.name, bank_name="Synthetic Bank",
            account_number_masked="****9012", account_fingerprint=account_fingerprint("123456789012"),
            ifsc="SBIN0123456", upi_id="pacific@okaxis", is_active=True,
            verified_at=old_ts, verified_by=owner.id, effective_from=old_ts,
        ))
        db.add(SupplierBankAccount(
            id=new_uuid(), supplier_id=sah.id, account_holder=sah.name, bank_name="Synthetic Bank",
            account_number_masked="****1098", account_fingerprint=account_fingerprint("987654321098"),
            ifsc="HDFC0001234", upi_id="sahyadri@okhdfcbank", is_active=True,
            verified_at=old_ts, verified_by=owner.id, effective_from=old_ts,
        ))

        # POs
        po1 = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=pac.id, po_number="PO-1001",
                            status="open", issue_date=today, expected_total=15000.0)
        po2 = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=sah.id, po_number="PO-2009",
                            status="open", issue_date=today, expected_total=6800.0)
        po3 = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=pac.id, po_number="PO-3005",
                            status="open", issue_date=today, expected_total=10000.0)
        db.add_all([po1, po2, po3]); db.flush()
        db.add_all([
            POItem(id=new_uuid(), po_id=po1.id, description="Atta 10kg bag", quantity=25, unit_price=546.0, line_total=13650.0),
            POItem(id=new_uuid(), po_id=po1.id, description="Sugar 1kg", quantity=25, unit_price=54.0, line_total=1350.0),
            POItem(id=new_uuid(), po_id=po2.id, description="तांदूळ 25 किलो", quantity=5, unit_price=1200.0, line_total=6000.0),
            POItem(id=new_uuid(), po_id=po2.id, description="गूळ 1 किलो", quantity=10, unit_price=80.0, line_total=800.0),
            POItem(id=new_uuid(), po_id=po3.id, description="Rice 25kg bori", quantity=20, unit_price=500.0, line_total=10000.0),
        ])

        db.add(Budget(id=new_uuid(), business_id=biz.id, period="weekly", week_start=week_start,
                      limit_amount=budget_limit, is_hard_limit=True, allow_override=False))
        db.commit()

        clean_txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-WK-101
Date: {d_str}
Purchase Order No: PO-1001
Atta 10kg bag | 25 | 546.00 | 13650.00
Sugar 1kg | 25 | 54.00 | 1350.00
Subtotal: 15000.00
Total: 15000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
""".encode("utf-8")

        overcharge_txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-WK-102
Date: {d_str}
Purchase Order No: PO-1001
Atta 10kg bag | 25 | 700.00 | 17500.00
Sugar 1kg | 25 | 54.00 | 1350.00
Subtotal: 18850.00
Total: 18850.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
""".encode("utf-8")

        changed_bank_txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-WK-103
Date: {d_str}
Purchase Order No: PO-1001
Atta 10kg bag | 25 | 546.00 | 13650.00
Sugar 1kg | 25 | 54.00 | 1350.00
Subtotal: 15000.00
Total: 15000.00
Account Number: 999888777666
IFSC: HDFC0009999
UPI ID: attacker@okhdfcbank
""".encode("utf-8")

        valid_over_budget_txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-WK-104
Date: {d_str}
Purchase Order No: PO-3005
Rice 25kg bori | 20 | 500.00 | 10000.00
Subtotal: 10000.00
Total: 10000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
""".encode("utf-8")

        hi_photo_path = os.path.join(ROOT, "synthetic_data", "multilang", "hi_clean_photo.png")
        mr_photo_path = os.path.join(ROOT, "synthetic_data", "multilang", "mr_clean_photo.png")
        hi_photo = open(hi_photo_path, "rb").read()
        mr_photo = open(mr_photo_path, "rb").read()

        # 1. Clean invoice -> approve -> sandbox paid
        inv1, _ex1, r1 = _add_and_verify(db, biz.id, owner.email, "wk_clean.txt", clean_txt)
        pay1 = db.scalar(select(Payment).where(Payment.invoice_id == inv1.id))
        if r1["decision"] == "PENDING_OWNER_APPROVAL" and pay1:
            pay1.status = "approved"; pay1.decided_by = owner.id; pay1.decided_at = utcnow()
            inv1.status = "approved"
            db.add(Approval(id=new_uuid(), payment_id=pay1.id, action="approve", actor_id=owner.id, reason="Demo clean approval"))
            db.add(Transaction(id=new_uuid(), payment_id=pay1.id, sandbox_txn_id="SBX-DEMO-WK101",
                               status="simulated_success", amount=pay1.amount, simulated_at=utcnow(), signature="demo-hmac"))
            pay1.status = "simulated_success"; inv1.status = "paid_mock"
            db.commit()
        summary.append(("1_clean_paid", inv1.invoice_number, r1["decision"], "PAID_SANDBOX" if inv1.status == "paid_mock" else inv1.status,
                        [c["message"] for c in r1["checks"] if c["status"] != "passed"] or ["All checks passed; sandbox paid (₹15,000)."]))

        # 2. Duplicate of #1 -> BLOCKED
        inv2, _ex2, r2 = _add_and_verify(db, biz.id, owner.email, "wk_dup.txt", clean_txt)
        summary.append(("2_duplicate", inv2.invoice_number, r2["decision"], inv2.status,
                        [c["message"] for c in r2["checks"] if c["status"] != "passed"]))

        # 3. Wrong amount (overcharged) -> HOLD
        inv3, _ex3, r3 = _add_and_verify(db, biz.id, owner.email, "wk_overcharge.txt", overcharge_txt)
        summary.append(("3_wrong_amount", inv3.invoice_number, r3["decision"], inv3.status,
                        [c["message"] for c in r3["checks"] if c["status"] != "passed"]))

        # 4. Changed bank/UPI details -> HOLD
        inv4, _ex4, r4 = _add_and_verify(db, biz.id, owner.email, "wk_changed_bank.txt", changed_bank_txt)
        summary.append(("4_new_bank_upi", inv4.invoice_number, r4["decision"], inv4.status,
                        [c["message"] for c in r4["checks"] if c["status"] != "passed"]))

        # 5. Hindi photo (real Tesseract OCR)
        inv5, ex5, r5 = _add_and_verify(db, biz.id, owner.email, "hi_clean_photo.png", hi_photo)
        summary.append(("5_hindi_photo", inv5.invoice_number, r5["decision"], inv5.status,
                        [f"OCR po={ex5.po_number} total={ex5.total_amount}"] + [c["message"] for c in r5["checks"] if c["status"] != "passed"]))

        # 6. Marathi photo (real Tesseract OCR)
        inv6, ex6, r6 = _add_and_verify(db, biz.id, owner.email, "mr_clean_photo.png", mr_photo)
        summary.append(("6_marathi_photo", inv6.invoice_number, r6["decision"], inv6.status,
                        [f"OCR po={ex6.po_number} total={ex6.total_amount}"] + [c["message"] for c in r6["checks"] if c["status"] != "passed"]))

        # 7. Valid invoice stopped strictly by weekly budget (all other checks PASSED!)
        inv7, _ex7, r7 = _add_and_verify(db, biz.id, owner.email, "wk_budget.txt", valid_over_budget_txt)
        non_budget_bad = [c["name"] for c in r7["checks"] if c["name"] != "budget" and c["status"] != "passed"]
        summary.append(("7_budget_stop", inv7.invoice_number, r7["decision"], inv7.status,
                        [f"non_budget_issues={non_budget_bad}"] + [c["message"] for c in r7["checks"] if c["status"] != "passed"]))

    print(f"=== MUNIM AI ONE-WEEK DEMO (DB: {os.path.basename(DEMO_DB_PATH)}, weekly budget: ₹{budget_limit:,.0f}) ===")
    for label, inv_no, decision, status, reasons in summary:
        print(f"- {label:<16} inv={inv_no:<12} decision={decision:<24} status={status}")
        for msg in reasons:
            print(f"    -> {msg}")
    return [(x[0], x[2]) for x in summary]


if __name__ == "__main__":
    run_demo()
