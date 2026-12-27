"""Generate a FRESH UNSEEN v2 dataset (synthetic_data/unseen_v2/) with DIFFERENT layouts
(bordered GST-style table, two-column header, compact card) for clean + fraud cases
as photo.png and scanned.pdf.

Never used to tune extraction.py!
"""
import html
import json
import os
import subprocess
import tempfile

import fitz

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "synthetic_data", "unseen_v2")
os.makedirs(OUT, exist_ok=True)


def _find_browser() -> str:
    for c in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.isfile(c):
            return c
    raise RuntimeError("No headless browser found.")


def _render_layout(doc_html: str, out_png: str) -> None:
    browser = _find_browser()
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(doc_html)
        hp = tf.name
    try:
        subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--window-size=1240,860", "--force-device-scale-factor=2",
            f"--screenshot={out_png}", "file:///" + hp.replace("\\", "/"),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
    finally:
        if os.path.exists(hp):
            os.remove(hp)


def _layout_boxed(header_left, header_right, rows, totals, bank_lines, title="TAX INVOICE", lang="en"):
    left_h = "".join(f"<div>{html.escape(l)}</div>" for l in header_left)
    right_h = "".join(f"<div>{html.escape(l)}</div>" for l in header_right)
    rows_h = "".join(f"<div class='r'>{html.escape(r)}</div>" for r in rows)
    tot_h = "".join(f"<div class='t'>{html.escape(t)}</div>" for t in totals)
    bank_h = "".join(f"<div>{html.escape(b)}</div>" for b in bank_lines)
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>
body {{ margin:0; padding:32px; background:#f8fafc; font-family:"Nirmala UI","Segoe UI",Arial,sans-serif; color:#0f172a; font-size:24px; line-height:1.5; }}
.box {{ background:#fff; border:2px solid #334155; border-radius:8px; padding:26px 32px; }}
h1 {{ margin:0 0 14px; font-size:28px; border-bottom:2px solid #0f172a; padding-bottom:6px; letter-spacing:1px; }}
.grid {{ display:flex; justify-content:space-between; gap:24px; margin-bottom:18px; }}
.card {{ background:#f1f5f9; padding:12px 16px; border-radius:6px; flex:1; }}
.items {{ border-top:1px solid #94a3b8; border-bottom:1px solid #94a3b8; padding:12px 0; margin:12px 0; }}
.r {{ padding:3px 0; }}
.totals {{ text-align:right; font-weight:600; margin:10px 0; }}
.bank {{ margin-top:14px; padding:12px 16px; border-left:4px solid #047857; background:#ecfdf5; }}
</style></head><body><div class="box">
<h1>{html.escape(title)}</h1>
<div class="grid"><div class="card">{left_h}</div><div class="card">{right_h}</div></div>
<div class="items">{rows_h}</div>
<div class="totals">{tot_h}</div>
<div class="bank">{bank_h}</div>
</div></body></html>"""


SUPPLIERS = [
    {"name": "Deccan Pulse Depot", "gstin": "27AAECD7788Q1Z2", "account": "778899001122", "ifsc": "UTIB0007788", "upi": "deccan@okaxis", "status": "known"},
    {"name": "नर्मदा आटा मिल", "gstin": "27AAECN8899R1Z3", "account": "889900112233", "ifsc": "PUNB0008899", "upi": "narmada@oksbi", "status": "known"},
    {"name": "सह्याद्री दुग्धालय", "gstin": "27AAECS9911T1Z4", "account": "990011223344", "ifsc": "KKBK0009911", "upi": "sahyadrimilk@okicici", "status": "known"},
]
POS = [
    {"po_number": "PO-V2-101", "supplier": "Deccan Pulse Depot", "items": [
        {"description": "Toor Dal 1kg", "quantity": 20.0, "unit_price": 150.0, "line_total": 3000.0},
        {"description": "Moong Dal 1kg", "quantity": 10.0, "unit_price": 110.0, "line_total": 1100.0},
    ], "total": 4100.0},
    {"po_number": "PO-V2-201", "supplier": "नर्मदा आटा मिल", "items": [
        {"description": "गेहूं आटा 5 किलो", "quantity": 10.0, "unit_price": 240.0, "line_total": 2400.0},
    ], "total": 2400.0},
    {"po_number": "PO-V2-301", "supplier": "सह्याद्री दुग्धालय", "items": [
        {"description": "तूप 500 मिली", "quantity": 5.0, "unit_price": 320.0, "line_total": 1600.0},
    ], "total": 1600.0},
]

CASES = [
    {
        "id": "v2_en_clean", "lang": "en", "scenario": "clean", "expected_decision": "PENDING_OWNER_APPROVAL", "is_fraud_or_dup": False,
        "html": _layout_boxed(
            ["From: Deccan Pulse Depot", "GSTIN: 27AAECD7788Q1Z2", "Email: billing@deccanpulses.com"],
            ["Invoice No: INV-V2-101", "Date: 27-12-2026", "Purchase Order No: PO-V2-101"],
            ["Toor Dal 1kg | 20 | 150.00 | 3000.00", "Moong Dal 1kg | 10 | 110.00 | 1100.00"],
            ["Subtotal: 4100.00", "Total: 4100.00"],
            ["Account Number: 778899001122", "IFSC: UTIB0007788", "UPI ID: deccan@okaxis", "Bank: Synthetic Axis"],
            title="TAX INVOICE — DECCAN PULSE DEPOT",
        ),
    },
    {
        "id": "v2_hi_clean", "lang": "hi", "scenario": "clean", "expected_decision": "PENDING_OWNER_APPROVAL", "is_fraud_or_dup": False,
        "html": _layout_boxed(
            ["विक्रेता: नर्मदा आटा मिल", "GSTIN: 27AAECN8899R1Z3", "Email: info@narmadaatta.in"],
            ["बिल क्र.: INV-V2-201", "बिल दिनांक: २७-१२-२०२६", "क्रय आदेश क्र.: PO-V2-201"],
            ["गेहूं आटा ५ किलो | १० | २४०.०० | २४००.००"],
            ["उप-कुल: २४००.००", "कुल राशि: २४००.००"],
            ["खाता क्रमांक: ८८९९००११२२३३", "IFSC: PUNB0008899", "UPI ID: narmada@oksbi", "बैंक: सिंथेटिक बैंक"],
            title="कर बीजक / TAX INVOICE", lang="hi",
        ),
    },
    {
        "id": "v2_mr_clean", "lang": "mr", "scenario": "clean", "expected_decision": "PENDING_OWNER_APPROVAL", "is_fraud_or_dup": False,
        "html": _layout_boxed(
            ["पुरवठादार: सह्याद्री दुग्धालय", "GSTIN: 27AAECS9911T1Z4", "Email: sales@sahyadrimilk.co.in"],
            ["पावती क्र.: INV-V2-301", "दिनांक: २७-१२-२०२६", "खरेदी ऑर्डर क्र.: PO-V2-301"],
            ["तूप ५०० मिली | ५ | ३२०.०० | १६००.००"],
            ["उप एकूण: १६००.००", "एकूण रक्कम: १६००.००"],
            ["बँक खाते क्रमांक: ९९००११२२३३४४", "IFSC: KKBK0009911", "UPI ID: sahyadrimilk@okicici", "बँक: सिंथेटिक बँक"],
            title="कर पावती / TAX INVOICE", lang="mr",
        ),
    },
    {
        "id": "v2_en_overcharge", "lang": "en", "scenario": "overcharge", "expected_decision": "HOLD", "is_fraud_or_dup": True,
        "html": _layout_boxed(
            ["From: Deccan Pulse Depot", "GSTIN: 27AAECD7788Q1Z2"],
            ["Invoice No: INV-V2-102", "Date: 27-12-2026", "Purchase Order No: PO-V2-101"],
            ["Toor Dal 1kg | 20 | 185.00 | 3700.00", "Moong Dal 1kg | 10 | 110.00 | 1100.00"],
            ["Subtotal: 4800.00", "Total: 4800.00"],
            ["Account Number: 778899001122", "IFSC: UTIB0007788", "UPI ID: deccan@okaxis"],
            title="TAX INVOICE",
        ),
    },
    {
        "id": "v2_en_dup", "lang": "en", "scenario": "duplicate", "expected_decision": "BLOCKED", "is_fraud_or_dup": True,
        "html": _layout_boxed(
            ["From: Deccan Pulse Depot", "GSTIN: 27AAECD7788Q1Z2", "Email: billing@deccanpulses.com"],
            ["Invoice No: INV-V2-101", "Date: 27-12-2026", "Purchase Order No: PO-V2-101"],
            ["Toor Dal 1kg | 20 | 150.00 | 3000.00", "Moong Dal 1kg | 10 | 110.00 | 1100.00"],
            ["Subtotal: 4100.00", "Total: 4100.00"],
            ["Account Number: 778899001122", "IFSC: UTIB0007788", "UPI ID: deccan@okaxis"],
            title="DUPLICATE COPY — TAX INVOICE",
        ),
    },
    {
        "id": "v2_en_changed_bank", "lang": "en", "scenario": "changed_bank", "expected_decision": "HOLD", "is_fraud_or_dup": True,
        "html": _layout_boxed(
            ["From: Deccan Pulse Depot", "GSTIN: 27AAECD7788Q1Z2"],
            ["Invoice No: INV-V2-103", "Date: 27-12-2026", "Purchase Order No: PO-V2-101"],
            ["Toor Dal 1kg | 20 | 150.00 | 3000.00", "Moong Dal 1kg | 10 | 110.00 | 1100.00"],
            ["Subtotal: 4100.00", "Total: 4100.00"],
            ["Account Number: 444433332222", "IFSC: SBIN0004444", "UPI ID: deccan@okaxis"],
            title="REVISED BANK DETAILS — TAX INVOICE",
        ),
    },
    {
        "id": "v2_en_changed_upi", "lang": "en", "scenario": "changed_upi", "expected_decision": "HOLD", "is_fraud_or_dup": True,
        "html": _layout_boxed(
            ["From: Deccan Pulse Depot", "GSTIN: 27AAECD7788Q1Z2"],
            ["Invoice No: INV-V2-104", "Date: 27-12-2026", "Purchase Order No: PO-V2-101"],
            ["Toor Dal 1kg | 20 | 150.00 | 3000.00", "Moong Dal 1kg | 10 | 110.00 | 1100.00"],
            ["Subtotal: 4100.00", "Total: 4100.00"],
            ["Account Number: 778899001122", "IFSC: UTIB0007788", "UPI ID: thief99@ybl"],
            title="TAX INVOICE",
        ),
    },
    {
        "id": "v2_en_unknown_supplier", "lang": "en", "scenario": "unknown_supplier", "expected_decision": "HOLD", "is_fraud_or_dup": True,
        "html": _layout_boxed(
            ["From: Phantom Wholesale Co", "GSTIN: 27AAKZZ7777P1Z1"],
            ["Invoice No: INV-V2-999", "Date: 27-12-2026", "Purchase Order No: PO-V2-101"],
            ["Toor Dal 1kg | 20 | 150.00 | 3000.00"],
            ["Subtotal: 3000.00", "Total: 3000.00"],
            ["Account Number: 121212121212", "IFSC: HDFC0001212", "UPI ID: phantom@okhdfcbank"],
            title="TAX INVOICE",
        ),
    },
    {
        "id": "v2_en_receipt", "lang": "en", "scenario": "receipt_only", "expected_decision": "BLOCKED", "is_fraud_or_dup": True,
        "html": _layout_boxed(
            ["Payment Successful", "To: Deccan Pulse Depot"],
            ["UPI Ref: SYNTHV2999", "Date: 27-12-2026"],
            ["Amount: 4100.00"],
            ["Paid: 4100.00"],
            ["Synthetic receipt screenshot"],
            title="PAYMENT RECEIPT",
        ),
    },
]

manifest = []
for c in CASES:
    png_name = f"{c['id']}_photo.png"
    png_path = os.path.join(OUT, png_name)
    _render_layout(c["html"], png_path)
    manifest.append({
        "id": c["id"], "source": "unseen_v2", "language": c["lang"],
        "file": png_name, "modality": "photo", "scenario": c["scenario"],
        "expected_decision": c["expected_decision"], "is_fraud_or_dup": c["is_fraud_or_dup"],
    })
    pdf_name = f"{c['id']}_scanned.pdf"
    pdf_path = os.path.join(OUT, pdf_name)
    doc = fitz.open()
    page = doc.new_page(width=612, height=424)
    page.insert_image(page.rect, stream=open(png_path, "rb").read())
    doc.save(pdf_path)
    doc.close()
    manifest.append({
        "id": c["id"], "source": "unseen_v2", "language": c["lang"],
        "file": pdf_name, "modality": "scanned", "scenario": c["scenario"],
        "expected_decision": c["expected_decision"], "is_fraud_or_dup": c["is_fraud_or_dup"],
    })

with open(os.path.join(OUT, "ground_truth.json"), "w", encoding="utf-8") as f:
    json.dump({"suppliers": SUPPLIERS, "purchase_orders": POS, "invoices": manifest}, f, ensure_ascii=False, indent=2)
print(f"Generated {len(manifest)} fresh unseen_v2 invoices (different boxed layouts) in {OUT}")
