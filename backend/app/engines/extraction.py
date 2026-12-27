"""Rule-based extraction (works offline, no LLM key needed).

PDF text layer via PyMuPDF when available; images via Tesseract when the
binary is present. Otherwise extraction is empty/low-confidence and the owner
corrects fields in the UI (audited) before verification — never guessed.
"""
import io
import os
import re
import shutil
from datetime import date, datetime

from pydantic import BaseModel

from app.config import get_settings

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
WINDOWS_TESSERACT_DEFAULT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
LOCAL_TESSDATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tessdata"))
OCR_LANGS = "eng+hin+mar"


def normalize_devanagari_digits(text: str) -> str:
    """Convert Devanagari digits (०-९) to ASCII digits (0-9) for reliable parsing."""
    return text.translate(DEVANAGARI_DIGITS)


UPI_TOKEN = r"[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z0-9]{2,32}"


def is_valid_upi_id(value: str | None) -> bool:
    """Validate UPI ID syntax: handle@psp with NO dot allowed after '@' (dots = email)."""
    if not value:
        return False
    v = value.strip()
    if "@" not in v:
        return False
    local, _, domain = v.partition("@")
    if not local or not domain or "." in domain or "@" in domain:
        return False
    return bool(re.fullmatch(UPI_TOKEN, v))


def extract_upi_id(text: str) -> str | None:
    """Extract a UPI ID without confusing it with email addresses (dot after '@' = email)."""
    # Prefer explicitly labeled UPI IDs first
    for m in re.finditer(rf"(?:UPI(?:\s*(?:ID|VPA|आयडी))?|यूपीआई(?:\s*आयडी)?)\s*[:\-]?\s*([^\s,;|]+)", text, re.I):
        cand = m.group(1).strip(".,;:()[]{}<>\"'")
        if is_valid_upi_id(cand):
            return cand.lower()
    # Fallback: scan standalone tokens, rejecting anything with '.' after '@'
    for m in re.finditer(rf"(?<![\w.\-])({UPI_TOKEN})(?![\w.\-])", text):
        cand = m.group(1)
        if is_valid_upi_id(cand):
            return cand.lower()
    return None


def _configure_tesseract():
    import pytesseract  # type: ignore
    s = get_settings()
    candidates = [
        s.tesseract_cmd.strip() if s.tesseract_cmd else "",
        shutil.which("tesseract") or "",
        WINDOWS_TESSERACT_DEFAULT,
    ]
    for cmd in candidates:
        if cmd and os.path.isfile(cmd):
            pytesseract.pytesseract.tesseract_cmd = cmd
            break
    return pytesseract


def _tessdata_config(pytesseract) -> tuple[str, str]:
    """Configure TESSDATA_PREFIX (avoids Windows quote bugs) and return ('', lang_string)."""
    s = get_settings()
    tessdir = ""
    if s.tessdata_dir and os.path.isdir(s.tessdata_dir):
        tessdir = os.path.abspath(s.tessdata_dir)
    elif os.path.isdir(LOCAL_TESSDATA_DIR) and any(
        os.path.isfile(os.path.join(LOCAL_TESSDATA_DIR, f"{l}.traineddata")) for l in ("hin", "mar")
    ):
        tessdir = LOCAL_TESSDATA_DIR
    if tessdir:
        os.environ["TESSDATA_PREFIX"] = tessdir
    try:
        avail = set(pytesseract.get_languages(config=""))
    except Exception:
        avail = {"eng"}
    chosen = [l for l in ("eng", "hin", "mar") if l in avail]
    lang = "+".join(chosen) if chosen else "eng"
    return "", lang


def _ocr_image_eng_only(img) -> str:
    """Second eng-only OCR pass strictly for ASCII code fields (PO, inv#, acct, IFSC, UPI)."""
    try:
        pytesseract = _configure_tesseract()
        _tessdata_config(pytesseract)
        return pytesseract.image_to_string(img, lang="eng", config="")
    except Exception:
        return ""


def _merge_code_fields_from_eng(primary_text: str, eng_text: str) -> str:
    """Append clean ASCII code-field lines from the eng-only OCR pass when missing/garbled."""
    if not eng_text.strip():
        return primary_text
    extras: list[str] = []
    # PO number: match explicit PO-XXXX token from eng pass (never guess from unrelated digits)
    po_m = re.search(r"\b(PO[-/]\d{2,8})\b", eng_text, re.I)
    if po_m:
        po_val = po_m.group(1).upper()
        if not re.search(r"\bPO[-/]\d{2,8}\b", primary_text, re.I):
            extras.append(f"PO No: {po_val}")
    # Invoice number
    if not re.search(r"\bINV[-/][A-Za-z0-9\-/]+\b", primary_text, re.I):
        inv_m = re.search(r"\b(INV[-/][A-Za-z0-9\-/]+)\b", eng_text, re.I)
        if inv_m:
            extras.append(f"Invoice No: {inv_m.group(1)}")
    # IFSC
    if not re.search(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", primary_text):
        ifsc_m = re.search(r"(?:IFSC)\s*[:\-]?\s*([A-Z]{4}[0O][A-Z0-9]{6})\b", eng_text, re.I)
        if ifsc_m:
            raw = ifsc_m.group(1).upper()
            extras.append(f"IFSC: {raw[:4]}0{raw[5:]}")
    # UPI ID (dot after '@' rejected by is_valid_upi_id)
    if not extract_upi_id(primary_text):
        upi_val = extract_upi_id(eng_text)
        if upi_val:
            extras.append(f"UPI ID: {upi_val}")
    if extras:
        return primary_text + "\n" + "\n".join(extras)
    return primary_text


def _ocr_image(img) -> tuple[str, float, str]:
    """OCR a PIL image with Tesseract (eng+hin+mar) + eng-only second pass for code fields."""
    pytesseract = _configure_tesseract()
    config, lang = _tessdata_config(pytesseract)
    data = pytesseract.image_to_data(img, lang=lang, config=config, output_type=pytesseract.Output.DICT)
    words: list[str] = []
    confs: list[float] = []
    n = len(data.get("text", []))
    prev_line = None
    for i in range(n):
        w = (data["text"][i] or "").strip()
        if not w:
            continue
        line_key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if prev_line is not None and line_key != prev_line:
            words.append("\n")
        prev_line = line_key
        words.append(w)
        try:
            c = float(data["conf"][i])
            if c >= 0:
                confs.append(c)
        except (ValueError, TypeError):
            pass
    # Join words cleanly without extra spaces around newlines
    raw_lines = " ".join(words).split("\n")
    text = "\n".join(line.strip() for line in raw_lines if line.strip())
    if not text.strip():
        text = pytesseract.image_to_string(img, lang=lang, config=config)
    # Second eng-only OCR pass for ASCII code fields (PO, invoice #, IFSC, UPI)
    eng_text = _ocr_image_eng_only(img)
    text = _merge_code_fields_from_eng(text, eng_text)
    mean_conf = round((sum(confs) / len(confs)) / 100.0, 2) if confs else 0.0
    return text, mean_conf, lang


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
    upi_id: str | None = None
    total_from_fallback: bool = False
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

AMOUNT = r"₹?\s*([\d,]+\.\d{2}|[\d.]+,\d{2}|[\d,]+)"


def _money(s: str) -> float:
    s = s.strip()
    # OCR sometimes reads decimal '.' as ',' (e.g. '6200,00' -> 6200.00, NOT 620000!)
    if re.fullmatch(r"[\d.]+,\d{2}", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    return float(s)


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


def extract_text_with_confidence(filename: str, data: bytes) -> tuple[str, str, float | None]:
    """Return (text, engine, ocr_confidence_0_to_1_or_None). Never raises."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(stream=data, filetype="pdf")
            text = "\n".join(page.get_text() for page in doc)
            if text.strip():
                return text, "pymupdf_text_layer", None
            # Scanned PDF without text layer: OCR ALL pages with Tesseract (eng+hin+mar)
            try:
                from PIL import Image  # type: ignore
                page_texts: list[str] = []
                page_confs: list[float] = []
                lang_used = "eng"
                for page in doc:
                    pix = page.get_pixmap(dpi=200)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ptxt, pconf, lang_used = _ocr_image(img)
                    if ptxt.strip():
                        page_texts.append(ptxt)
                        page_confs.append(pconf)
                combined = "\n".join(page_texts)
                avg_conf = round(sum(page_confs) / len(page_confs), 2) if page_confs else 0.0
                if combined.strip():
                    return combined, f"tesseract:{lang_used}", avg_conf
                return "", f"tesseract_empty:{lang_used}", 0.0
            except Exception as exc:
                return "", f"pdf_no_text_layer_ocr_unavailable:{type(exc).__name__}", 0.0
        except Exception:
            text = _pdf_text_naive(data)
            return (text, "pdf_naive_text_layer", None) if text.strip() else ("", "pdf_parse_unavailable", 0.0)
    if lower.endswith((".jpg", ".jpeg", ".png")):
        try:
            from PIL import Image  # type: ignore
            img = Image.open(io.BytesIO(data))
            txt, conf, lang_used = _ocr_image(img)
            if txt.strip():
                return txt, f"tesseract:{lang_used}", conf
            return "", f"tesseract_empty:{lang_used}", 0.0
        except Exception as exc:
            return "", f"ocr_unavailable_manual_correction_needed:{type(exc).__name__}", 0.0
    # txt / json / unknown
    try:
        return data.decode("utf-8", errors="ignore"), "plain_text", None
    except Exception:
        return "", "unreadable", 0.0


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """Backwards-compatible wrapper returning (text, engine)."""
    text, engine, _conf = extract_text_with_confidence(filename, data)
    return text, engine


def extract_invoice(text: str, engine: str = "rule_based", ocr_confidence: float | None = None) -> ExtractedInvoice:
    ex = ExtractedInvoice(engine=engine, raw_text_preview=text[:2000])
    if not text.strip():
        return ex
    # Normalize Devanagari digits (०-९ -> 0-9) before structured field parsing
    text = normalize_devanagari_digits(text)
    low = text.lower()
    ex.injection_flag = any(re.search(p, low) for p in INJECTION_PATTERNS)

    # Reject anything with a dot after '@' (emails like name@gmail.com or name@bank.in are NOT UPI IDs)
    m = re.search(
        r"(?:invoice\s*(?:no\.?|number|#)|बिल\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|पावती\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|इनवॉइस\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|बीजक\s*(?:क्र\.?|क्रमांक|नंबर))\s*[:#\-]?\s*([A-Za-z0-9\u0900-\u097F\-/]+)",
        text, re.I,
    )
    if m:
        ex.invoice_number = m.group(1).strip()
    if not ex.invoice_number:
        m = re.search(r"\bINV[-/]?\d+\b", text, re.I)
        if m:
            ex.invoice_number = m.group(0)

    m = re.search(
        r"(?:Purchase\s*Order\s*(?:No\.?|#)?|PO\s*(?:No\.?|#)|खरेदी\s*ऑर्डर\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|क्रय\s*आदेश\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|ऑर्डर\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?))\s*[:#\-]?\s*([A-Za-z0-9\u0900-\u097F\-/]+)",
        text, re.I,
    )
    if m:
        ex.po_number = m.group(1).strip()
    # Prefer clean explicit PO-XXXX token from eng-only second pass if primary looked garbled (e.g. '70-1001')
    eng_po = re.search(r"\bPO\s*No\s*:\s*(PO[-/]\d{2,8})\b", text, re.I)
    if eng_po and (not ex.po_number or not ex.po_number.upper().startswith("PO")):
        ex.po_number = eng_po.group(1).upper()

    m = re.search(
        r"(?:From|Supplier|विक्रेता|पुरवठादार|सप्लायर|प्रेषक)\s*[:\-]\s*(.+)",
        text, re.I,
    )
    if m:
        ex.supplier_name = m.group(1).strip()

    m = re.search(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b", text)
    if m:
        ex.supplier_gstin = m.group(1)

    date_pat = r"(\d{2}[-/]\d{2}[-/]\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4})"
    for label, attr in (
        (r"Invoice\s*Date|बिल\s*दिनांक|पावती\s*दिनांक", "invoice_date"),
        (r"Date|दिनांक|तारीख", "invoice_date"),
        (r"Due\s*Date|देय\s*दिनांक|देय\s*तारीख|अंतिम\s*तारीख", "due_date"),
    ):
        m = re.search(rf"(?:{label})\s*[:\-]\s*{date_pat}", text, re.I)
        if m and getattr(ex, attr) is None:
            setattr(ex, attr, _date(m.group(1)))

    m = re.search(
        r"(?:Account(?:\s*(?:Number|No\.?))?|खाता\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|खाते\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|बँक\s*खाते\s*(?:क्र\.?|क्रमांक|नंबर)?|बैंक\s*खाता\s*(?:क्र\.?|क्रमांक|नंबर)?)\s*[:\-]?\s*(\d[\d\s]{8,}\d)",
        text, re.I,
    )
    if m:
        ex.bank_account = re.sub(r"\D", "", m.group(1))
    m = re.search(r"\b([A-Z]{4}0[A-Z0-9]{6})\b", text)
    if m:
        ex.bank_ifsc = m.group(1)
    else:
        # OCR often reads mandatory '0' at position 5 of an IFSC code as capital 'O'
        m = re.search(r"(?:IFSC|आयएफएससी)\s*[:\-]?\s*([A-Z]{4}[0O][A-Z0-9]{6})\b", text, re.I)
        if m:
            raw_ifsc = m.group(1).upper()
            ex.bank_ifsc = raw_ifsc[:4] + "0" + raw_ifsc[5:]
    m = re.search(r"(?:Bank|बैंक|बँक)\s*[:\-]\s*(.+)", text, re.I)
    if m:
        ex.bank_name = m.group(1).strip()

    ex.upi_id = extract_upi_id(text)

    for label, attr in (
        (r"Subtotal|उप[\-\s]?कुल|उप[\-\s]?एकूण", "subtotal"),
        (r"Tax\s*Total|GST|जीएसटी|टॅक्स", "tax_total"),
        (r"Grand\s*Total|Total\s*Amount|Total\s*Payable|(?<!Sub)Total|कुल\s*राशि|कुल\s*रकम|कुल\s*योग|एकूण\s*रक्कम|(?<!उप[\-\s])कुल|(?<!उप[\-\s])एकूण", "total_amount"),
    ):
        m = re.search(rf"(?:{label})\s*[:\-]?\s*{AMOUNT}", text, re.I)
        if m:
            setattr(ex, attr, _money(m.group(1)))
    if ex.total_amount is None:
        # Never fall back to digits inside IFSC, GSTIN, Account, UPI, Phone, or Date lines
        skip_line = re.compile(r"\b(?:IFSC|GSTIN|Account|UPI|Date|Email|Phone|Tel)\b|खाता|खाते|दिनांक|आयएफएससी", re.I)
        safe_lines = "\n".join(l for l in text.splitlines() if not skip_line.search(l))
        amounts = [a for a in re.findall(AMOUNT, safe_lines) if a.strip(",")]
        if amounts:
            try:
                ex.total_amount = _money(amounts[-1])
                ex.total_from_fallback = True
            except ValueError:
                pass

    # item rows: description | qty | unit_price | tax% | line_total   (also comma separated)
    skip_words = ("total", "subtotal", "कुल", "एकूण", "उपकुल", "उप एकूण", "उप-कुल")
    for line in text.splitlines():
        m = re.match(r"\s*(.+?)[|,]\s*(\d+(?:\.\d+)?)\s*[|,]\s*₹?\s*([\d,]+(?:\.\d+)?)\s*(?:[|,]\s*(\d+(?:\.\d+)?)\s*)?[|,]\s*₹?\s*([\d,]+(?:\.\d+)?)\s*$", line)
        if m and not any(w in line.lower() for w in skip_words):
            desc = m.group(1).strip()
            if len(desc) >= 2:
                qty, price, total = float(m.group(2)), _money(m.group(3)), _money(m.group(5))
                tax = float(m.group(4)) if m.group(4) else 0.0
                ex.items.append(ExtractedItem(description=desc, quantity=qty, unit_price=price, tax_rate=tax, line_total=total))

    fields = [ex.invoice_number, ex.supplier_name or ex.supplier_gstin, ex.invoice_date, ex.total_amount, bool(ex.items)]
    field_conf = round(sum(1 for f in fields if f) / len(fields), 2)
    if ocr_confidence is not None:
        ex.confidence = round(min(field_conf, max(0.0, ocr_confidence)), 2)
    else:
        ex.confidence = field_conf
    if engine.startswith(("ocr_unavailable", "pdf_no_text_layer_ocr_unavailable", "tesseract_empty")):
        ex.confidence = 0.0
    return ex
