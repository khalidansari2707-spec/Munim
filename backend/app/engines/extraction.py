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
    """Strip zero-width joiners/marks (e.g. Marathi ZWJ) and convert Devanagari digits (०-९ -> 0-9)."""
    cleaned = text.replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
    return cleaned.translate(DEVANAGARI_DIGITS)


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


def _preprocess_for_ocr(img):
    """General, lightweight grayscale + autocontrast preprocessing for cleaner Tesseract OCR."""
    try:
        from PIL import ImageOps  # type: ignore
        gray = ImageOps.grayscale(img)
        return ImageOps.autocontrast(gray, cutoff=1)
    except Exception:
        return img


def _ocr_image_eng_only(img) -> str:
    """Second eng-only OCR pass strictly for ASCII code fields (PO, inv#, acct, IFSC, UPI)."""
    try:
        pytesseract = _configure_tesseract()
        _tessdata_config(pytesseract)
        prep = _preprocess_for_ocr(img)
        t3 = pytesseract.image_to_string(prep, lang="eng", config="--psm 3")
        t6 = pytesseract.image_to_string(prep, lang="eng", config="--psm 6")
        # Return both passes (kept strictly separate from primary_text so totals/items are never polluted)
        return t3 + "\n" + t6
    except Exception:
        return ""


def _ocr_image(img) -> tuple[str, float, str, str]:
    """OCR a PIL image with Tesseract (eng+hin+mar) + SEPARATE eng-only pass for code fields.

    Returns (primary_text, mean_conf_0_to_1, lang_used, eng_text).
    Never appends eng_text into primary_text so totals/items can NEVER be polluted.
    """
    pytesseract = _configure_tesseract()
    config, lang = _tessdata_config(pytesseract)
    # Use image_to_string (default psm 3) for cleaner line breaks & Devanagari spacing
    text = pytesseract.image_to_string(img, lang=lang, config=config)
    # Use image_to_data strictly to measure mean OCR confidence
    confs: list[float] = []
    try:
        data = pytesseract.image_to_data(img, lang=lang, config=config, output_type=pytesseract.Output.DICT)
        for i, w in enumerate(data.get("text", [])):
            if not (w or "").strip():
                continue
            try:
                c = float(data["conf"][i])
                if c >= 0:
                    confs.append(c)
            except (ValueError, TypeError):
                pass
    except Exception:
        pass
    eng_text = _ocr_image_eng_only(img)
    mean_conf = round((sum(confs) / len(confs)) / 100.0, 2) if confs else 0.0
    return text, mean_conf, lang, eng_text


def _has_devanagari_digits(raw_str: str) -> bool:
    return any("\u0966" <= ch <= "\u096f" for ch in raw_str)


def _extract_labeled_ifsc(text: str) -> str | None:
    """Extract an Indian 11-char IFSC (AAAA0XXXXXX) from a labeled IFSC line or strict pattern.

    General rule only:
    - Collapse whitespace accidentally inserted by OCR inside the 11-char token.
    - Normalize position-5 'O' (capital letter O) to mandatory '0'.
    - NEVER guess missing characters or alter bank prefix letters.
    """
    m = re.search(r"\b([A-Z]{4}0[A-Z0-9]{6})\b", text)
    if m:
        return m.group(1)
    m = re.search(r"(?:IFSC|आयएफएससी)(?:\s*CODE)?\s*[:\-]?\s*([A-Z]{4}\s*[0O]\s*[A-Z0-9](?:\s*[A-Z0-9]){5})(?![A-Z0-9])", text, re.I)
    if m:
        cand = re.sub(r"\s+", "", m.group(1)).upper()
        if len(cand) == 11 and cand[:4].isalpha() and cand[4] in ("0", "O") and cand[5:].isalnum():
            return cand[:4] + "0" + cand[5:]
    return None


def _apply_eng_code_fields(ex: "ExtractedInvoice", raw_primary_text: str, eng_text: str) -> None:
    """Safely fill/repair ASCII code fields from the separate eng-only OCR pass.

    Hard rules:
    - Never overwrite a primary value that already came from Devanagari digits.
    - Never touch supplier_name, invoice_date, items, subtotal, tax, or total_amount.
    - Never guess an IFSC or PO.
    """
    if not eng_text or not eng_text.strip():
        return
    # Invoice number: fill only if primary missed it
    if not ex.invoice_number:
        m = re.search(r"\b(INV[-/][A-Za-z0-9\-/]+)\b", eng_text, re.I)
        if m:
            ex.invoice_number = m.group(1)
    # Bank IFSC: fill only if primary missed it (uses strict _extract_labeled_ifsc)
    if not ex.bank_ifsc:
        ifsc_eng = _extract_labeled_ifsc(eng_text)
        if ifsc_eng:
            ex.bank_ifsc = ifsc_eng
    # UPI ID: fill only if primary missed it (dots after '@' rejected as emails)
    if not ex.upi_id:
        u = extract_upi_id(eng_text)
        if u:
            ex.upi_id = u
    # PO number: NEVER overwrite Devanagari digits with garbled eng-only digits
    raw_po_m = re.search(
        r"(?:Purchase\s*Order\s*(?:No\.?|#)?|PO\s*(?:No\.?|#)|खरेदी\s*ऑर्डर\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)?|क्रय\s*आदेश\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)?|ऑर्डर\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)?)\s*[:#\-\.]?\s*([^\s\n]+)",
        raw_primary_text, re.I,
    )
    raw_po_val = raw_po_m.group(1).strip() if raw_po_m else ""
    primary_has_dev_digits = _has_devanagari_digits(raw_po_val)
    eng_po_prefix_m = re.search(r"\b(PO[-/](?:[A-Z]{1,6}[-/])?)[A-Za-z0-9]+", eng_text, re.I)

    if ex.po_number and ex.po_number.upper().startswith("PO-"):
        return  # primary already got a clean PO- code
    if ex.po_number and primary_has_dev_digits:
        # Primary read the Devanagari digits cleanly (e.g. '70-१००१' -> '70-1001',
        # or '70-AB-१०१' -> '70-AB-101'); eng-only confirms the Latin prefix ('PO-' or 'PO-AB-').
        # Keep the PRIMARY normalized digits strictly untouched!
        dm = re.search(r"[-/](\d{2,8})$", ex.po_number)
        if dm and eng_po_prefix_m:
            ex.po_number = f"{eng_po_prefix_m.group(1).upper()}{dm.group(1)}"
        return
    if not ex.po_number and not primary_has_dev_digits:
        em = re.search(r"\b(PO[-/](?:[A-Z]{1,6}[-/])?\d{2,8})\b", eng_text, re.I)
        if em:
            ex.po_number = em.group(1).upper()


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

AMOUNT = r"(?:₹|Rs\.?|INR)?\s*([\d,]+\.\d{2}|[\d.]+,\d{2}|[\d,]+)"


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


def _is_generic_header_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) < 3 or len(s) > 100:
        return True
    # Skip labeled key:value lines, dates, GSTINs, emails, phones, pure numbers
    if ":" in s or "@" in s:
        return True
    if re.search(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", s):
        return True
    if re.fullmatch(r"[\d\s\-+/.,₹RsINR]+", s, re.I):
        return True
    generic = re.compile(
        r"^(?:tax\s+invoice|invoice|proforma\s+invoice|bill(?:\s+of\s+supply)?|cash\s+memo|receipt|"
        r"payment\s+successful|payment\s+receipt|original(?:\s+for\s+recipient)?|duplicate|"
        r"triplicate|page\s+\d+|bank\s+details|item|description|qty|quantity|unit\s+price|rate|amount|"
        r"total|subtotal|grand\s+total|gst|dummy\s+test\s+data.*)$",
        re.I,
    )
    if generic.match(s):
        return True
    return not bool(re.search(r"[A-Za-z\u0900-\u097F]{2,}", s))


def _extract_header_supplier(text: str) -> str | None:
    """Read supplier name from invoice header when no 'Supplier:' / 'From:' label is present."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    # Never guess supplier on receipt-only payment screenshots
    low_all = text.lower()
    if "payment successful" in low_all and "invoice" not in low_all:
        return None
    # Prefer the non-generic line immediately preceding a 'TAX INVOICE' / 'INVOICE' banner
    for i, line in enumerate(lines[:8]):
        if re.fullmatch(r"(?:tax\s+)?invoice", line, re.I) and i > 0:
            cand = lines[i - 1]
            if not _is_generic_header_line(cand):
                return cand
    # Otherwise take the first valid non-generic header line in the top 5 lines
    for line in lines[:5]:
        if re.search(r"^(?:Contact|Mobile|Phone|Tel|Email|GSTIN|Invoice|Bill|Date|PO|Order|Address|To|Buyer|Bill\s+To)\b", line, re.I):
            continue
        if not _is_generic_header_line(line):
            return line
    return None


def _parse_money_strict(tok: str) -> float | None:
    cleaned = re.sub(r"^(?:₹|Rs\.?|INR)\s*", "", tok.strip(), flags=re.I).strip()
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?|\d+,\d{2}", cleaned):
        return None
    try:
        return _money(cleaned)
    except ValueError:
        return None


def _extract_vertical_table_items(text: str) -> list[ExtractedItem]:
    """Parse PDF table rows extracted one cell per line (e.g. Item / Qty / Unit Price / Amount).

    Stops immediately at Total / Subtotal / Bank Details / footer markers so summary rows
    are NEVER treated as items.
    """
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    items: list[ExtractedItem] = []
    hdr_desc = re.compile(r"^(?:item|items|item\s+name|description|particulars|product|goods)$", re.I)
    hdr_qty = re.compile(r"^(?:qty|qty\.?|quantity|nos\.?)$", re.I)
    hdr_price = re.compile(r"^(?:unit\s+price|rate|price|unit\s+rate)$", re.I)
    hdr_amt = re.compile(r"^(?:amount|total|line\s+total|value)$", re.I)
    stop_pat = re.compile(
        r"^(?:total|sub[\-\s]?total|grand\s+total|total\s+amount|total\s+payable|net\s+total|"
        r"tax|gst|cgst|sgst|igst|bank\s+details|account\s+no|ifsc|upi|notes?|terms|dummy\s+test|"
        r"कुल|एकूण|उप[\-\s]?कुल|उप[\-\s]?एकूण)\b",
        re.I,
    )

    start_idx = None
    for i in range(len(lines) - 3):
        if (
            hdr_desc.match(lines[i])
            and hdr_qty.match(lines[i + 1])
            and hdr_price.match(lines[i + 2])
            and hdr_amt.match(lines[i + 3])
        ):
            start_idx = i + 4
            break

    if start_idx is None:
        return items

    i = start_idx
    while i < len(lines):
        desc = lines[i]
        if stop_pat.match(desc) or ":" in desc:
            break
        if i + 3 >= len(lines):
            break
        qty = _parse_money_strict(lines[i + 1])
        price = _parse_money_strict(lines[i + 2])
        amt = _parse_money_strict(lines[i + 3])
        if qty is not None and price is not None and amt is not None and len(desc) >= 2:
            items.append(ExtractedItem(
                description=desc,
                quantity=qty,
                unit_price=price,
                tax_rate=0.0,
                line_total=amt,
            ))
            i += 4
        else:
            break
    return items


def _unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")


def extract_text_with_eng_pass(filename: str, data: bytes) -> tuple[str, str, float | None, str]:
    """Return (primary_text, engine, ocr_confidence_0_to_1_or_None, eng_code_text). Never raises."""
    lower = filename.lower()
    if lower.endswith(".pdf"):
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(stream=data, filetype="pdf")
            text = "\n".join(page.get_text() for page in doc)
            if text.strip():
                return text, "pymupdf_text_layer", None, ""
            # Scanned PDF without text layer: OCR ALL pages with Tesseract (eng+hin+mar) + separate eng pass
            try:
                from PIL import Image  # type: ignore
                page_texts: list[str] = []
                page_eng_texts: list[str] = []
                page_confs: list[float] = []
                lang_used = "eng"
                for page in doc:
                    pix = page.get_pixmap(dpi=200)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ptxt, pconf, lang_used, peng = _ocr_image(img)
                    if ptxt.strip():
                        page_texts.append(ptxt)
                        page_confs.append(pconf)
                    if peng.strip():
                        page_eng_texts.append(peng)
                combined = "\n".join(page_texts)
                combined_eng = "\n".join(page_eng_texts)
                avg_conf = round(sum(page_confs) / len(page_confs), 2) if page_confs else 0.0
                if combined.strip():
                    return combined, f"tesseract:{lang_used}", avg_conf, combined_eng
                return "", f"tesseract_empty:{lang_used}", 0.0, combined_eng
            except Exception as exc:
                return "", f"pdf_no_text_layer_ocr_unavailable:{type(exc).__name__}", 0.0, ""
        except Exception:
            text = _pdf_text_naive(data)
            return (text, "pdf_naive_text_layer", None, "") if text.strip() else ("", "pdf_parse_unavailable", 0.0, "")
    if lower.endswith((".jpg", ".jpeg", ".png")):
        try:
            from PIL import Image  # type: ignore
            img = Image.open(io.BytesIO(data))
            txt, conf, lang_used, eng_txt = _ocr_image(img)
            if txt.strip():
                return txt, f"tesseract:{lang_used}", conf, eng_txt
            return "", f"tesseract_empty:{lang_used}", 0.0, eng_txt
        except Exception as exc:
            return "", f"ocr_unavailable_manual_correction_needed:{type(exc).__name__}", 0.0, ""
    # txt / json / unknown
    try:
        return data.decode("utf-8", errors="ignore"), "plain_text", None, ""
    except Exception:
        return "", "unreadable", 0.0, ""


def extract_text_with_confidence(filename: str, data: bytes) -> tuple[str, str, float | None]:
    """Backwards-compatible wrapper returning (text, engine, ocr_confidence)."""
    text, engine, conf, _eng = extract_text_with_eng_pass(filename, data)
    return text, engine, conf


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """Backwards-compatible wrapper returning (text, engine)."""
    text, engine, _conf, _eng = extract_text_with_eng_pass(filename, data)
    return text, engine


def extract_invoice(
    text: str,
    engine: str = "rule_based",
    ocr_confidence: float | None = None,
    eng_code_text: str = "",
) -> ExtractedInvoice:
    ex = ExtractedInvoice(engine=engine, raw_text_preview=text[:2000])
    if not text.strip():
        return ex
    raw_primary_text = text.replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
    # Strip ZWJ/ZWNJ & normalize Devanagari digits (०-९ -> 0-9) before structured field parsing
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
        r"(?:Purchase\s*Order\s*(?:No\.?|#)?|PO\s*(?:No\.?|#)|खरेदी\s*ऑर्डर\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|क्रय\s*आदेश\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?)|ऑर्डर\s*(?:क्र\.?|क्रमांक|नंबर|नं\.?))\s*[:#\-\.]?\s*([A-Za-z0-9\u0900-\u097F\-/]+)",
        text, re.I,
    )
    if m:
        ex.po_number = m.group(1).strip()

    m = re.search(
        r"(?:From|Supplier|विक्रेता|पुरवठादार|सप्लायर|प्रेषक)\s*[:\-]\s*(.+)",
        text, re.I,
    )
    if m:
        ex.supplier_name = m.group(1).strip()
    if not ex.supplier_name:
        ex.supplier_name = _extract_header_supplier(text)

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
    ex.bank_ifsc = _extract_labeled_ifsc(text)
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
        # Never fall back to digits inside IFSC, GSTIN, Account, UPI, Phone, PO, or Date lines
        skip_line = re.compile(r"\b(?:IFSC|GSTIN|Account|UPI|Date|Email|Phone|Tel|PO\s*No|Purchase\s*Order)\b|खाता|खाते|दिनांक|आयएफएससी|ऑर्डर|आदेश", re.I)
        safe_lines = "\n".join(l for l in text.splitlines() if not skip_line.search(l))
        amounts = [a for a in re.findall(AMOUNT, safe_lines) if a.strip(",")]
        if amounts:
            try:
                ex.total_amount = _money(amounts[-1])
                ex.total_from_fallback = True
            except ValueError:
                pass

    # item rows: description | qty | unit_price [| tax%] | line_total  (keep '|' and ',' separate so '1000,00' is never split!)
    skip_words = ("total", "subtotal", "कुल", "एकूण", "उपकुल", "उप एकूण", "उप-कुल")
    num_tok = r"₹?\s*([\d,]+\.\d{2}|[\d.]+,\d{2}|[\d,]+(?:\.\d+)?)"
    pipe_pat = re.compile(rf"^\s*(.+?)\|\s*(\d+(?:\.\d+)?)\s*\|\s*{num_tok}\s*(?:\|\s*(\d+(?:\.\d+)?)\s*)?\|\s*{num_tok}\s*$")
    comma_pat = re.compile(r"^\s*(.+?),\s*(\d+(?:\.\d+)?)\s*,\s*₹?\s*(\d+(?:\.\d+)?)\s*(?:,\s*(\d+(?:\.\d+)?)\s*)?,\s*₹?\s*(\d+(?:\.\d+)?)\s*$")
    for line in text.splitlines():
        m = (pipe_pat if "|" in line else comma_pat).match(line)
        if m and not any(w in line.lower() for w in skip_words):
            desc = m.group(1).strip()
            if len(desc) >= 2:
                qty, price, total = float(m.group(2)), _money(m.group(3)), _money(m.group(5))
                tax = float(m.group(4)) if m.group(4) else 0.0
                ex.items.append(ExtractedItem(description=desc, quantity=qty, unit_price=price, tax_rate=tax, line_total=total))

    # Fallback: vertical cell-per-line PDF tables (e.g. PyMuPDF Item / Qty / Unit Price / Amount)
    if not ex.items:
        ex.items.extend(_extract_vertical_table_items(text))

    # If no subtotal is printed and there is no tax, derive subtotal from extracted item amounts
    if ex.items and ex.subtotal is None and not ex.tax_total:
        ex.subtotal = round(sum(i.line_total for i in ex.items), 2)

    # Apply separate eng-only pass ONLY to missing/garbled ASCII code fields (never Devanagari digits, totals, or items)
    _apply_eng_code_fields(ex, raw_primary_text, eng_code_text)

    fields = [ex.invoice_number, ex.supplier_name or ex.supplier_gstin, ex.invoice_date, ex.total_amount, bool(ex.items)]
    field_conf = round(sum(1 for f in fields if f) / len(fields), 2)
    if ocr_confidence is not None:
        ex.confidence = round(min(field_conf, max(0.0, ocr_confidence)), 2)
    else:
        ex.confidence = field_conf
    if engine.startswith(("ocr_unavailable", "pdf_no_text_layer_ocr_unavailable", "tesseract_empty")):
        ex.confidence = 0.0
    return ex
