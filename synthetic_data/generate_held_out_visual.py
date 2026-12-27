"""Generate photo.png and scanned.pdf variants for the held-out fraud/edge cases
(overcharge, duplicate, changed_bank, changed_upi, unknown_supplier, receipt_only).

Does NOT touch extraction.py — strictly for honest held-out evaluation!
"""
import html
import json
import os
import subprocess
import tempfile

import fitz

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "synthetic_data", "held_out")
GT_PATH = os.path.join(OUT, "ground_truth.json")


def _find_browser() -> str:
    for c in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.isfile(c):
            return c
    raise RuntimeError("No headless browser found.")


def _render_png(text: str, out_png: str) -> None:
    browser = _find_browser()
    lines_html = "".join(f"<div class='line'>{html.escape(l)}</div>" for l in text.strip().splitlines())
    doc_html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin:0; padding:0; background:#fff; color:#000;
  font-family:"Nirmala UI","Segoe UI",Arial,sans-serif; font-size:28px; line-height:1.55; }}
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
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
    finally:
        if os.path.exists(hp):
            os.remove(hp)


meta = json.load(open(GT_PATH, encoding="utf-8"))
existing = {x["file"] for x in meta["invoices"]}
edge_typed = [x for x in meta["invoices"] if x["modality"] == "typed" and x["scenario"] != "clean"]

added = 0
for gt in edge_typed:
    text = open(os.path.join(OUT, gt["file"]), encoding="utf-8").read()
    stem = gt["file"].replace("_typed.txt", "")

    png_name = f"{stem}_photo.png"
    png_path = os.path.join(OUT, png_name)
    if png_name not in existing:
        _render_png(text, png_path)
        meta["invoices"].append({**gt, "file": png_name, "modality": "photo"})
        existing.add(png_name)
        added += 1

    pdf_name = f"{stem}_scanned.pdf"
    pdf_path = os.path.join(OUT, pdf_name)
    if pdf_name not in existing:
        if not os.path.exists(png_path):
            _render_png(text, png_path)
        doc = fitz.open()
        page = doc.new_page(width=612, height=418)
        page.insert_image(page.rect, stream=open(png_path, "rb").read())
        doc.save(pdf_path)
        doc.close()
        meta["invoices"].append({**gt, "file": pdf_name, "modality": "scanned"})
        existing.add(pdf_name)
        added += 1

with open(GT_PATH, "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=2)

print(f"Added {added} visual (photo + scanned) held-out fraud/edge files (total={len(meta['invoices'])}).")
