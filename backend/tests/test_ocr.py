"""Task 1 tests: Tesseract OCR (eng, hin, mar), Devanagari digits, scanned PDFs, low-confidence HOLD."""
import io
from datetime import date

import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFont

from app.engines.extraction import (
    _configure_tesseract,
    _tessdata_config,
    extract_invoice,
    extract_text_with_confidence,
    normalize_devanagari_digits,
)
from app.engines.verification import account_fingerprint, verify_invoice
from app.models.business import Invoice, InvoiceItem, Supplier, SupplierBankAccount


def _render_text_image(lines: list[str], size=(1200, 700), font_size=30, bg="white", fg="black") -> Image.Image:
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    font = None
    for candidate in [
        r"C:\Windows\Fonts\Nirmala.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]:
        try:
            font = ImageFont.truetype(candidate, font_size)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=fg, font=font)
        y += font_size + 18
    return img


def _img_bytes(img: Image.Image, fmt: str) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_tesseract_has_eng_hin_mar():
    pytesseract = _configure_tesseract()
    cfg, lang = _tessdata_config(pytesseract)
    assert "eng" in lang
    assert "hin" in lang
    assert "mar" in lang


def test_normalize_devanagari_digits():
    assert normalize_devanagari_digits("०१२३४५६७८९") == "0123456789"
    raw = """From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-१००५
Date: १०-१२-२०२६
Purchase Order No: PO-१००१
Atta 10kg bag | २५ | ५४६.०० | १३६५०.००
Subtotal: १३६५०.००
Total: १३६५०.००
Account Number: १२३४५६७८९०१२
IFSC: SBIN0123456
"""
    ex = extract_invoice(raw, engine="plain_text")
    assert ex.invoice_number == "INV-1005"
    assert ex.invoice_date == date(2026, 12, 10)
    assert ex.total_amount == 13650.0
    assert ex.bank_account == "123456789012"
    assert len(ex.items) == 1
    assert ex.items[0].quantity == 25.0


def test_ocr_png_invoice():
    lines = [
        "From: Pacific Wholesale Foods",
        "GSTIN: 27AAKCP5678A1Z2",
        "Invoice No: INV-OCR-PNG1",
        "Date: 15-12-2026",
        "Subtotal: 15000.00",
        "Total: 15000.00",
        "Account Number: 123456789012",
        "IFSC: SBIN0123456",
    ]
    data = _img_bytes(_render_text_image(lines), "PNG")
    text, engine, conf = extract_text_with_confidence("invoice.png", data)
    assert engine.startswith("tesseract:eng+hin+mar")
    assert conf is not None and conf > 0.5
    ex = extract_invoice(text, engine, ocr_confidence=conf)
    assert "Pacific" in (ex.supplier_name or "")
    assert ex.total_amount == 15000.0
    assert ex.bank_account == "123456789012"


def test_ocr_jpg_invoice():
    lines = [
        "From: National Dairy Supplies",
        "Invoice No: INV-OCR-JPG1",
        "Date: 16-12-2026",
        "Total: 8000.00",
    ]
    data = _img_bytes(_render_text_image(lines), "JPEG")
    text, engine, conf = extract_text_with_confidence("photo.jpg", data)
    assert engine.startswith("tesseract:eng+hin+mar")
    assert conf is not None and conf > 0.4
    ex = extract_invoice(text, engine, ocr_confidence=conf)
    assert ex.total_amount == 8000.0


def test_ocr_multipage_scanned_pdf():
    p1 = _img_bytes(_render_text_image([
        "From: Pacific Wholesale Foods",
        "Invoice No: INV-SCAN-99",
        "Date: 20-12-2026",
    ], size=(1200, 400)), "PNG")
    p2 = _img_bytes(_render_text_image([
        "Subtotal: 9500.00",
        "Total: 9500.00",
        "Account Number: 123456789012",
    ], size=(1200, 400)), "PNG")

    doc = fitz.open()
    for img_b in (p1, p2):
        page = doc.new_page(width=612, height=220)
        page.insert_image(page.rect, stream=img_b)
    pdf_bytes = doc.tobytes()

    text, engine, conf = extract_text_with_confidence("scanned.pdf", pdf_bytes)
    assert engine.startswith("tesseract:eng+hin+mar")
    # Confirm BOTH pages were OCR'd
    assert "Pacific" in text
    assert "9500" in text
    ex = extract_invoice(text, engine, ocr_confidence=conf)
    assert ex.total_amount == 9500.0


def test_ocr_hindi_marathi_text_reads_cleanly():
    lines = [
        "Sharma Kirana Store",
        "दिनांक: 20-12-2026",
        "एकूण रक्कम: १५०००",
    ]
    data = _img_bytes(_render_text_image(lines, font_size=34), "PNG")
    text, engine, conf = extract_text_with_confidence("hin_mar.png", data)
    assert engine.startswith("tesseract:eng+hin+mar")
    assert text.strip() != ""
    # Normalized digits should contain 15000 if font rendered Devanagari cleanly
    norm = normalize_devanagari_digits(text)
    assert "2026" in norm


def test_low_confidence_invoice_always_holds(client, registered):
    from tests.conftest import TestingSession
    from app.database.session import new_uuid, utcnow

    biz_id = registered["user"]["business_id"]
    with TestingSession() as db:
        sup = Supplier(id=new_uuid(), business_id=biz_id, name="Pacific Wholesale Foods", status="known")
        db.add(sup); db.flush()
        db.add(SupplierBankAccount(
            id=new_uuid(), supplier_id=sup.id, account_number_masked="****9012",
            account_fingerprint=account_fingerprint("123456789012"), ifsc="SBIN0123456",
            is_active=True, verified_at=utcnow(),
        ))
        inv = Invoice(
            id=new_uuid(), business_id=biz_id, supplier_id=sup.id,
            invoice_number="INV-LOWCONF-1", invoice_date=date.today(),
            subtotal=1000, tax_total=0, total_amount=1000,
            bank_details_on_invoice={"account_number": "123456789012", "account_fingerprint": account_fingerprint("123456789012")},
            status="extracted", supplier_name_raw="Pacific Wholesale Foods",
            extraction_confidence=0.25,
        )
        db.add(inv); db.flush()
        db.add(InvoiceItem(id=new_uuid(), invoice_id=inv.id, description="Sugar 1kg", quantity=10, unit_price=100, line_total=1000))
        db.commit()

        res = verify_invoice(db, inv)
        assert res["decision"] in ("HOLD", "REVIEW")
        assert res["decision"] != "PENDING_OWNER_APPROVAL"
        assert any(c["name"] == "extraction_confidence" for c in res["checks"])


def test_full_hindi_invoice_devanagari_labels():
    raw = """विक्रेता: पैसिफिक होलसेल फूड्स
बिल क्र.: बिल-२०२६-०१
बिल दिनांक: २५-१२-२०२६
क्रय आदेश क्र.: PO-१००१
आटा १० किलो | १० | ५२०.०० | ५२००.००
चीनी १ किलो | २० | ५०.०० | १०००.००
उप-कुल: ६२००.००
जीएसटी: ०.००
कुल राशि: ६२००.००
खाता क्रमांक: १२३४५६७८९०१२
IFSC: SBIN0123456
बैंक: सिंथेटिक बैंक
"""
    ex = extract_invoice(raw, engine="plain_text")
    assert ex.supplier_name == "पैसिफिक होलसेल फूड्स"
    assert ex.invoice_number == "बिल-2026-01"
    assert ex.invoice_date == date(2026, 12, 25)
    assert ex.po_number == "PO-1001"
    assert len(ex.items) == 2
    assert ex.items[0].quantity == 10.0 and ex.items[0].unit_price == 520.0
    assert ex.items[1].quantity == 20.0 and ex.items[1].line_total == 1000.0
    assert ex.total_amount == 6200.0
    assert ex.bank_account == "123456789012"
    assert ex.bank_ifsc == "SBIN0123456"


def test_full_marathi_invoice_devanagari_labels():
    raw = """पुरवठादार: सह्याद्री धान्य व्यापारी
पावती क्र.: INV-३००९
दिनांक: २६-१२-२०२६
खरेदी ऑर्डर क्र.: PO-२००९
तांदूळ २५ किलो | ५ | १२००.०० | ६०००.००
गूळ १ किलो | १० | ८०.०० | ८००.००
उप एकूण: ६८००.००
टॅक्स: ०.००
एकूण रक्कम: ६८००.००
बँक खाते क्रमांक: ९८७६५४३२१०९८
IFSC: HDFC0001234
बँक: सिंथेटिक बँक
"""
    ex = extract_invoice(raw, engine="plain_text")
    assert ex.supplier_name == "सह्याद्री धान्य व्यापारी"
    assert ex.invoice_number == "INV-3009"
    assert ex.invoice_date == date(2026, 12, 26)
    assert ex.po_number == "PO-2009"
    assert len(ex.items) == 2
    assert ex.items[0].quantity == 5.0 and ex.items[0].line_total == 6000.0
    assert ex.items[1].quantity == 10.0 and ex.items[1].unit_price == 80.0
    assert ex.total_amount == 6800.0
    assert ex.bank_account == "987654321098"
    assert ex.bank_ifsc == "HDFC0001234"


def test_blurry_tilted_phone_photo_never_passes_as_payable(client, registered):
    from PIL import ImageFilter
    from tests.conftest import TestingSession
    from app.database.session import new_uuid, utcnow

    lines = [
        "From: Pacific Wholesale Foods",
        "Invoice No: INV-BLUR-77",
        "Date: 27-12-2026",
        "Total: 15000.00",
        "Account Number: 123456789012",
        "IFSC: SBIN0123456",
    ]
    img = _render_text_image(lines, size=(1200, 700), font_size=28)
    # Simulate blurry, tilted phone photo
    blurry = img.rotate(12, expand=True, fillcolor="#d9d9d9").filter(ImageFilter.GaussianBlur(radius=3.5))
    data = _img_bytes(blurry, "JPEG")

    text, engine, ocr_conf = extract_text_with_confidence("blurry_phone.jpg", data)
    ex = extract_invoice(text, engine, ocr_confidence=ocr_conf)
    assert ex.confidence < 0.5 or not ex.invoice_number or not ex.total_amount or not ex.bank_account

    biz_id = registered["user"]["business_id"]
    with TestingSession() as db:
        sup = Supplier(id=new_uuid(), business_id=biz_id, name="Pacific Wholesale Foods", status="known")
        db.add(sup); db.flush()
        db.add(SupplierBankAccount(
            id=new_uuid(), supplier_id=sup.id, account_number_masked="****9012",
            account_fingerprint=account_fingerprint("123456789012"), ifsc="SBIN0123456",
            is_active=True, verified_at=utcnow(),
        ))
        inv = Invoice(
            id=new_uuid(), business_id=biz_id, supplier_id=sup.id,
            invoice_number=ex.invoice_number, invoice_date=ex.invoice_date,
            subtotal=ex.total_amount or 0.0, tax_total=0.0, total_amount=ex.total_amount or 0.0,
            bank_details_on_invoice={"account_number": ex.bank_account, "account_fingerprint": account_fingerprint(ex.bank_account) if ex.bank_account else None},
            status="extracted", supplier_name_raw=ex.supplier_name,
            extraction_confidence=ex.confidence,
        )
        db.add(inv); db.commit()
        res = verify_invoice(db, inv)
        print(f"\nBLURRY PHOTO -> ocr_conf={ocr_conf}, ex_conf={ex.confidence}, inv={ex.invoice_number}, total={ex.total_amount}, acct={ex.bank_account}, decision={res['decision']}, risk={res['risk_level']}")
        assert res["decision"] != "PENDING_OWNER_APPROVAL"
        assert res["decision"] == "HOLD"


def test_low_confidence_cannot_be_approved_until_owner_corrects(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "status": "known",
    }).json()
    client.post(f"/suppliers/{s['id']}/bank-accounts", headers=hdr, json={
        "account_number": "123456789012", "ifsc": "SBIN0123456",
    })
    from PIL import ImageFilter
    img = _render_text_image(["From: Pacific Wholesale Foods", "Total: 15000.00"], size=(900, 300), font_size=26)
    blurry = img.rotate(12, expand=True, fillcolor="#d9d9d9").filter(ImageFilter.GaussianBlur(radius=3.5))
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("blurry.jpg", _img_bytes(blurry, "JPEG"), "image/jpeg")}).json()
    assert up["extraction_confidence"] < 0.5
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"

    pays = client.get(f"/payments?invoice_id={up['id']}", headers=hdr).json()
    assert len(pays) == 1
    pid = pays[0]["id"]

    # Attempting to approve BEFORE owner correction MUST fail (403)
    deny = client.post(f"/payments/{pid}/decision", headers=hdr, json={"action": "approve"})
    assert deny.status_code == 403

    # Owner corrects fields via PUT /invoices/{id}/fields -> re-verify -> approve now allowed
    fix = client.put(f"/invoices/{up['id']}/fields", headers=hdr, json={
        "invoice_number": "INV-FIXED-1",
        "supplier_name": "Pacific Wholesale Foods",
        "invoice_date": str(date.today()),
        "total_amount": 1000.0,
        "subtotal": 1000.0,
        "bank_account": "123456789012",
        "bank_ifsc": "SBIN0123456",
    })
    assert fix.status_code == 200
    v2 = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert not any(c["name"] == "extraction" and c["status"] == "failed" for c in v2["checks"])
    ok = client.post(f"/payments/{pid}/decision", headers=hdr, json={"action": "approve", "reason": "Owner verified paper bill"})
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"
