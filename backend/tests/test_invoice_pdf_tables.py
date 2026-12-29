"""Regression test for real PDF invoice (Invoice_11_Ganesh.pdf): header supplier, vertical table, subtotal, PO diffs."""
import os
from datetime import date, timedelta

from app.database.session import utcnow
from app.engines.extraction import extract_invoice, extract_text_with_eng_pass
from app.models.business import SupplierBankAccount
from tests.conftest import TestingSession

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "Invoice_11_Ganesh.pdf")


def test_extract_ganesh_pdf_header_table_subtotal():
    with open(FIXTURE, "rb") as f:
        data = f.read()
    text, engine, ocr_conf, eng_text = extract_text_with_eng_pass("Invoice_11_Ganesh.pdf", data)
    ex = extract_invoice(text, engine, ocr_confidence=ocr_conf, eng_code_text=eng_text)

    assert ex.supplier_name == "Ganesh Wholesale Mart"
    assert ex.invoice_number == "GWM/2026/0914"
    assert ex.invoice_date == date(2026, 12, 29)
    assert ex.supplier_gstin == "27AAAPG4444D1Z8"
    assert len(ex.items) == 1, f"Expected 1 item (Total row excluded), got: {ex.items}"
    item = ex.items[0]
    assert item.description == "Besan 1kg"
    assert item.quantity == 30.0
    assert item.unit_price == 90.0
    assert item.line_total == 2700.0
    assert ex.subtotal == 2700.0
    assert not ex.tax_total
    assert ex.total_amount == 2700.0
    assert ex.bank_account == "601002345671"
    assert ex.bank_ifsc == "HDFC0001234"
    assert ex.upi_id == "ganeshmart@okaxis"
    assert ex.confidence == 1.0


def test_upload_and_po_match_shows_compared_po_numbers_and_exact_diffs(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    sup = client.post("/suppliers", headers=hdr, json={
        "name": "Ganesh Wholesale Mart",
        "gstin": "27AAAPG4444D1Z8",
        "status": "known",
        "account_number": "601002345671",
        "ifsc": "HDFC0001234",
        "upi_id": "ganeshmart@okaxis",
    }).json()
    client.post(f"/suppliers/{sup['id']}/verify", headers=hdr)
    with TestingSession() as db:
        ba = db.query(SupplierBankAccount).filter_by(supplier_id=sup["id"]).first()
        ba.effective_from = utcnow() - timedelta(days=90)
        db.commit()

    client.put("/budgets/weekly", headers=hdr, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    # Two open orders for the same supplier: neither is an exact match
    client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": sup["id"],
        "po_number": "PO-GWM-OTHER",
        "items": [{"description": "Sugar 1kg", "quantity": 10, "unit_price": 50, "tax_rate": 0}],
    })
    client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": sup["id"],
        "po_number": "PO-GWM-BESAN",
        "items": [{"description": "Besan 1kg", "quantity": 30, "unit_price": 85, "tax_rate": 0}],
    })

    with open(FIXTURE, "rb") as f:
        up = client.post("/invoices/upload", headers=hdr, files={"file": ("Invoice_11_Ganesh.pdf", f.read(), "application/pdf")})
    assert up.status_code == 201, up.text
    inv = up.json()
    assert inv["supplier_name"] == "Ganesh Wholesale Mart"
    assert inv["subtotal"] == 2700.0
    assert inv["total_amount"] == 2700.0
    assert len(inv["items"]) == 1 and inv["items"][0]["description"] == "Besan 1kg"

    v = client.post(f"/invoices/{inv['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"  # rules NOT relaxed!
    po_check = next(c for c in v["checks"] if c["name"] == "po_match")
    assert po_check["status"] == "failed"
    assert po_check["details"]["po_number"] == "PO-GWM-BESAN"
    assert "PO-GWM-OTHER" in po_check["message"]
    assert "PO-GWM-BESAN" in po_check["message"]
    compared_nums = {o["po_number"] for o in po_check["details"]["compared_orders"]}
    assert compared_nums == {"PO-GWM-OTHER", "PO-GWM-BESAN"}
    assert po_check["details"]["diffs"][0]["issue"] == "price_mismatch"
    assert po_check["details"]["diffs"][0]["po_unit_price"] == 85.0
    assert po_check["details"]["diffs"][0]["invoice_unit_price"] == 90.0
