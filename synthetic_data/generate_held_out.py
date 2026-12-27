"""Generate a STRICTLY HELD-OUT evaluation dataset (never used to tune extraction.py)
plus a blank manual_baseline.csv template for human comparison.

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe synthetic_data\\generate_held_out.py
"""
import csv
import html
import io
import json
import os
import subprocess
import tempfile

import fitz  # PyMuPDF
from PIL import Image, ImageFilter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "synthetic_data", "held_out")
os.makedirs(OUT, exist_ok=True)

DATE_STR = "27-12-2026"
DATE_ISO = "2026-12-27"


def _find_browser() -> str:
    for c in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.isfile(c):
            return c
    raise RuntimeError("No headless Chrome or Edge browser found.")


def _render_html_to_png(text: str, out_png: str, lang: str = "en") -> None:
    browser = _find_browser()
    lines_html = "".join(f"<div class='line'>{html.escape(l)}</div>" for l in text.strip().splitlines())
    doc_html = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>
html, body {{ margin:0; padding:0; background:#fff; color:#000;
  font-family:"Nirmala UI","Mangal","Segoe UI",Arial,sans-serif; font-size:28px; line-height:1.55; }}
.page {{ box-sizing:border-box; padding:36px 44px; width:1200px; }}
.line {{ white-space:pre-wrap; }}
</style></head><body><div class="page">{lines_html}</div></body></html>"""
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(doc_html)
        hp = tf.name
    try:
        subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--window-size=1200,820", "--force-device-scale-factor=2",
            f"--screenshot={out_png}", "file:///" + hp.replace("\\", "/"),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    finally:
        if os.path.exists(hp):
            os.remove(hp)


def _make_variants(base_gt: dict, text: str, prefix: str, include_blur: bool = False) -> list[dict]:
    entries = []
    # Typed
    fn_txt = f"{prefix}_typed.txt"
    with open(os.path.join(OUT, fn_txt), "w", encoding="utf-8") as f:
        f.write(text)
    entries.append({**base_gt, "file": fn_txt, "modality": "typed"})

    # Photo PNG (headless Chrome)
    fn_png = f"{prefix}_photo.png"
    png_path = os.path.join(OUT, fn_png)
    _render_html_to_png(text, png_path, lang=base_gt["language"])
    entries.append({**base_gt, "file": fn_png, "modality": "photo"})

    # Scanned PDF
    png_bytes = open(png_path, "rb").read()
    fn_pdf = f"{prefix}_scanned.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=418)
    page.insert_image(page.rect, stream=png_bytes)
    doc.save(os.path.join(OUT, fn_pdf))
    doc.close()
    entries.append({**base_gt, "file": fn_pdf, "modality": "scanned"})

    if include_blur:
        fn_blur = f"{prefix}_photo_mild_blur.jpg"
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        img.rotate(2.0, expand=True, fillcolor="#f2f2f2").filter(ImageFilter.GaussianBlur(radius=1.2)).save(
            os.path.join(OUT, fn_blur), format="JPEG", quality=85
        )
        entries.append({**base_gt, "file": fn_blur, "modality": "photo_mild_blur"})
    return entries


# Known held-out suppliers & POs (completely distinct from multilang tuning set)
SUPPLIERS = [
    {"name": "Bharat Spice Mills", "gstin": "27AAFCB4411M1Z3", "account": "445566778899", "ifsc": "ICIC0004411", "upi": "bharatspice@okicici", "status": "known"},
    {"name": "अन्नपूर्णा तेल कंपनी", "gstin": "27AAECA5522N1Z4", "account": "556677889900", "ifsc": "SBIN0005522", "upi": "annapurna@oksbi", "status": "known"},
    {"name": "कोकण किराणा डेपो", "gstin": "27AAKCK6633P1Z5", "account": "667788990011", "ifsc": "BARB0006633", "upi": "kokan@okaxis", "status": "known"},
]
POS = [
    {"po_number": "PO-HO-101", "supplier": "Bharat Spice Mills", "items": [
        {"description": "Haldi Powder 1kg", "quantity": 10.0, "unit_price": 220.0, "line_total": 2200.0},
        {"description": "Mirch Powder 1kg", "quantity": 5.0, "unit_price": 360.0, "line_total": 1800.0},
    ], "total": 4000.0},
    {"po_number": "PO-HO-201", "supplier": "अन्नपूर्णा तेल कंपनी", "items": [
        {"description": "सरसों तेल 1 लीटर", "quantity": 10.0, "unit_price": 180.0, "line_total": 1800.0},
        {"description": "मूंगफली तेल 1 लीटर", "quantity": 5.0, "unit_price": 240.0, "line_total": 1200.0},
    ], "total": 3000.0},
    {"po_number": "PO-HO-301", "supplier": "कोकण किराणा डेपो", "items": [
        {"description": "साखर 1 किलो", "quantity": 20.0, "unit_price": 45.0, "line_total": 900.0},
        {"description": "पोहे 1 किलो", "quantity": 10.0, "unit_price": 60.0, "line_total": 600.0},
    ], "total": 1500.0},
]

manifest = []

en_clean_txt = f"""From: Bharat Spice Mills
GSTIN: 27AAFCB4411M1Z3
Email: orders@bharatspicemills.com
Invoice No: INV-HO-101
Date: {DATE_STR}
Purchase Order No: PO-HO-101
Haldi Powder 1kg | 10 | 220.00 | 2200.00
Mirch Powder 1kg | 5 | 360.00 | 1800.00
Subtotal: 4000.00
Total: 4000.00
Account Number: 445566778899
IFSC: ICIC0004411
UPI ID: bharatspice@okicici
Bank: Synthetic Bank
"""
manifest += _make_variants({
    "id": "ho_en_clean", "source": "held_out", "language": "en",
    "supplier_name": "Bharat Spice Mills", "invoice_number": "INV-HO-101",
    "po_number": "PO-HO-101", "invoice_date": DATE_ISO, "items_count": 2,
    "total_amount": 4000.0, "bank_account": "445566778899", "bank_ifsc": "ICIC0004411",
    "upi_id": "bharatspice@okicici", "expected_decision": "PENDING_OWNER_APPROVAL",
    "is_fraud_or_dup": False, "scenario": "clean",
}, en_clean_txt, "ho_en_clean", include_blur=True)

hi_clean_txt = f"""विक्रेता: अन्नपूर्णा तेल कंपनी
GSTIN: 27AAECA5522N1Z4
Email: billing@annapurnaoils.co.in
बिल क्र.: INV-HO-201
बिल दिनांक: २७-१२-२०२६
क्रय आदेश क्र.: PO-HO-२०१
सरसों तेल १ लीटर | १० | १८०.०० | १८००.००
मूंगफली तेल १ लीटर | ५ | २४०.०० | १२००.००
उप-कुल: ३०००.००
कुल राशि: ३०००.००
खाता क्रमांक: ५५६६७७८८९९००
IFSC: SBIN0005522
UPI ID: annapurna@oksbi
बैंक: सिंथेटिक बैंक
"""
manifest += _make_variants({
    "id": "ho_hi_clean", "source": "held_out", "language": "hi",
    "supplier_name": "अन्नपूर्णा तेल कंपनी", "invoice_number": "INV-HO-201",
    "po_number": "PO-HO-201", "invoice_date": DATE_ISO, "items_count": 2,
    "total_amount": 3000.0, "bank_account": "556677889900", "bank_ifsc": "SBIN0005522",
    "upi_id": "annapurna@oksbi", "expected_decision": "PENDING_OWNER_APPROVAL",
    "is_fraud_or_dup": False, "scenario": "clean",
}, hi_clean_txt, "ho_hi_clean", include_blur=False)

mr_clean_txt = f"""पुरवठादार: कोकण किराणा डेपो
GSTIN: 27AAKCK6633P1Z5
Email: accounts@kokankirana.in
पावती क्र.: INV-HO-301
दिनांक: २७-१२-२०२६
खरेदी ऑर्डर क्र.: PO-HO-३०१
साखर १ किलो | २० | ४५.०० | ९००.००
पोहे १ किलो | १० | ६०.०० | ६००.००
उप एकूण: १५००.००
एकूण रक्कम: १५००.००
बँक खाते क्रमांक: ६६७७८८९९००११
IFSC: BARB0006633
UPI ID: kokan@okaxis
बँक: सिंथेटिक बँक
"""
manifest += _make_variants({
    "id": "ho_mr_clean", "source": "held_out", "language": "mr",
    "supplier_name": "कोकण किराणा डेपो", "invoice_number": "INV-HO-301",
    "po_number": "PO-HO-301", "invoice_date": DATE_ISO, "items_count": 2,
    "total_amount": 1500.0, "bank_account": "667788990011", "bank_ifsc": "BARB0006633",
    "upi_id": "kokan@okaxis", "expected_decision": "PENDING_OWNER_APPROVAL",
    "is_fraud_or_dup": False, "scenario": "clean",
}, mr_clean_txt, "ho_mr_clean", include_blur=False)

# Fraud / edge decision cases (typed)
edge_cases = [
    ("ho_en_overcharge_typed.txt", "overcharge", "HOLD", True, {
        "supplier_name": "Bharat Spice Mills", "invoice_number": "INV-HO-102", "po_number": "PO-HO-101",
        "invoice_date": DATE_ISO, "items_count": 2, "total_amount": 4900.0,
        "bank_account": "445566778899", "bank_ifsc": "ICIC0004411", "upi_id": "bharatspice@okicici",
    }, f"""From: Bharat Spice Mills
GSTIN: 27AAFCB4411M1Z3
Invoice No: INV-HO-102
Date: {DATE_STR}
Purchase Order No: PO-HO-101
Haldi Powder 1kg | 10 | 310.00 | 3100.00
Mirch Powder 1kg | 5 | 360.00 | 1800.00
Subtotal: 4900.00
Total: 4900.00
Account Number: 445566778899
IFSC: ICIC0004411
UPI ID: bharatspice@okicici
"""),
    ("ho_en_dup_typed.txt", "duplicate", "BLOCKED", True, {
        "supplier_name": "Bharat Spice Mills", "invoice_number": "INV-HO-101", "po_number": "PO-HO-101",
        "invoice_date": DATE_ISO, "items_count": 2, "total_amount": 4000.0,
        "bank_account": "445566778899", "bank_ifsc": "ICIC0004411", "upi_id": "bharatspice@okicici",
    }, en_clean_txt),
    ("ho_en_changed_bank_typed.txt", "changed_bank", "HOLD", True, {
        "supplier_name": "Bharat Spice Mills", "invoice_number": "INV-HO-103", "po_number": "PO-HO-101",
        "invoice_date": DATE_ISO, "items_count": 2, "total_amount": 4000.0,
        "bank_account": "111199992222", "bank_ifsc": "HDFC0009876", "upi_id": "bharatspice@okicici",
    }, f"""From: Bharat Spice Mills
GSTIN: 27AAFCB4411M1Z3
Invoice No: INV-HO-103
Date: {DATE_STR}
Purchase Order No: PO-HO-101
Haldi Powder 1kg | 10 | 220.00 | 2200.00
Mirch Powder 1kg | 5 | 360.00 | 1800.00
Subtotal: 4000.00
Total: 4000.00
Account Number: 111199992222
IFSC: HDFC0009876
UPI ID: bharatspice@okicici
"""),
    ("ho_en_changed_upi_typed.txt", "changed_upi", "HOLD", True, {
        "supplier_name": "Bharat Spice Mills", "invoice_number": "INV-HO-104", "po_number": "PO-HO-101",
        "invoice_date": DATE_ISO, "items_count": 2, "total_amount": 4000.0,
        "bank_account": "445566778899", "bank_ifsc": "ICIC0004411", "upi_id": "scammer@ybl",
    }, f"""From: Bharat Spice Mills
GSTIN: 27AAFCB4411M1Z3
Invoice No: INV-HO-104
Date: {DATE_STR}
Purchase Order No: PO-HO-101
Haldi Powder 1kg | 10 | 220.00 | 2200.00
Mirch Powder 1kg | 5 | 360.00 | 1800.00
Subtotal: 4000.00
Total: 4000.00
Account Number: 445566778899
IFSC: ICIC0004411
UPI ID: scammer@ybl
"""),
    ("ho_en_unknown_supplier_typed.txt", "unknown_supplier", "HOLD", True, {
        "supplier_name": "Shadow Fake Traders", "invoice_number": "INV-HO-999", "po_number": "PO-HO-101",
        "invoice_date": DATE_ISO, "items_count": 1, "total_amount": 4000.0,
        "bank_account": "777766665555", "bank_ifsc": "SBIN0007777", "upi_id": "shadow@ybl",
    }, f"""From: Shadow Fake Traders
GSTIN: 27AAKZZ1234Z1Z9
Invoice No: INV-HO-999
Date: {DATE_STR}
Purchase Order No: PO-HO-101
Haldi Powder 1kg | 10 | 400.00 | 4000.00
Subtotal: 4000.00
Total: 4000.00
Account Number: 777766665555
IFSC: SBIN0007777
UPI ID: shadow@ybl
"""),
    ("ho_en_receipt_typed.txt", "receipt_only", "BLOCKED", True, {
        "supplier_name": None, "invoice_number": None, "po_number": None,
        "invoice_date": None, "items_count": 0, "total_amount": 4000.0,
        "bank_account": None, "bank_ifsc": None, "upi_id": None,
    }, "Payment Successful\nAmount: 4000.00\nTo: Bharat Spice Mills\nUPI Ref: SYNTH999\n"),
]

for fname, scen, exp_dec, is_fraud, gt_fields, content in edge_cases:
    with open(os.path.join(OUT, fname), "w", encoding="utf-8") as f:
        f.write(content)
    manifest.append({
        "id": fname.replace(".txt", ""), "source": "held_out", "language": "en",
        "file": fname, "modality": "typed", "scenario": scen,
        "expected_decision": exp_dec, "is_fraud_or_dup": is_fraud,
        **gt_fields,
    })

meta = {"suppliers": SUPPLIERS, "purchase_orders": POS, "invoices": manifest}
with open(os.path.join(OUT, "ground_truth.json"), "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=2)

# Write BLANK manual_baseline.csv template (never invent human results!)
csv_path = os.path.join(ROOT, "synthetic_data", "manual_baseline.csv")
with open(csv_path, "w", encoding="utf-8", newline="") as cf:
    w = csv.writer(cf)
    w.writerow(["source", "file", "reviewer_name", "manual_decision", "manual_caught_fraud_or_dup", "manual_time_seconds", "notes"])
    for inv in manifest:
        w.writerow(["held_out", inv["file"], "", "", "", "", ""])

print(f"Generated {len(manifest)} held-out invoices + ground_truth.json in {OUT}")
print(f"Wrote blank manual baseline template to {csv_path}")
