"""Tests for the simplified PO-less owner flow (no PO # required, saved-once supplier,
open-order matching, supplier-call confirmation on changed bank/UPI, paid order closed)."""
from datetime import date, timedelta

from app.database.session import utcnow
from app.models.business import SupplierBankAccount
from tests.conftest import TestingSession


def _backdate_bank(supplier_id: str):
    with TestingSession() as db:
        acct = db.query(SupplierBankAccount).filter_by(supplier_id=supplier_id).first()
        acct.effective_from = utcnow() - timedelta(days=90)
        db.commit()


def _inv_no_po(inv_no: str, item_line: str, total: float, acct="123456789012", ifsc="SBIN0123456", upi="pacific@okaxis"):
    return f"""From: Pacific Wholesale Foods
GSTIN: 27AAKCP5678A1Z2
Invoice No: {inv_no}
Date: {date.today().strftime('%d-%m-%Y')}
{item_line}
Subtotal: {total:.2f}
Total: {total:.2f}
Account Number: {acct}
IFSC: {ifsc}
UPI ID: {upi}
"""


def test_saved_once_supplier_requires_owner_verify_before_paying(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    # Create supplier + bank/UPI in ONE call
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods",
        "contact_name": "Ramesh Sharma",
        "email": "ramesh@pacific.example",
        "phone": "9812345670",
        "gstin": "27AAKCP5678A1Z2",
        "account_number": "123456789012",
        "ifsc": "SBIN0123456",
        "upi_id": "pacific@okaxis",
    })
    assert s.status_code == 201, s.text
    sup = s.json()
    assert sup["contact_name"] == "Ramesh Sharma"
    assert sup["bank_verified"] is False
    sid = sup["id"]
    _backdate_bank(sid)

    # Order created WITHOUT PO number
    o = client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": sid,
        "items": [{"description": "Sugar 1kg", "quantity": 10, "unit_price": 50, "tax_rate": 0}],
    })
    assert o.status_code == 201, o.text
    assert o.json()["po_number"].startswith("ORD-")

    client.put("/budgets/weekly", headers=hdr, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    # Invoice WITHOUT PO number hits HOLD because bank/UPI is not yet verified by owner
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("nopo.txt", _inv_no_po("INV-S1", "Sugar 1kg | 10 | 50.00 | 500.00", 500.0).encode(), "text/plain")}).json()
    v1 = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v1["decision"] == "HOLD"
    assert any(c["name"] == "bank" and "not been verified" in c["message"].lower() for c in v1["checks"])

    # Owner verifies supplier bank/UPI ONCE -> re-verify passes!
    vs = client.post(f"/suppliers/{sid}/verify", headers=hdr).json()
    assert vs["bank_verified"] is True
    v2 = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v2["decision"] == "PENDING_OWNER_APPROVAL"
    assert any(c["name"] == "po_match" and c["status"] == "passed" for c in v2["checks"])


def test_po_less_exact_single_match_autopays_and_closes_order(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    client.put("/business", headers=hdr, json={"auto_pay_enabled": True, "auto_pay_limit": 10000})
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "phone": "9812345670",
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "pacific@okaxis",
    }).json()
    _backdate_bank(s["id"])
    client.post(f"/suppliers/{s['id']}/verify", headers=hdr)
    order = client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": s["id"],
        "items": [{"description": "Sugar 1kg", "quantity": 10, "unit_price": 50, "tax_rate": 0}],
    }).json()
    client.put("/budgets/weekly", headers=hdr, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    # Upload invoice WITHOUT PO number -> matches the 1 open order -> AUTO_APPROVED & closes order!
    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("nopo_ok.txt", _inv_no_po("INV-S2", "Sugar 1kg | 10 | 50.00 | 500.00", 500.0).encode(), "text/plain")}).json()
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "AUTO_APPROVED"
    assert v["auto_paid"] is True
    assert v["invoice"]["status"] == "paid_mock"

    pos = client.get("/purchase-orders", headers=hdr).json()
    assert len(pos) == 1  # Never creates extra orders from invoices!
    matched = [p for p in pos if p["id"] == order["id"]][0]
    assert matched["status"] == "closed"


def test_po_less_multiple_matching_orders_holds(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "phone": "9812345670",
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "pacific@okaxis",
    }).json()
    _backdate_bank(s["id"])
    client.post(f"/suppliers/{s['id']}/verify", headers=hdr)
    for _ in range(2):
        client.post("/purchase-orders", headers=hdr, json={
            "supplier_id": s["id"],
            "items": [{"description": "Sugar 1kg", "quantity": 10, "unit_price": 50, "tax_rate": 0}],
        })
    client.put("/budgets/weekly", headers=hdr, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("multi_ord.txt", _inv_no_po("INV-S3", "Sugar 1kg | 10 | 50.00 | 500.00", 500.0).encode(), "text/plain")}).json()
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"
    assert any(c["name"] == "po_match" and c["details"].get("matching_order_count") == 2 for c in v["checks"])


def test_changed_bank_requires_supplier_call_confirmation(client, registered):
    hdr = {"Authorization": f"Bearer {registered['access_token']}"}
    s = client.post("/suppliers", headers=hdr, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "phone": "9812345670",
        "account_number": "123456789012", "ifsc": "SBIN0123456", "upi_id": "pacific@okaxis",
    }).json()
    _backdate_bank(s["id"])
    client.post(f"/suppliers/{s['id']}/verify", headers=hdr)
    client.post("/purchase-orders", headers=hdr, json={
        "supplier_id": s["id"],
        "items": [{"description": "Sugar 1kg", "quantity": 10, "unit_price": 50, "tax_rate": 0}],
    })
    client.put("/budgets/weekly", headers=hdr, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    up = client.post("/invoices/upload", headers=hdr,
                     files={"file": ("chg_bank.txt", _inv_no_po("INV-S4", "Sugar 1kg | 10 | 50.00 | 500.00", 500.0,
                                                                 acct="999888777666", ifsc="HDFC0009999", upi="scam@ybl").encode(), "text/plain")}).json()
    v = client.post(f"/invoices/{up['id']}/verify", headers=hdr).json()
    assert v["decision"] == "HOLD"

    pid = client.get(f"/payments?invoice_id={up['id']}", headers=hdr).json()[0]["id"]
    # Approve WITHOUT confirming supplier phone call -> 422!
    bad = client.post(f"/payments/{pid}/decision", headers=hdr, json={"action": "approve", "reason": "looks ok"})
    assert bad.status_code == 422

    # Approve WITH confirming supplier phone call -> 200 & logged!
    ok = client.post(f"/payments/{pid}/decision", headers=hdr, json={
        "action": "approve", "reason": "Verified on phone", "confirmed_supplier_call": True,
    })
    assert ok.status_code == 200
    aud = client.get("/audit", headers=hdr).json()
    assert any("confirmed supplier call" in a["message"].lower() for a in aud)
