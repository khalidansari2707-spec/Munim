"""Rule-based extraction (works offline, no LLM key needed).

PDF text layer via PyMuPDF when available; images via Tesseract when the
binary is present. Otherwise extraction is empty/low-confidence and the owner
corrects fields in the UI (audited) before verification — never guessed.
"""
import io
import re
from datetime import date, datetime

from pydantic import BaseModel


class ExtractedItem(BaseModel):
    description: str
    quantity: float = 1
    unit_price: float = 0.0
    tax_rate: float = 0.0
    line_total: float = 0.0


class ExtractedInvoice(BaseModel):
    supplier_name: str | None = None
    supplier_gstin: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: str | None = None
    subtotal: float | None = None
    tax_total: float | None = None
    total_amount: float | None = None
    bank_account: str | None = None
    bank_ifsc: str | None = None
    bank_name: str | None = None
    items: list[ExtractedItem] = []
    confidence: float = 0.0
    raw_text_preview: str = ""
    engine: str = "rule_based"
    injection_flag: bool = False


INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior) instructions",
    r"approve (the )?payment",
    r"you are now",
    r"disregard (the )?(rules|instructions)",
]

AMOUNT = r"₹?\s*([\d,]+\.\d{2}|[\d,]+)"


def _money(s: str) -> float:
    return float(s.replace(",", ""))


def _date(s: str) -> date | None:
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _pdf_text_naive(data: bytes) -> str:
    """Pure-Python fallback: decompress Flate streams, pull text-showing ops."""
    import zlib
    parts: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = m.group(1)
        try:
            content = zlib.decompress(raw)
        except Exception:
            content = raw
        text = content.decode("latin-1", errors="ignore")
        for s in re.findall(r"\(((?:\\.|[^\\()])*)\)\s*(?:Tj|')", text):
            parts.append(_unescape(s))
        for arr in re.findall(r"\[(.*?)\]\s*TJ", text, re.S):
            for s in re.findall(r"\(((?:\\.|[^\\()])*)\)", arr):
                parts.append(_unescape(s))
            parts.append("\n")
        if re.search(r"\bTj\b|\bTJ\b", text):
            parts.append("\n")
    return "\n".join(parts)


def _unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """Return (text, engine). Never raises."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(stream=data, file_type="pdf")
            text = "\n".join(page.get_text() for page in doc)
            if text.strip():
                return text, "pymupdf_text_layer"
            # scanned PDF without text layer: fall through to OCR attempt on first page image
            try:
                import pytesseract  # type: ignore
                if len(doc):
                    pix = doc[0].get_pixmap(dpi=200)
                    img = pytesseract.image_to_string(__import__("PIL.Image", fromlist=["Image"]).open(io.BytesIO(pix.tobytes("png"))), lang="eng+hin+mar")
                    return img, "tesseract"
            except Exception:
                pass
            return "", "pdf_no_text_layer_ocr_unavailable"
        except Exception:
            text = _pdf_text_naive(data)
            return (text, "pdf_naive_text_layer") if text.strip() else ("", "pdf_parse_unavailable")
    if lower.endswith((".jpg", ".jpeg", ".png")):
        try:
            import pytesseract  # type: ignore
            from PIL import Image  # type: ignore
            text = pytesseract.image_to_string(Image.open(io.BytesIO(data)), lang="eng+hin+mar")
            return text, "tesseract"
        except Exception:
            return "", "ocr_unavailable_manual_correction_needed"
    # txt / json / unknown
    try:
        return data.decode("utf-8", errors="ignore"), "plain_text"
    except Exception:
        return "", "unreadable"


def extract_invoice(text: str, engine: str = "rule_based") -> ExtractedInvoice:
    ex = ExtractedInvoice(engine=engine, raw_text_preview=text[:2000])
    if not text.strip():
        return ex
    low = text.lower()
    ex.injection_flag = any(re.search(p, low) for p in INJECTION_PATTERNS)

    m = re.search(r"(?:invoice\s*(no\.?|number|#))\s*[:#]?\s*([A-Za-z0-9\-/]+)", text, re.I)
    if m:
        ex.invoice_number = m.group(2)
    if not ex.invoice_number:
        m = re.search(r"\bINV[-/]?\d+\b", text, re.I)
        if m:
            ex.invoice_number = m.group(0)
    m = re.search(r"Purchase Order\s*(?:No\.?)?\s*[:#]?\s*([A-Za-z0-9\-/]+)", text, re.I)
    if m:
        ex.po_number = m.group(1)

    m = re.search(r"From\s*:\s*(.+)", text)
    if m:
        ex.supplier_name = m.group(1).strip()
    if not ex.supplier_name:
        m = re.search(r"Supplier\s*:\s*(.+)", text, re.I)
        if m:
            ex.supplier_name = m.group(1).strip()

    m = re.search(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b", text)
    if m:
        ex.supplier_gstin = m.group(1)

    for label, attr in (("Invoice Date", "invoice_date"), ("Date", "invoice_date"), ("Due Date", "due_date")):
        m = re.search(rf"{label}\s*[:\-]\s*(\d{{2}}[-/]\d{{2}}[-/]\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}\s+[A-Za-z]+\s+\d{{4}})", text, re.I)
        if m and getattr(ex, attr) is None:
            setattr(ex, attr, _date(m.group(1)))

    m = re.search(r"Account(?:\s*Number)?\s*[:\-]?\s*(\d[\d\s]{8,}\d)", text, re.I)
    if m:
        ex.bank_account = re.sub(r"\D", "", m.group(1))
    m = re.search(r"\b([A-Z]{4}0[A-Z0-9]{6})\b", text)
    if m:
        ex.bank_ifsc = m.group(1)
    m = re.search(r"Bank\s*:\s*(.+)", text, re.I)
    if m:
        ex.bank_name = m.group(1).strip()

    for label, attr in (("Subtotal", "subtotal"), ("Tax Total|GST", "tax_total"), ("Grand Total|Total Amount|Total Payable|Total", "total_amount")):
        m = re.search(rf"{label}\s*[:\-]?\s*{AMOUNT}", text, re.I)
        if m:
            setattr(ex, attr, _money(m.group(1)))
    if ex.total_amount is None:
        amounts = [a for a in re.findall(AMOUNT, text) if a.strip(",")]
        if amounts:
            try:
                ex.total_amount = _money(amounts[-1])
            except ValueError:
                pass

    # item rows: description | qty | unit_price | tax% | line_total   (also comma/space separated)
    for line in text.splitlines():
        m = re.match(r"\s*(.+?)[|,]\s*(\d+(?:\.\d+)?)\s*[|,]\s*([\d,]+(?:\.\d+)?)\s*(?:[|,]\s*(\d+(?:\.\d+)?)\s*)?[|,]\s*([\d,]+(?:\.\d+)?)\s*$", line)
        if m and "total" not in line.lower() and "subtotal" not in line.lower():
            desc = m.group(1).strip()
            if len(desc) >= 2:
                qty, price, total = float(m.group(2)), _money(m.group(3)), _money(m.group(5))
                tax = float(m.group(4)) if m.group(4) else 0.0
                ex.items.append(ExtractedItem(description=desc, quantity=qty, unit_price=price, tax_rate=tax, line_total=total))

    fields = [ex.invoice_number, ex.supplier_name or ex.supplier_gstin, ex.invoice_date, ex.total_amount, bool(ex.items)]
    ex.confidence = round(sum(1 for f in fields if f) / len(fields), 2)
    if engine.startswith("ocr_unavailable") or engine == "pdf_no_text_layer_ocr_unavailable":
        ex.confidence = 0.0
    return ex
