"""Import & inspect organizer starter files from synthetic_data/organizer/.

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\import_organizer.py
"""
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app.engines.extraction import extract_invoice, extract_text_with_confidence

ORG_DIR = os.path.join(ROOT, "synthetic_data", "organizer")
SUPPORTED = (".txt", ".pdf", ".jpg", ".jpeg", ".png", ".json")


def run():
    os.makedirs(ORG_DIR, exist_ok=True)
    files = sorted(f for f in os.listdir(ORG_DIR) if f.lower().endswith(SUPPORTED))
    if not files:
        print(f"No invoice files found in {ORG_DIR}.")
        print("Drop .txt/.pdf/.jpg/.png organizer files there and re-run.")
        return []
    results = []
    for fname in files:
        fpath = os.path.join(ORG_DIR, fname)
        with open(fpath, "rb") as f:
            data = f.read()
        text, engine, ocr_conf = extract_text_with_confidence(fname, data)
        ex = extract_invoice(text, engine, ocr_confidence=ocr_conf)
        row = {
            "file": fname,
            "source": "organizer",
            "engine": engine,
            "ocr_confidence": ocr_conf,
            "confidence": ex.confidence,
            "supplier_name": ex.supplier_name,
            "invoice_number": ex.invoice_number,
            "invoice_date": str(ex.invoice_date) if ex.invoice_date else None,
            "po_number": ex.po_number,
            "total_amount": ex.total_amount,
            "bank_account": ex.bank_account,
            "bank_ifsc": ex.bank_ifsc,
            "upi_id": ex.upi_id,
            "items_count": len(ex.items),
            "injection_flag": ex.injection_flag,
        }
        results.append(row)
        print(f"[{fname}] engine={engine} conf={ex.confidence} inv={ex.invoice_number} total={ex.total_amount} upi={ex.upi_id}")
    out_path = os.path.join(ORG_DIR, "import_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(results)} result(s) to {out_path}")
    return results


if __name__ == "__main__":
    run()
