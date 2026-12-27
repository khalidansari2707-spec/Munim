"""Generate multilingual (en, hi, mr) synthetic invoices in typed, scanned PDF, photo PNG,
and mildly blurred JPG formats.

Uses headless Chrome/Edge HTML rendering so Devanagari matras and conjuncts
shape correctly via HarfBuzz (Pillow lacks libraqm on this Windows environment).

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe synthetic_data\\generate_multilang.py
"""
import html
import io
import json
import os
import subprocess
import tempfile

import fitz  # PyMuPDF
from PIL import Image, ImageFilter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "synthetic_data", "multilang")
os.makedirs(OUT, exist_ok=True)


def _find_browser() -> str:
    for candidate in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    raise RuntimeError("No headless Chrome or Edge browser found for Devanagari HTML rendering.")


def _render_html_to_png(text: str, out_png: str, lang: str = "hi") -> None:
    browser = _find_browser()
    escaped_lines = "".join(f"<div class='line'>{html.escape(line)}</div>" for line in text.strip().splitlines())
    doc_html = f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<style>
  html, body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    color: #000000;
    font-family: "Nirmala UI", "Mangal", "Noto Sans Devanagari", "Segoe UI", Arial, sans-serif;
    font-size: 28px;
    line-height: 1.55;
  }}
  .page {{
    box-sizing: border-box;
    padding: 36px 44px;
    width: 1200px;
  }}
  .line {{
    white-space: pre-wrap;
    letter-spacing: 0;
  }}
</style>
</head>
<body>
  <div class="page">{escaped_lines}</div>
</body>
</html>
"""
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(doc_html)
        html_path = tf.name
    try:
        url = "file:///" + html_path.replace("\\", "/")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--window-size=1200,820",
            "--force-device-scale-factor=2",
            f"--screenshot={out_png}",
            url,
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    finally:
        if os.path.exists(html_path):
            os.remove(html_path)


INVOICES = [
    {
        "id": "en_clean",
        "language": "en",
        "supplier_name": "Pacific Wholesale Foods",
        "invoice_number": "INV-ML-101",
        "invoice_date": "2026-12-27",
        "po_number": "PO-1001",
        "items_count": 2,
        "total_amount": 15000.0,
        "bank_account": "123456789012",
        "bank_ifsc": "SBIN0123456",
        "upi_id": "pacific@okaxis",
        "text": """From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Email: billing@pacificwholesale.com
Invoice No: INV-ML-101
Date: 27-12-2026
Purchase Order No: PO-1001
Atta 10kg bag | 25 | 546.00 | 13650.00
Sugar 1kg | 25 | 54.00 | 1350.00
Subtotal: 15000.00
Total: 15000.00
Account Number: 123456789012
IFSC: SBIN0123456
UPI ID: pacific@okaxis
Bank: Synthetic Bank
""",
    },
    {
        "id": "hi_clean",
        "language": "hi",
        "supplier_name": "पैसिफिक होलसेल फूड्स",
        "invoice_number": "INV-HI-201",
        "invoice_date": "2026-12-27",
        "po_number": "PO-1001",
        "items_count": 2,
        "total_amount": 6200.0,
        "bank_account": "123456789012",
        "bank_ifsc": "SBIN0123456",
        "upi_id": "pacific@okaxis",
        "text": """विक्रेता: पैसिफिक होलसेल फूड्स
GSTIN: 27AAKCP5678A1Z2
Email: billing@pacific.com
बिल क्र.: INV-HI-201
बिल दिनांक: २७-१२-२०२६
क्रय आदेश क्र.: PO-१००१
आटा १० किलो | १० | ५२०.०० | ५२००.००
चीनी १ किलो | २० | ५०.०० | १०००.००
उप-कुल: ६२००.००
कुल राशि: ६२००.००
खाता क्रमांक: १२३४५६७८९०१२
IFSC: SBIN0123456
UPI ID: pacific@okaxis
बैंक: सिंथेटिक बैंक
""",
    },
    {
        "id": "mr_clean",
        "language": "mr",
        "supplier_name": "सह्याद्री धान्य व्यापारी",
        "invoice_number": "INV-MR-301",
        "invoice_date": "2026-12-27",
        "po_number": "PO-2009",
        "items_count": 2,
        "total_amount": 6800.0,
        "bank_account": "987654321098",
        "bank_ifsc": "HDFC0001234",
        "upi_id": "sahyadri@okhdfcbank",
        "text": """पुरवठादार: सह्याद्री धान्य व्यापारी
GSTIN: 27AAECS3010K1Z9
Email: accounts@sahyadri.co.in
पावती क्र.: INV-MR-301
दिनांक: २७-१२-२०२६
खरेदी ऑर्डर क्र.: PO-२००९
तांदूळ २५ किलो | ५ | १२००.०० | ६०००.००
गूळ १ किलो | १० | ८०.०० | ८००.००
उप एकूण: ६८००.००
एकूण रक्कम: ६८००.००
बँक खाते क्रमांक: ९८७६५४३२१०९८
IFSC: HDFC0001234
UPI ID: sahyadri@okhdfcbank
बँक: सिंथेटिक बँक
""",
    },
]

manifest = []
for inv in INVOICES:
    base_gt = {
        "id": inv["id"],
        "source": "synthetic",
        "language": inv["language"],
        "supplier_name": inv["supplier_name"],
        "invoice_number": inv["invoice_number"],
        "invoice_date": inv["invoice_date"],
        "po_number": inv["po_number"],
        "items_count": inv["items_count"],
        "total_amount": inv["total_amount"],
        "bank_account": inv["bank_account"],
        "bank_ifsc": inv["bank_ifsc"],
        "upi_id": inv["upi_id"],
    }

    # 1. Typed TXT
    txt_name = f"{inv['id']}_typed.txt"
    with open(os.path.join(OUT, txt_name), "w", encoding="utf-8") as f:
        f.write(inv["text"])
    manifest.append({**base_gt, "file": txt_name, "modality": "typed"})

    # 2. Clean photo PNG (rendered by headless Chrome -> true HarfBuzz Devanagari shaping!)
    png_name = f"{inv['id']}_photo.png"
    png_path = os.path.join(OUT, png_name)
    _render_html_to_png(inv["text"], png_path, lang=inv["language"])
    manifest.append({**base_gt, "file": png_name, "modality": "photo"})

    # 3. Scanned PDF (image-only, built from the Chrome-rendered PNG)
    with open(png_path, "rb") as pf:
        png_bytes = pf.read()
    pdf_name = f"{inv['id']}_scanned.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=418)
    page.insert_image(page.rect, stream=png_bytes)
    doc.save(os.path.join(OUT, pdf_name))
    doc.close()
    manifest.append({**base_gt, "file": pdf_name, "modality": "scanned"})

    # 4. Mildly blurred & slightly tilted phone photo JPG (some text still readable)
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    blur_name = f"{inv['id']}_photo_mild_blur.jpg"
    mild = img.rotate(2.0, expand=True, fillcolor="#f2f2f2").filter(ImageFilter.GaussianBlur(radius=1.2))
    mild.save(os.path.join(OUT, blur_name), format="JPEG", quality=85)
    manifest.append({**base_gt, "file": blur_name, "modality": "photo_mild_blur"})

gt_path = os.path.join(OUT, "ground_truth.json")
with open(gt_path, "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)
print(f"Generated {len(manifest)} Chrome-shaped multilingual synthetic invoices + ground_truth.json in {OUT}")
