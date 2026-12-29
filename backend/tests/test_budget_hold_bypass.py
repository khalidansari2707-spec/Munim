"""Regression tests: weekly budget must block approve, simulate, and auto-pay without double-counting,
even when another verification check puts the invoice on HOLD."""
import io
from datetime import date, timedelta

from app.database.session import new_uuid, utcnow
from app.models.business import Payment, SupplierBankAccount
from tests.conftest import TestingSession


def hdr(reg):
    return {"Authorization": f"Bearer {reg['access_token']}"}


def _verified_supplier(client, h, name="Budget Guard Foods", acct="123456789012", ifsc="SBIN0123456"):
    sup = client.post("/suppliers", headers=h, json={
        "name": name, "status": "known", "account_number": acct, "ifsc": ifsc,
    }).json()
    client.post(f"/suppliers/{sup['id']}/verify", headers=h)
    with TestingSession() as db:
        ba = db.query(SupplierBankAccount).filter_by(supplier_id=sup["id"]).first()
        ba.effective_from = utcnow() - timedelta(days=90)
        db.commit()
    return sup


def _inv_txt(inv_no, price=700.0, total=7000.0, acct="123456789012", ifsc="SBIN0123456"):
    return (
        f"From: Budget Guard Foods\nInvoice No: {inv_no}\nDate: {date.today().strftime('%d-%m-%Y')}\n"
        f"Atta 10kg | 10 | {price:.2f} | {10 * price:.2f}\nSubtotal: {total:.2f}\nTotal: {total:.2f}\n"
        f"Account Number: {acct}\nIFSC: {ifsc}\n"
    )


def test_hold_invoice_above_remaining_budget_cannot_approve_or_simulate_without_override(client, registered):
    h = hdr(registered)
    sup = _verified_supplier(client, h)
    # Budget ₹10,000 (override OFF). First pay a clean ₹6,000 invoice -> remaining is ₹4,000.
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 10000, "is_hard_limit": True, "allow_override": False})
    client.post("/purchase-orders", headers=h, json={
        "supplier_id": sup["id"],
        "items": [{"description": "Atta 10kg", "quantity": 10, "unit_price": 600, "tax_rate": 0}],
    })
    inv1 = client.post("/invoices/upload", headers=h, files={"file": ("i1.txt", io.BytesIO(_inv_txt("INV-BG-1", 600.0, 6000.0).encode()), "text/plain")}).json()
    v1 = client.post(f"/invoices/{inv1['id']}/verify", headers=h).json()
    assert v1["decision"] == "PENDING_OWNER_APPROVAL"
    p1 = v1["payment_id"]
    assert client.post(f"/payments/{p1}/decision", headers=h, json={"action": "approve"}).status_code == 200
    assert client.post(f"/payments/{p1}/simulate", headers=h).status_code == 200
    assert client.get("/budgets/status", headers=h).json()["remaining"] == 4000.0

    # Second invoice is ₹5,000 (<= ₹10,000 limit, BUT > ₹4,000 remaining!) and has NO matching PO -> HOLD (not BLOCKED)
    inv2 = client.post("/invoices/upload", headers=h, files={"file": ("i2.txt", io.BytesIO(_inv_txt("INV-BG-2", 500.0, 5000.0).encode()), "text/plain")}).json()
    v2 = client.post(f"/invoices/{inv2['id']}/verify", headers=h).json()
    assert v2["decision"] == "HOLD"
    p2 = v2["payment_id"]

    # Approve without override MUST be rejected (403)
    r_appr = client.post(f"/payments/{p2}/decision", headers=h, json={"action": "approve"})
    assert r_appr.status_code == 403, r_appr.text
    assert "budget" in r_appr.json()["detail"].lower()

    # Even with override_budget=True, allow_override is False -> MUST be rejected (403)
    r_ovr = client.post(f"/payments/{p2}/decision", headers=h, json={"action": "approve", "override_budget": True, "reason": "urgent"})
    assert r_ovr.status_code == 403, r_ovr.text

    # Force p2 into approved state directly in DB WITH an Approval row (simulating race/legacy approval)
    # so VERISWARM specifically reaches and enforces the remaining-budget check!
    from app.models.business import Approval
    with TestingSession() as db:
        pay_obj = db.get(Payment, p2)
        pay_obj.status = "approved"
        pay_obj.decided_at = utcnow()
        pay_obj.override_budget = False
        db.add(Approval(
            id=new_uuid(),
            payment_id=p2,
            action="approve",
            actor_id=registered["user"]["id"],
            reason="forced test approval",
            risk_snapshot={},
        ))
        db.commit()
    r_sim = client.post(f"/payments/{p2}/simulate", headers=h)
    assert r_sim.status_code == 403, r_sim.text
    assert "budget" in r_sim.json()["detail"].lower()


def test_exact_remaining_budget_can_approve_and_simulate_without_double_counting(client, registered):
    h = hdr(registered)
    sup = _verified_supplier(client, h)
    # Budget ₹10,000, first pay ₹6,000 -> remaining ₹4,000
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 10000, "is_hard_limit": True, "allow_override": False})
    client.post("/purchase-orders", headers=h, json={
        "supplier_id": sup["id"],
        "items": [{"description": "Atta 10kg", "quantity": 10, "unit_price": 600, "tax_rate": 0}],
    })
    client.post("/purchase-orders", headers=h, json={
        "supplier_id": sup["id"],
        "items": [{"description": "Atta 10kg", "quantity": 10, "unit_price": 400, "tax_rate": 0}],
    })
    inv1 = client.post("/invoices/upload", headers=h, files={"file": ("e1.txt", io.BytesIO(_inv_txt("INV-EX-1", 600.0, 6000.0).encode()), "text/plain")}).json()
    v1 = client.post(f"/invoices/{inv1['id']}/verify", headers=h).json()
    client.post(f"/payments/{v1['payment_id']}/decision", headers=h, json={"action": "approve"})
    client.post(f"/payments/{v1['payment_id']}/simulate", headers=h)

    # Second invoice is EXACTLY ₹4,000 (fills remaining budget to ₹0) -> must NOT double-count itself on simulate!
    inv2 = client.post("/invoices/upload", headers=h, files={"file": ("e2.txt", io.BytesIO(_inv_txt("INV-EX-2", 400.0, 4000.0).encode()), "text/plain")}).json()
    v2 = client.post(f"/invoices/{inv2['id']}/verify", headers=h).json()
    assert v2["decision"] == "PENDING_OWNER_APPROVAL"
    p2 = v2["payment_id"]
    assert client.post(f"/payments/{p2}/decision", headers=h, json={"action": "approve"}).status_code == 200
    sim2 = client.post(f"/payments/{p2}/simulate", headers=h)
    assert sim2.status_code == 200, sim2.text
    assert client.get("/budgets/status", headers=h).json()["remaining"] == 0.0


def test_override_allowed_permits_hold_invoice_over_remaining_budget_with_reason(client, registered):
    h = hdr(registered)
    sup = _verified_supplier(client, h)
    # Budget ₹3,000 with override ALLOWED
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 3000, "is_hard_limit": True, "allow_override": True})
    inv = client.post("/invoices/upload", headers=h, files={"file": ("o1.txt", io.BytesIO(_inv_txt("INV-OV-1", 500.0, 5000.0).encode()), "text/plain")}).json()
    v = client.post(f"/invoices/{inv['id']}/verify", headers=h).json()
    assert v["decision"] == "HOLD"
    p = v["payment_id"]

    # Without override -> blocked (403)
    assert client.post(f"/payments/{p}/decision", headers=h, json={"action": "approve"}).status_code == 403
    # With override but no reason -> 422
    assert client.post(f"/payments/{p}/decision", headers=h, json={"action": "approve", "override_budget": True}).status_code == 422
    # With override + reason -> allowed and simulated cleanly
    assert client.post(f"/payments/{p}/decision", headers=h, json={"action": "approve", "override_budget": True, "reason": "festival stock"}).status_code == 200
    assert client.post(f"/payments/{p}/simulate", headers=h).status_code == 200


def test_autopay_blocked_when_remaining_budget_insufficient_even_if_stale_ver_result(client, registered):
    from app.api.payments import maybe_auto_pay_sandbox
    from app.models.business import Invoice
    from app.models.user import Business

    h = hdr(registered)
    sup = _verified_supplier(client, h)
    client.put("/business", headers=h, json={"auto_pay_enabled": True, "auto_pay_limit": 10000})
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 6000, "is_hard_limit": True, "allow_override": False})
    client.post("/purchase-orders", headers=h, json={
        "supplier_id": sup["id"],
        "items": [{"description": "Atta 10kg", "quantity": 10, "unit_price": 400, "tax_rate": 0}],
    })
    # Auto-pay first ₹4,000 invoice -> remaining is ₹2,000
    inv1 = client.post("/invoices/upload", headers=h, files={"file": ("a1.txt", io.BytesIO(_inv_txt("INV-AP-BG1", 400.0, 4000.0).encode()), "text/plain")}).json()
    v1 = client.post(f"/invoices/{inv1['id']}/verify", headers=h).json()
    assert v1["decision"] == "AUTO_APPROVED"
    assert client.get("/budgets/status", headers=h).json()["remaining"] == 2000.0

    # Create a second ₹3,000 invoice (> ₹2,000 remaining) and call maybe_auto_pay_sandbox with a stale "all passed" result
    inv2 = client.post("/invoices/upload", headers=h, files={"file": ("a2.txt", io.BytesIO(_inv_txt("INV-AP-BG2", 300.0, 3000.0).encode()), "text/plain")}).json()
    with TestingSession() as db:
        biz = db.get(Business, registered["user"]["business_id"])
        inv_obj = db.get(Invoice, inv2["id"])
        stale_pass = {
            "decision": "PENDING_OWNER_APPROVAL",
            "risk_level": "LOW",
            "checks": [
                {"name": "supplier", "status": "passed"},
                {"name": "duplicate", "status": "passed"},
                {"name": "po_match", "status": "passed"},
                {"name": "budget", "status": "passed"},
            ],
        }
        assert maybe_auto_pay_sandbox(db, biz, inv_obj, stale_pass) is None
