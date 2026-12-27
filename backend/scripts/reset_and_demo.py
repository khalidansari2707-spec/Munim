"""Reset a SEPARATE demo database (munim_demo.db) and run a deterministic one-week scenario.

SAFETY:
- NEVER touches munim_dev.db (explicit guard raises SystemExit if violated).
- Sandbox/mock payments only. No real money moves.
- Asserts exact expected decision & status for EVERY invoice and exits non-zero if any differs.

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\reset_and_demo.py
"""
import hashlib
import os
import sys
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

from app.api.payments import maybe_auto_pay_sandbox
from app.database.session import Base, new_uuid, utcnow
import app.models.user  # noqa: F401
from app.models.user import Business, User
from app.models.business import (
    Approval, Budget, Invoice, InvoiceItem, Payment, POItem, PurchaseOrder,
    Supplier, SupplierBankAccount, Transaction,
)
from app.engines import audit as audit_engine
from app.engines.extraction import extract_invoice, extract_text_with_eng_pass
from app.engines.verification import account_fingerprint, match_supplier, verify_invoice
from app.utils.security import hash_password


def _add_and_verify(db, biz: Business, actor: str, filename: str, data: bytes):
    text, engine_name, ocr_conf, eng_code_text = extract_text_with_eng_pass(filename, data)
    ex = extract_invoice(text, engine_name, ocr_confidence=ocr_conf, eng_code_text=eng_code_text)
    sha = hashlib.sha256(data).hexdigest()
    inv = Invoice(
        id=new_uuid(), business_id=biz.id,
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
    matched = match_supplier(db, biz.id, inv)
    if matched:
        inv.supplier_id = matched.id
    db.commit()
    res = verify_invoice(db, inv)
    if res["decision"] in ("PENDING_OWNER_APPROVAL", "REVIEW", "HOLD"):
        db.add(Payment(id=new_uuid(), business_id=biz.id, invoice_id=inv.id,
                       amount=inv.total_amount, status="pending_approval"))
    db.flush()
    auto_txn = maybe_auto_pay_sandbox(db, biz, inv, res)
    if auto_txn:
        res = {**res, "decision": "AUTO_APPROVED"}
    audit_engine.log(db, biz.id, actor, "invoice.verified",
                     f"Invoice '{inv.invoice_number}': {res['decision']} (risk {res['risk_level']}).",
                     "invoice", inv.id)
    db.commit()
    return inv, ex, res, auto_txn


def _print_items(items):
    if not items:
        print("    items: (none)")
        return
    print("    items:")
    for it in items:
        print(f"      - {it.description!r} | qty={it.quantity} | unit={it.unit_price} | total={it.line_total}")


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

    # Budget derived STRICTLY from the 3 payable invoices in this week's demo:
    clean_total = 15000.0
    hi_total = 6200.0
    mr_total = 6800.0
    budget_limit = clean_total + hi_total + mr_total  # ₹28,000 (exact fit -> ₹0 left for INV-WK-104!)
    auto_pay_limit = 16000.0  # covers clean (15k), hi (6.2k), mr (6.8k)

    rows = []
    with Session() as db:
        biz = Business(
            id=new_uuid(), name="Sharma Kirana Store (DEMO DB)", gstin="27AAECM1234F1Z5",
            address="MG Road, Pune (synthetic)", currency="INR", default_language="en",
            auto_pay_enabled=True, auto_pay_limit=auto_pay_limit,
        )
        db.add(biz); db.flush()
        owner = User(id=new_uuid(), email="demo@munim.local", password_hash=hash_password("password123"),
                     full_name="Demo Owner", role="owner", preferred_language="en", business_id=biz.id)
        biz.owner_id = owner.id
        db.add(owner); db.flush()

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

        # PO-1002: Clean English invoice (₹15,000)
        po_en = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=pac.id, po_number="PO-1002",
                              status="open", issue_date=today, expected_total=clean_total)
        # PO-1001: Hindi photo invoice (₹6,200) — matches hi_clean_photo.png PO-१००१!
        po_hi = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=pac.id, po_number="PO-1001",
                              status="open", issue_date=today, expected_total=hi_total)
        # PO-2009: Marathi photo invoice (₹6,800) — matches mr_clean_photo.png PO-२००९!
        po_mr = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=sah.id, po_number="PO-2009",
                              status="open", issue_date=today, expected_total=mr_total)
        # PO-3005: Otherwise valid invoice stopped strictly by weekly budget (₹10,000)
        po_bud = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=pac.id, po_number="PO-3005",
                               status="open", issue_date=today, expected_total=10000.0)
        db.add_all([po_en, po_hi, po_mr, po_bud]); db.flush()
        db.add_all([
            POItem(id=new_uuid(), po_id=po_en.id, description="Atta 10kg bag", quantity=25, unit_price=546.0, line_total=13650.0),
            POItem(id=new_uuid(), po_id=po_en.id, description="Sugar 1kg", quantity=25, unit_price=54.0, line_total=1350.0),
            POItem(id=new_uuid(), po_id=po_hi.id, description="आटा 10 किलो", quantity=10, unit_price=520.0, line_total=5200.0),
            POItem(id=new_uuid(), po_id=po_hi.id, description="चीनी 1 किलो", quantity=20, unit_price=50.0, line_total=1000.0),
            POItem(id=new_uuid(), po_id=po_mr.id, description="तांदूळ 25 किलो", quantity=5, unit_price=1200.0, line_total=6000.0),
            POItem(id=new_uuid(), po_id=po_mr.id, description="गूळ 1 किलो", quantity=10, unit_price=80.0, line_total=800.0),
            POItem(id=new_uuid(), po_id=po_bud.id, description="Rice 25kg bori", quantity=20, unit_price=500.0, line_total=10000.0),
        ])

        db.add(Budget(id=new_uuid(), business_id=biz.id, period="weekly", week_start=week_start,
                      limit_amount=budget_limit, is_hard_limit=True, allow_override=False))
        db.commit()

        clean_txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-WK-101
Date: {d_str}
Purchase Order No: PO-1002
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
Purchase Order No: PO-1002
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
Purchase Order No: PO-1002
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

        hi_photo = open(os.path.join(ROOT, "synthetic_data", "multilang", "hi_clean_photo.png"), "rb").read()
        mr_photo = open(os.path.join(ROOT, "synthetic_data", "multilang", "mr_clean_photo.png"), "rb").read()

        # 1. Clean English invoice -> AUTO_APPROVED & paid in TEST MODE
        i1, e1, r1, t1 = _add_and_verify(db, biz, owner.email, "wk_clean.txt", clean_txt)
        rows.append(("1_clean_paid", i1, e1, r1, "AUTO_APPROVED", "paid_mock", bool(t1)))

        # 2. Duplicate of #1 -> BLOCKED (duplicate beats budget)
        i2, e2, r2, t2 = _add_and_verify(db, biz, owner.email, "wk_dup.txt", clean_txt)
        rows.append(("2_duplicate", i2, e2, r2, "BLOCKED", "blocked", bool(t2)))

        # 3. Wrong amount (overcharged) -> HOLD (mismatch beats budget)
        i3, e3, r3, t3 = _add_and_verify(db, biz, owner.email, "wk_overcharge.txt", overcharge_txt)
        rows.append(("3_wrong_amount", i3, e3, r3, "HOLD", "on_hold", bool(t3)))

        # 4. Changed bank/UPI -> HOLD (fraud beats budget)
        i4, e4, r4, t4 = _add_and_verify(db, biz, owner.email, "wk_changed_bank.txt", changed_bank_txt)
        rows.append(("4_new_bank_upi", i4, e4, r4, "HOLD", "on_hold", bool(t4)))

        # 5. Hindi photo (raw Tesseract OCR, zero manual edits!) -> AUTO_APPROVED & paid in TEST MODE
        i5, e5, r5, t5 = _add_and_verify(db, biz, owner.email, "hi_clean_photo.png", hi_photo)
        rows.append(("5_hindi_photo", i5, e5, r5, "AUTO_APPROVED", "paid_mock", bool(t5)))

        # 6. Marathi photo (raw Tesseract OCR): honestly HOLDs if 'तांदूळ' misread as 'AGS'.
        #    Owner corrects that single garbled item -> MUST NOT auto-pay! Needs explicit owner approval -> paid in TEST MODE!
        i6, e6, r6, t6 = _add_and_verify(db, biz, owner.email, "mr_clean_photo.png", mr_photo)
        mr_initial_decision = r6["decision"]
        if r6["decision"] == "HOLD":
            for it_row in db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == i6.id)).all():
                if "ags" in it_row.description.lower():
                    it_row.description = "तांदूळ 25 किलो"
            i6.raw_extracted_json = {**(i6.raw_extracted_json or {}), "owner_corrected": True}
            db.commit()
            r6_after = verify_invoice(db, i6)
            pay6 = db.scalar(select(Payment).where(Payment.invoice_id == i6.id))
            if not pay6:
                pay6 = Payment(id=new_uuid(), business_id=biz.id, invoice_id=i6.id,
                               amount=i6.total_amount, status="pending_approval")
                db.add(pay6); db.flush()
            # HARD CHECK: owner-corrected invoice must NEVER auto-pay
            auto_attempt = maybe_auto_pay_sandbox(db, biz, i6, r6_after)
            assert auto_attempt is None, "Owner-corrected invoice MUST NOT auto-pay!"
            # Explicit owner approval + sandbox payment
            now = utcnow()
            pay6.status = "simulated_success"; pay6.decided_by = owner.id; pay6.decided_at = now
            pay6.decision_note = "Explicit owner approval after fixing 1 OCR item name"
            i6.status = "paid_mock"
            db.add(Approval(id=new_uuid(), payment_id=pay6.id, action="approve",
                            actor_id=owner.id, reason=pay6.decision_note))
            db.add(Transaction(id=new_uuid(), payment_id=pay6.id, sandbox_txn_id="SBX-DEMO-MR301",
                               status="simulated_success", amount=pay6.amount, simulated_at=now, signature="demo-mr-hmac"))
            audit_engine.log(db, biz.id, owner.email, "payment.simulated",
                             f"SANDBOX payment explicitly approved by owner for '{i6.invoice_number}': ₹{pay6.amount:,.2f} (SBX-DEMO-MR301).",
                             "payment", pay6.id)
            db.commit()
            rows.append(("6_marathi_photo", i6, e6, r6_after, "PENDING_OWNER_APPROVAL", "paid_mock", False,
                         f"initial_ocr={mr_initial_decision} -> owner fixed 1 garbled item -> auto_pay blocked -> explicit owner approve & sandbox paid"))
        else:
            rows.append(("6_marathi_photo", i6, e6, r6, "AUTO_APPROVED", "paid_mock", bool(t6), f"direct_ocr={mr_initial_decision}"))

        # 7. Valid invoice stopped STRICTLY by weekly hard budget (remaining = ₹0 < ₹10,000!)
        i7, e7, r7, t7 = _add_and_verify(db, biz, owner.email, "wk_budget.txt", valid_over_budget_txt)
        non_budget_issues = [c["name"] for c in r7["checks"] if c["name"] != "budget" and c["status"] != "passed"]
        assert non_budget_issues == [], f"Budget case must be otherwise valid, got issues: {non_budget_issues}"
        rows.append(("7_budget_stop", i7, e7, r7, "BLOCKED", "blocked", bool(t7), "non_budget_issues=[]"))

        print(f"=== MUNIM AI ONE-WEEK DEMO (DB: {os.path.basename(DEMO_DB_PATH)}, weekly budget: ₹{budget_limit:,.0f}, auto-pay limit: ₹{auto_pay_limit:,.0f}) ===")
        for entry in rows:
            label, inv, ex, res, exp_dec, exp_status, paid_flag = entry[:7]
            note = entry[7] if len(entry) > 7 else ""
            assert res["decision"] == exp_dec, f"{label}: expected decision={exp_dec}, got {res['decision']} (checks={res['checks']})"
            assert inv.status == exp_status, f"{label}: expected status={exp_status}, got {inv.status}"
            print(f"- {label:<16} inv={str(inv.invoice_number):<12} po={str(ex.po_number):<8} total=₹{inv.total_amount:,.2f} conf={ex.confidence:.2f} decision={res['decision']:<22} status={inv.status:<12} auto_paid={paid_flag}")
            if note:
                print(f"    note: {note}")
            _print_items(ex.items)
            bad = [c["message"] for c in res["checks"] if c["status"] != "passed"]
            if bad:
                for msg in bad:
                    print(f"    -> {msg}")
            else:
                print("    -> All checks passed; paid in TEST MODE sandbox.")

        print("\nALL 7 DEMO ASSERTIONS PASSED!")
        return [(e[0], e[3]["decision"], e[1].status) for e in rows]


if __name__ == "__main__":
    run_demo()
