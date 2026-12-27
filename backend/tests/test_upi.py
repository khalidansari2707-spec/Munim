"""Task 2 tests: UPI ID extraction (emails rejected), supplier master storage, changed/unknown UPI HOLD."""
from datetime import date

from app.engines.extraction import extract_invoice, extract_upi_id, is_valid_upi_id


def test_upi_validation_rejects_emails():
    # Valid UPI IDs (no dot after '@')
    assert is_valid_upi_id("pacific@okhdfcbank") is True
    assert is_valid_upi_id("sharma.kirana@upi") is True
    assert is_valid_upi_id("9812345670@ybl") is True
    assert is_valid_upi_id("store-1@okaxis") is True

    # Emails / invalid IDs (dot after '@' = NOT a UPI ID)
    assert is_valid_upi_id("billing@pacific.com") is False
    assert is_valid_upi_id("owner@shop.co.in") is False
    assert is_valid_upi_id("accounts@hdfcbank.in") is False
    assert is_valid_upi_id("no-at-sign") is False
    assert is_valid_upi_id("") is False


def test_extract_upi_ignores_email_on_invoice():
    text = """From: Pacific Wholesale Foods
Email: billing@pacificwholesale.com
Contact: support@shop.co.in
Invoice No: INV-UPI-1
Date: 27-12-2026
Total: 5000.00
UPI ID: pacific.foods@okhdfcbank
"""
    ex = extract_invoice(text, engine="plain_text")
    assert ex.upi_id == "pacific.foods@okhdfcbank"

    # Only email present -> upi_id MUST be None
    email_only = """From: Pacific Wholesale Foods
Email: billing@pacificwholesale.com
Invoice No: INV-UPI-2
Date: 27-12-2026
Total: 5000.00
"""
    assert extract_upi_id(email_only) is None


def test_supplier_upi_storage_and_email_rejected(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "status": "known",
    })
    assert s.status_code == 201
    sid = s.json()["id"]

    # Reject email in upi_id field
    bad = client.post(f"/suppliers/{sid}/bank-accounts", headers=hdr, json={
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "billing@pacific.com",
    })
    assert bad.status_code == 422

    # Store valid UPI ID
    ok = client.post(f"/suppliers/{sid}/bank-accounts", headers=hdr, json={
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "Pacific@OKAXIS",
    })
    assert ok.status_code == 201
    assert ok.json()["upi_id"] == "pacific@okaxis"

    detail = client.get(f"/suppliers/{sid}", headers=hdr).json()
    assert detail["bank_accounts"][0]["upi_id"] == "pacific@okaxis"


def test_changed_and_unknown_upi_hold_payment(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "status": "known",
    }).json()
    sid = s["id"]
    po = client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": sid, "po_number": "PO-UPI-1", "issue_date": str(date.today()),
        "items": [{"description": "Sugar 1kg", "quantity": 10, "unit_price": 50, "tax_rate": 0}],
    }).json()
    assert po["id"]

    # 1. Supplier has NO registered UPI yet -> invoice with UPI MUST HOLD
    client.post(f"/suppliers/{sid}/bank-accounts", headers=hdr, json={
        "account_number": "123456789012", "ifsc": "SBIN0123456",
    })
    inv_unknown = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-UPI-UNK
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-UPI-1
Sugar 1kg | 10 | 50.00 | 500.00
Subtotal: 500.00
Total: 500.00
UPI ID: mystery@ybl
"""
    up1 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("upi_unk.txt", inv_unknown.encode(), "text/plain")}).json()
    v1 = client.post(f"/invoices/{up1['id']}/verify", headers=hdr).json()
    assert v1["decision"] == "HOLD"
    assert any(c["name"] == "upi" and c["status"] == "failed" for c in v1["checks"])

    # 2. Register official UPI ID -> changed UPI on invoice MUST HOLD (critical)
    client.post(f"/suppliers/{sid}/bank-accounts", headers=hdr, json={
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "pacific@okaxis",
    })
    inv_changed = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-UPI-CHG
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-UPI-1
Sugar 1kg | 10 | 50.00 | 500.00
Subtotal: 500.00
Total: 500.00
UPI ID: attacker@okhdfcbank
"""
    up2 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("upi_chg.txt", inv_changed.encode(), "text/plain")}).json()
    v2 = client.post(f"/invoices/{up2['id']}/verify", headers=hdr).json()
    assert v2["decision"] == "HOLD"
    assert any(c["name"] == "upi" and c["status"] == "failed" and c["severity"] == "critical" for c in v2["checks"])

    # 3. Matching UPI ID -> 'upi' check PASSES
    inv_ok = f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: INV-UPI-OK
Date: {date.today().strftime('%d-%m-%Y')}
Purchase Order No: PO-UPI-1
Sugar 1kg | 10 | 50.00 | 500.00
Subtotal: 500.00
Total: 500.00
UPI ID: pacific@okaxis
"""
    up3 = client.post("/invoices/upload", headers=hdr,
                      files={"file": ("upi_ok.txt", inv_ok.encode(), "text/plain")}).json()
    v3 = client.post(f"/invoices/{up3['id']}/verify", headers=hdr).json()
    assert any(c["name"] == "upi" and c["status"] == "passed" for c in v3["checks"])
