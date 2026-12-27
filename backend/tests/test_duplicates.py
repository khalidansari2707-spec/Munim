"""Task 4 tests: fallback/missing-bank HOLD, owner correction re-runs all checks,
genuine repeat order vs real/ambiguous duplicates, and cross-modality duplicates."""
import io
from datetime import date

import fitz
from PIL import Image, ImageDraw, ImageFont


def _setup_supplier_and_budget(client, hdr, budget_limit=50000):
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "status": "known",
    }).json()
    client.post(f"/suppliers/{s['id']}/bank-accounts", headers=hdr, json={
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "pacific@okaxis",
    })
    # Backdate bank effective_from so newly created test bank isn't flagged as "recently changed"
    from tests.conftest import TestingSession
    from app.models.business import SupplierBankAccount
    from datetime import timedelta
    from app.database.session import utcnow
    with TestingSession() as db:
        acct = db.query(SupplierBankAccount).filter_by(supplier_id=s["id"]).first()
        acct.effective_from = utcnow() - timedelta(days=90)
        db.commit()

    client.put("/budgets/weekly", headers=hdr, json={
        "limit_amount": budget_limit, "is_hard_limit": True, "allow_override": False,
    })
    return s


def _make_po(client, hdr, sid, po_number, item_desc="Atta 10kg bag", qty=10, price=500):
    return client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": sid, "po_number": po_number, "issue_date": str(date.today()),
        "items": [{"description": item_desc, "quantity": qty, "unit_price": price, "tax_rate": 0}],
    }).json()


def _render_invoice_image(text: str) -> bytes:
    img = Image.new("RGB", (1200, 760), "white")
    draw = ImageDraw.Draw(img)
    font = None
    for p in (r"C:\Windows\Fonts\Nirmala.ttf", r"C:\Windows\Fonts\arial.ttf"):
        try:
            font = ImageFont.truetype(p, 28)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    y = 40
    for line in text.splitlines():
        draw.text((40, y), line, fill="black", font=font)
        y += 46
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_amounts_fallback_holds(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr)
    _make_po(client, hdr, s["id"], "PO-FB-1", qty=10, price=500)
    # No explicit "Total:" label -> triggers amounts fallback
    txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-FB-1
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-FB-1
Atta 10kg bag | 10 | 500.00 | 5000.00
Amount Payable approx 5000.00
Account Number: 123456789012
IFSC: SBIN0123456
"""
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("fb.txt", txt.encode(), "text/plain")}).json()
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"
    assert any(c["name"] == "extraction_fallback" for c in v["checks"])


def test_missing_account_or_ifsc_holds(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr)
    _make_po(client, hdr, s["id"], "PO-BANK-1", qty=10, price=500)

    # 1. Missing both bank account AND UPI
    no_bank = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-NOBANK-1
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-BANK-1
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
"""
    up1 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("nobank.txt", no_bank.encode(), "text/plain")}).json()
    v1 = client.post(f"/invoices/{up1['id']}/verify", headers=hdr).json()
    assert v1["decision"] == "HOLD"

    # 2. Account number present but IFSC missing
    no_ifsc = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-NOIFSC-1
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-BANK-1
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
Account Number: 123456789012
"""
    up2 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("noifsc.txt", no_ifsc.encode(), "text/plain")}).json()
    v2 = client.post(f"/invoices/{up2['id']}/verify", headers=hdr).json()
    assert v2["decision"] == "HOLD"
    assert any(c["name"] == "bank" and c["details"].get("missing") == "ifsc" for c in v2["checks"])


def test_owner_correction_reruns_all_checks(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr, budget_limit=10000)
    _make_po(client, hdr, s["id"], "PO-CORR-1", qty=10, price=500)

    # First valid invoice (INV-ORIG-1)
    orig_txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-ORIG-1
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-CORR-1
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
"""
    up_orig = client.post("/invoices/upload", headers=hdr,
                          files={"file": ("orig.txt", orig_txt.encode(), "text/plain")}).json()
    client.post(f"/invoices/{up_orig['id']}/verify", headers=hdr)

    # Upload an incomplete invoice
    incomplete = "From: Pacific Wholesale Foods\nTotal: 5000.00\n"
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("inc.txt", incomplete.encode(), "text/plain")}).json()

    # Correct to changed bank + changed UPI -> re-verify MUST catch both and HOLD
    client.put(f"/invoices/{up['id']}/fields", headers=hdr, json={
        "invoice_number": "INV-CORR-NEW", "invoice_date": str(date.today()),
        "total_amount": 5000.0, "subtotal": 5000.0,
        "bank_account": "999888777666", "bank_ifsc": "HDFC0009999", "upi_id": "fraud@ybl",
    })
    v_bank = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v_bank["decision"] == "HOLD"
    assert any(c["name"] == "bank" and c["status"] == "failed" for c in v_bank["checks"])
    assert any(c["name"] == "upi" and c["status"] == "failed" for c in v_bank["checks"])

    # Correct to over-budget amount -> mismatch takes priority (HOLD), AND budget check MUST fail
    client.put(f"/invoices/{up['id']}/fields", headers=hdr, json={
        "total_amount": 25000.0, "subtotal": 25000.0,
        "bank_account": "123456789012", "bank_ifsc": "SBIN0123456", "upi_id": "pacific@okaxis",
    })
    v_bud = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v_bud["decision"] == "HOLD"
    assert any(c["name"] == "budget" and c["status"] == "failed" for c in v_bud["checks"])

    # Correct to duplicate invoice number -> re-verify MUST BLOCK (duplicate beats budget/mismatch)
    client.put(f"/invoices/{up['id']}/fields", headers=hdr, json={
        "invoice_number": "INV-ORIG-1", "total_amount": 5000.0, "subtotal": 5000.0,
    })
    v_dup = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v_dup["decision"] == "BLOCKED"
    assert any(c["name"] == "duplicate" and c["status"] == "failed" for c in v_dup["checks"])


def test_genuine_repeat_order_not_blocked(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr, budget_limit=50000)
    _make_po(client, hdr, s["id"], "PO-REP-1", qty=10, price=500)
    _make_po(client, hdr, s["id"], "PO-REP-2", qty=10, price=500)

    def make_inv(inv_no, po_no):
        return f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: {inv_no}
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: {po_no}
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
"""
    up1 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("rep1.txt", make_inv("INV-REP-1", "PO-REP-1").encode(), "text/plain")}).json()
    v1 = client.post(f"/invoices/{up1['id']}/verify", headers=hdr).json()
    assert v1["decision"] == "PENDING_OWNER_APPROVAL"

    # Same supplier, SAME amount (5000), SAME date — NEW invoice # AND NEW PO
    up2 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("rep2.txt", make_inv("INV-REP-2", "PO-REP-2").encode(), "text/plain")}).json()
    v2 = client.post(f"/invoices/{up2['id']}/verify", headers=hdr).json()
    assert v2["decision"] == "PENDING_OWNER_APPROVAL"
    assert any(c["name"] == "duplicate" and c["status"] == "passed" for c in v2["checks"])


def test_ambiguous_repeat_order_holds(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr, budget_limit=50000)
    _make_po(client, hdr, s["id"], "PO-AMB-1", qty=10, price=500)

    def make_inv(inv_no, po_line):
        return f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: {inv_no}
Date: {date.today().strftime('%d-%m-%Y')}
{po_line}
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
"""
    up1 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("amb1.txt", make_inv("INV-AMB-1", "Purchase Order No: PO-AMB-1").encode(), "text/plain")}).json()
    client.post(f"/invoices/{up1['id']}/verify", headers=hdr)

    # New invoice # but SAME PO (same supplier, amount, date) -> ambiguous -> HOLD (never auto-BLOCKED!)
    up2 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("amb2.txt", make_inv("INV-AMB-2", "Purchase Order No: PO-AMB-1").encode(), "text/plain")}).json()
    v2 = client.post(f"/invoices/{up2['id']}/verify", headers=hdr).json()
    assert v2["decision"] == "HOLD"
    assert any(c["name"] == "duplicate" and c["status"] == "warning" for c in v2["checks"])


def test_cross_modality_duplicate_photo_and_scan_blocked(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr, budget_limit=50000)
    _make_po(client, hdr, s["id"], "PO-XM-1", qty=10, price=500)

    inv_text = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-XM-101
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-XM-1
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
"""
    # 1. Original typed TXT upload
    up1 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("orig.txt", inv_text.encode(), "text/plain")}).json()
    v1 = client.post(f"/invoices/{up1['id']}/verify", headers=hdr).json()
    assert v1["decision"] == "PENDING_OWNER_APPROVAL"

    # 2. Same invoice sent again as a PNG photo (different file_sha256!)
    png_bytes = _render_invoice_image(inv_text)
    up_png = client.post("/invoices/upload", headers=hdr,
                         files={"file": ("photo_rescan.png", png_bytes, "image/png")}).json()
    assert up_png["file_sha256"] != up1["file_sha256"]
    v_png = client.post(f"/invoices/{up_png['id']}/verify", headers=hdr).json()
    assert v_png["decision"] == "BLOCKED"
    assert any(c["name"] == "duplicate" and c["status"] == "failed" for c in v_png["checks"])

    # 3. Same invoice sent again as a scanned PDF (different file_sha256!)
    doc = fitz.open()
    page = doc.new_page(width=612, height=400)
    page.insert_image(page.rect, stream=png_bytes)
    pdf_bytes = doc.tobytes()
    doc.close()
    up_pdf = client.post("/invoices/upload", headers=hdr,
                         files={"file": ("scan_rescan.pdf", pdf_bytes, "application/pdf")}).json()
    assert up_pdf["file_sha256"] != up1["file_sha256"]
    v_pdf = client.post(f"/invoices/{up_pdf['id']}/verify", headers=hdr).json()
    assert v_pdf["decision"] == "BLOCKED"
    assert any(c["name"] == "duplicate" and c["status"] == "failed" for c in v_pdf["checks"])


def test_missing_invoice_number_holds(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr, budget_limit=50000)
    _make_po(client, hdr, s["id"], "PO-NOINV-1", qty=10, price=500)
    txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-NOINV-1
Atta 10kg bag | 10 | 500.00 | 5000.00
Subtotal: 5000.00
Total: 5000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
"""
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("no_inv_no.txt", txt.encode(), "text/plain")}).json()
    assert up["invoice_number"] is None
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"
    assert any(c["name"] == "extraction" and c["status"] == "failed" and "invoice number" in c["message"].lower() for c in v["checks"])


def test_wrong_but_existing_po_holds(client, registered):
    """If OCR returns a WRONG but existing PO number, items/amounts won't match -> MUST HOLD."""
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = _setup_supplier_and_budget(client, hdr, budget_limit=50000)
    # PO-1001 is for Atta 10kg bag x 25 @ 546 = 13,650
    _make_po(client, hdr, s["id"], "PO-1001", item_desc="Atta 10kg bag", qty=25, price=546)
    # PO-2002 is for Sugar 1kg x 10 @ 50 = 500
    _make_po(client, hdr, s["id"], "PO-2002", item_desc="Sugar 1kg", qty=10, price=50)

    # Invoice actually contains Sugar 1kg x 10 = 500, but OCR misread PO as existing PO-1001
    txt = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-WRONGPO-1
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-1001
Sugar 1kg | 10 | 50.00 | 500.00
Subtotal: 500.00
Total: 500.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
"""
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("wrong_po.txt", txt.encode(), "text/plain")}).json()
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"
    assert any(c["name"] == "po_match" and c["status"] == "failed" for c in v["checks"])
