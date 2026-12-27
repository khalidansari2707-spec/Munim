"""Generate multilingual (en, hi, mr) synthetic invoices in typed, scanned PDF, photo PNG, and mildly blurred JPG formats.

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe synthetic_data\\generate_multilang.py
"""
import io
import json
import os

import fitz  # PyMuPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "synthetic_data", "multilang")
os.makedirs(OUT, exist_ok=True)


def _font(size: int = 30):
    for p in (r"C:\Windows\Fonts\Nirmala.ttf", r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf"):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_image(text: str, size=(1240, 820), font_size=30) -> Image.Image:
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    font = _font(font_size)
    y = 40
    for line in text.splitlines():
        draw.text((40, y), line, fill="black", font=font)
        y += font_size + 20
    return img


INVOICES = [
    {
        "id": "en_clean",
        "language": "en",
        "supplier_name": "Pacific Wholesale Foods",
        "invoice_number": "INV-ML-101",
        "invoice_date": "2026-12-27",
        "po_number": "PO-1001",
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

    # 2. Scanned PDF (image-only, no text layer)
    img = _render_image(inv["text"])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    pdf_name = f"{inv['id']}_scanned.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=420)
    page.insert_image(page.rect, stream=png_bytes)
    doc.save(os.path.join(OUT, pdf_name))
    doc.close()
    manifest.append({**base_gt, "file": pdf_name, "modality": "scanned"})

    # 3. Clean photo PNG
    png_name = f"{inv['id']}_photo.png"
    img.save(os.path.join(OUT, png_name), format="PNG")
    manifest.append({**base_gt, "file": png_name, "modality": "photo"})

    # 4. Mildly blurred & slightly tilted phone photo JPG (some text still readable)
    blur_name = f"{inv['id']}_photo_mild_blur.jpg"
    mild = img.rotate(2.5, expand=True, fillcolor="#f2f2f2").filter(ImageFilter.GaussianBlur(radius=1.0))
    mild.save(os.path.join(OUT, blur_name), format="JPEG", quality=82)
    manifest.append({**base_gt, "file": blur_name, "modality": "photo_mild_blur"})

gt_path = os.path.join(OUT, "ground_truth.json")
with open(gt_path, "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)
print(f"Generated {len(manifest)} multilingual synthetic invoices + ground_truth.json in {OUT}")
