"""Demo seed: `python -m app.seed` (idempotent). All data synthetic."""
import hashlib
import os
from datetime import date, timedelta

from sqlalchemy import select

from app.database.session import Base, SessionLocal, engine, new_uuid
import app.models.user  # noqa: F401
from app.models.business import (
    Budget, Customer, Expense, Invoice, InvoiceItem, Payment, POItem, PurchaseOrder, Sale,
    Supplier, SupplierBankAccount, Transaction,
)
from app.engines import audit as audit_engine
from app.models.user import Business, User
from app.utils.security import hash_password
from app.engines.verification import account_fingerprint, verify_invoice
from app.database.session import utcnow

DEMO_EMAIL = "demo@munim.local"
DEMO_PASSWORD = "password123"


def run():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.email == DEMO_EMAIL)):
            print("Seed already present (demo@munim.local). Nothing to do.")
            return
        today = utcnow().date()
        biz = Business(id=new_uuid(), name="Sharma Kirana Store (Demo)", gstin="27AAECM1234F1Z5",
                       address="MG Road, Pune (synthetic)", currency="INR", default_language="en")
        db.add(biz); db.flush()
        owner = User(id=new_uuid(), email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD),
                     full_name="Demo Owner", role="owner", preferred_language="en", business_id=biz.id)
        staff = User(id=new_uuid(), email="staff@munim.local", password_hash=hash_password(DEMO_PASSWORD),
                     full_name="Demo Staff", role="staff", preferred_language="hi", business_id=biz.id)
        biz.owner_id = owner.id
        db.add_all([owner, staff]); db.flush()

        week_start = today - timedelta(days=today.weekday())
        db.add(Budget(id=new_uuid(), business_id=biz.id, period="weekly", week_start=week_start,
                      limit_amount=30000, is_hard_limit=True, allow_override=False))

        supplier_specs = [
            ("Pacific Wholesale Foods", "27AAKCP5678A1Z2", "9812345670", "123456789012", "SBIN0123456", "pacific@okaxis", 90),
            ("National Dairy Supplies", "27AAECN9012B1Z3", "9822345671", "223456789012", "HDFC0123456", "nationaldairy@okhdfcbank", 85),
            ("Golden Grain Traders", "27AAFCG3456C1Z4", "9832345672", "323456789012", "ICIC0123456", "goldengrain@okicici", 80),
            ("Fresh Vegetable Mart", "27AAHFV7890D1Z5", "9842345673", "423456789012", "PUNB0123456", "freshveg@ybl", 75),
            ("Metro Household Goods", None, "9852345674", "523456789012", "SBIN0654321", "metrogoods@oksbi", 40),
            ("Sunrise Oil Mills", "27AAHSO1357E1Z6", "9862345675", "623456789012", "KKBK0123456", "sunriseoil@okaxis", 88),
            ("Classic Tea Traders", "27AAECT2468F1Z7", "9872345676", "723456789012", "BARB0123456", "classictea@upi", 70),
            ("City Stationery Hub", None, "9882345677", "823456789012", "SBIN0987654", "citystat@ybl", 20),
        ]
        suppliers = {}
        for i, (name, gstin, phone, acct, ifsc, upi_id, trust) in enumerate(supplier_specs):
            s = Supplier(id=new_uuid(), business_id=biz.id, name=name, gstin=gstin, phone=phone,
                         status="known" if i < 4 else "new", trust_score=trust, created_by=owner.id)
            db.add(s); db.flush()
            db.add(SupplierBankAccount(id=new_uuid(), supplier_id=s.id, account_holder=name,
                                       bank_name="Synthetic Bank", account_number_masked="****" + acct[-4:],
                                       account_fingerprint=account_fingerprint(acct), ifsc=ifsc, upi_id=upi_id,
                                       is_active=True, verified_at=utcnow(), verified_by=owner.id,
                                       effective_from=utcnow() - timedelta(days=90)))
            suppliers[name] = s
        db.flush()

        for cname, bal in [("Ramesh Gupta (udhaar)", 12400), ("Sunita Pawar", 3200), ("Hotel Annapurna", 28650),
                           ("Imran Sheikh", 750), ("Lakshmi Stores", 9800)]:
            db.add(Customer(id=new_uuid(), business_id=biz.id, name=cname, phone="9000000001", balance=bal))

        # 8 weeks of sales/expenses (deterministic)
        cats = ["rent", "electricity", "transport", "other", "salary"]
        for w in range(8):
            d = today - timedelta(days=w * 7 + 2)
            sale_amt = 38000 + w * 700
            sale_profit = round(sale_amt * 0.22, 2)
            db.add(Sale(id=new_uuid(), business_id=biz.id, txn_date=d, category="retail",
                        amount=sale_amt, profit=sale_profit, party="Retail counter", payment_mode="upi"))
            for j, c in enumerate(cats):
                db.add(Expense(id=new_uuid(), business_id=biz.id, txn_date=d - timedelta(days=j),
                               category=c, amount=900 + w * 120 + j * 250, party=c, payment_mode="bank"))

        pac = suppliers["Pacific Wholesale Foods"]
        po = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=pac.id, po_number="PO-1001",
                           status="open", issue_date=today, expected_total=15000)
        db.add(po); db.flush()
        db.add(POItem(id=new_uuid(), po_id=po.id, description="Atta 10kg bag", sku="ATTA10", quantity=25,
                      unit_price=520, tax_rate=5, line_total=13650))
        db.add(POItem(id=new_uuid(), po_id=po.id, description="Sugar 1kg", sku="SUG001", quantity=25,
                      unit_price=54, tax_rate=0, line_total=1350))
        db.commit()

        def make_invoice(number, total_text_items, bank_acct, ifsc, supplier_name, gstin, total, dt,
                         supplier_obj=None, po_number="PO-1001", sha_tag=""):
            items_total = sum(i[3] for i in total_text_items)
            inv = Invoice(
                id=new_uuid(), business_id=biz.id, supplier_id=None if supplier_obj == "NONE" else (supplier_obj or pac).id,
                invoice_number=number,
                invoice_date=dt, subtotal=items_total, tax_total=0, total_amount=total,
                bank_details_on_invoice={"account_number": bank_acct,
                                         "account_fingerprint": account_fingerprint(bank_acct), "ifsc": ifsc},
                file_path=None, file_sha256=hashlib.sha256((number + sha_tag).encode()).hexdigest(),
                status="extracted", supplier_name_raw=supplier_name, supplier_gstin_raw=gstin,
                extraction_confidence=1.0, raw_extracted_json={"po_number": po_number})
            db.add(inv); db.flush()
            for desc, qty, price, lt in total_text_items:
                db.add(InvoiceItem(id=new_uuid(), invoice_id=inv.id, description=desc, quantity=qty,
                                   unit_price=price, tax_rate=0, line_total=lt))
            db.commit()
            res = verify_invoice(db, inv)
            if res["decision"] in ("PENDING_OWNER_APPROVAL", "REVIEW", "HOLD"):
                db.add(Payment(id=new_uuid(), business_id=biz.id, invoice_id=inv.id,
                               amount=inv.total_amount, status="pending_approval"))
            audit_engine.log(db, biz.id, "seed", "invoice.verified",
                             f"Invoice '{number}': {res['decision']} (risk {res['risk_level']}).", "invoice", inv.id)
            db.commit()
            print(f"seed invoice {number}: {res['decision']} risk={res['risk_level']}")
            return inv

        # 1 clean invoice matching PO (total = 13650+1350 = 15000, tax ignored in items to match PO totals)
        make_invoice("INV-1001", [("Atta 10kg bag", 25, 520, 13650), ("Sugar 1kg", 25, 54, 1350)],
                     "123456789012", "SBIN0123456", "Pacific Wholesale Foods", "27AAKCP5678A1Z2", 15000, today)

        # 2 already mock-paid this week (dairy PO) -> budget used ₹8,000 of ₹30,000
        dairy = suppliers["National Dairy Supplies"]
        po2 = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=dairy.id, po_number="PO-2002",
                            status="closed", issue_date=today, expected_total=8000)
        db.add(po2); db.flush()
        db.add(POItem(id=new_uuid(), po_id=po2.id, description="Rice 25kg bori", sku="RICE25", quantity=20,
                      unit_price=400, tax_rate=0, line_total=8000))
        db.commit()
        paid_inv = make_invoice("INV-2001", [("Rice 25kg bori", 20, 400, 8000)],
                                "223456789012", "HDFC0123456", "National Dairy Supplies", "27AAECN9012B1Z3",
                                8000, today, supplier_obj=dairy, po_number="PO-2002")
        pay = db.scalar(select(Payment).where(Payment.invoice_id == paid_inv.id))
        if pay:
            pay.status = "simulated_success"; pay.decided_by = owner.id; pay.decided_at = utcnow()
            paid_inv.status = "paid_mock"
            db.add(Transaction(id=new_uuid(), payment_id=pay.id, sandbox_txn_id="SBX-DEMO2001",
                               status="simulated_success", amount=8000, simulated_at=utcnow(), signature="seed-demo-signature"))
            db.commit()

        # 3 overcharged vs PO -> REVIEW with diff
        make_invoice("INV-1002", [("Atta 10kg bag", 25, 700, 17500), ("Sugar 1kg", 25, 54, 1350)],
                     "123456789012", "SBIN0123456", "Pacific Wholesale Foods", "27AAKCP5678A1Z2", 18850, today)
        # 4 changed bank on invoice -> HOLD
        make_invoice("INV-1003", [("Atta 10kg bag", 25, 520, 13650), ("Sugar 1kg", 25, 54, 1350)],
                     "999888777666", "HDFC9999999", "Pacific Wholesale Foods", "27AAKCP5678A1Z2", 15000, today)
        # 5 unknown supplier -> HOLD
        make_invoice("INV-3001", [("Atta 10kg bag", 10, 520, 5200)],
                     "111222333444", "SBIN0111222", "Mystery Traders XYZ", "27AAKZZ9999Z1Z1",
                     5200, today, supplier_obj="NONE", po_number="")
        # 6 duplicate of INV-1001 (re-scan) -> BLOCKED
        make_invoice("INV-1001", [("Atta 10kg bag", 25, 520, 13650), ("Sugar 1kg", 25, 54, 1350)],
                     "123456789012", "SBIN0123456", "Pacific Wholesale Foods", "27AAKCP5678A1Z2",
                     15000, today, sha_tag="-rescan")
        audit_engine.log(db, biz.id, "seed", "seed.loaded", "Demo data loaded: 8 suppliers, scenario invoices, 8 weeks books.", "business", biz.id)
        db.commit()
        # sample files for upload demo
        _write_samples()
        print(f"Seed done. Login: {DEMO_EMAIL} / {DEMO_PASSWORD} (owner), staff@munim.local / {DEMO_PASSWORD} (staff)")
    finally:
        db.close()


def _write_samples():
    out = os.path.join(os.path.dirname(__file__), "..", "..", "synthetic_data", "samples")
    os.makedirs(out, exist_ok=True)
    txt = (
        "From: Pacific Wholesale Foods\nGSTIN: 27AAKCP5678A1Z2\nInvoice No: INV-1001\nDate: "
        f"{utcnow().date().strftime('%d-%m-%Y')}\nPurchase Order No: PO-1001\n"
        "Atta 10kg bag | 25 | 546.00 | 13650.00\nSugar 1kg | 25 | 54.00 | 1350.00\n"
        "Subtotal: 15000.00\nGST: 0.00\nTotal: 15000.00\nAccount Number: 123456789012\nIFSC: SBIN0123456\nBank: Synthetic Bank\n"
    )
    with open(os.path.join(out, "clean_invoice.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    try:
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((40, 40), txt)
        doc.save(os.path.join(out, "clean_invoice.pdf"))
    except Exception as e:
        print(f"(PyMuPDF sample PDF skipped: {e})")


if __name__ == "__main__":
    run()
