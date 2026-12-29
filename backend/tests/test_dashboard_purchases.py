"""Tests for upgraded Dashboard metrics, CashPurchase CRUD/audit, dedup, supplier dues, and migration."""
import importlib.util
import io
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine

from app.database.session import new_uuid, utcnow
from app.engines.earnings import IST, ist_today
from app.models.business import Invoice, Payment, Sale, SupplierBankAccount, Transaction
from tests.conftest import TestingSession


def hdr(reg):
    return {"Authorization": f"Bearer {reg['access_token']}"}


def _make_verified_supplier(client, h, name="Pacific Wholesale Foods", acct="123456789012", ifsc="SBIN0123456"):
    sup = client.post("/suppliers", headers=h, json={
        "name": name, "status": "known", "account_number": acct, "ifsc": ifsc,
    }).json()
    client.post(f"/suppliers/{sup['id']}/verify", headers=h)
    with TestingSession() as db:
        ba = db.query(SupplierBankAccount).filter_by(supplier_id=sup["id"]).first()
        ba.effective_from = utcnow() - timedelta(days=90)
        db.commit()
    return sup


def test_cash_purchase_crud_audit_isolation_and_not_expense(client, registered):
    h1 = hdr(registered)
    other = client.post("/auth/register", json={
        "email": "cp-other@example.com", "password": "password123",
        "full_name": "Other Owner", "business_name": "Other Shop",
    }).json()
    h2 = hdr(other)
    today = str(ist_today())

    # Invalid amount <= 0 rejected
    assert client.post("/cash-purchases", headers=h1, json={"txn_date": today, "amount": 0}).status_code == 422

    # Create
    r = client.post("/cash-purchases", headers=h1, json={
        "txn_date": today, "party": "Local Mandi", "amount": 3500, "notes": "Sugar bags cash",
    })
    assert r.status_code == 201, r.text
    cp = r.json()
    assert cp["amount"] == 3500.0 and cp["party"] == "Local Mandi"

    # Cash purchase must NOT create an Expense entry
    assert client.get("/expenses", headers=h1).json() == []

    # Cross-business edit/delete blocked (404)
    assert client.put(f"/cash-purchases/{cp['id']}", headers=h2, json={"amount": 100}).status_code == 404
    assert client.delete(f"/cash-purchases/{cp['id']}", headers=h2).status_code == 404

    # Edit
    u = client.put(f"/cash-purchases/{cp['id']}", headers=h1, json={"amount": 4000, "notes": "Updated note"})
    assert u.status_code == 200 and u.json()["amount"] == 4000.0 and u.json()["notes"] == "Updated note"

    # Delete
    d = client.delete(f"/cash-purchases/{cp['id']}", headers=h1)
    assert d.status_code == 200 and d.json()["deleted"] is True

    actions = {a["action"] for a in client.get("/audit", headers=h1).json()}
    for expected in ("cash_purchase.created", "cash_purchase.updated", "cash_purchase.deleted"):
        assert expected in actions, f"Missing {expected}"
    assert client.get("/audit/verify", headers=h1).json()["valid"] is True


def test_dashboard_metrics_manual_plus_autopay_dedup_net_cash_and_dues(client, registered):
    h = hdr(registered)
    biz_id = registered["user"]["business_id"]
    today = ist_today()
    old_day = today.replace(day=1) - timedelta(days=5)

    # Enable auto-pay up to 4000
    client.put("/business", headers=h, json={"auto_pay_enabled": True, "auto_pay_limit": 4000})
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    sup = _make_verified_supplier(client, h)
    # Two clean orders so invoices match 1:1
    client.post("/purchase-orders", headers=h, json={
        "supplier_id": sup["id"], "issue_date": str(today),
        "items": [{"description": "Sugar 1kg", "quantity": 50, "unit_price": 60, "tax_rate": 0}],  # 3000 (auto-pay)
    })
    client.post("/purchase-orders", headers=h, json={
        "supplier_id": sup["id"], "issue_date": str(today),
        "items": [{"description": "Atta 10kg", "quantity": 10, "unit_price": 500, "tax_rate": 0}],  # 5000 (manual)
    })

    # 1. Auto-paid supplier invoice (₹3000)
    inv_auto_txt = (
        f"From: Pacific Wholesale Foods\nInvoice No: INV-AP-DASH\nDate: {today.strftime('%d-%m-%Y')}\n"
        "Sugar 1kg | 50 | 60.00 | 3000.00\nSubtotal: 3000.00\nTotal: 3000.00\n"
        "Account Number: 123456789012\nIFSC: SBIN0123456\n"
    )
    inv_auto = client.post("/invoices/upload", headers=h, files={"file": ("a.txt", io.BytesIO(inv_auto_txt.encode()), "text/plain")}).json()
    va = client.post(f"/invoices/{inv_auto['id']}/verify", headers=h).json()
    assert va["decision"] == "AUTO_APPROVED"

    # 2. Manually approved & simulated supplier invoice (₹5000)
    inv_man_txt = (
        f"From: Pacific Wholesale Foods\nInvoice No: INV-MAN-DASH\nDate: {today.strftime('%d-%m-%Y')}\n"
        "Atta 10kg | 10 | 500.00 | 5000.00\nSubtotal: 5000.00\nTotal: 5000.00\n"
        "Account Number: 123456789012\nIFSC: SBIN0123456\n"
    )
    inv_man = client.post("/invoices/upload", headers=h, files={"file": ("m.txt", io.BytesIO(inv_man_txt.encode()), "text/plain")}).json()
    vm = client.post(f"/invoices/{inv_man['id']}/verify", headers=h).json()
    assert vm["decision"] == "PENDING_OWNER_APPROVAL"
    pay_id = vm["payment_id"]
    assert client.post(f"/payments/{pay_id}/decision", headers=h, json={"action": "approve"}).status_code == 200
    assert client.post(f"/payments/{pay_id}/simulate", headers=h).status_code == 200

    # Inject a duplicate Transaction row for same payment_id directly in DB to verify dedup!
    with TestingSession() as db:
        db.add(Transaction(
            id=new_uuid(),
            payment_id=pay_id,
            sandbox_txn_id="SBX-DUP-CHECK-001",
            status="simulated_success",
            amount=5000.0,
            simulated_at=datetime.now(timezone.utc),
            signature="dup-sig",
        ))
        # Add 1 legacy sale with NULL profit (today)
        db.add(Sale(id=new_uuid(), business_id=biz_id, txn_date=today, category="retail", amount=2000, profit=None))
        # Add unpaid/rejected/blocked invoices (prev month) to test all-time supplier_dues
        db.add(Invoice(id=new_uuid(), business_id=biz_id, supplier_id=sup["id"], invoice_number="INV-DUE-1", invoice_date=old_day, total_amount=7000, status="pending_approval"))
        db.add(Invoice(id=new_uuid(), business_id=biz_id, supplier_id=sup["id"], invoice_number="INV-DUE-2", invoice_date=old_day, total_amount=2500, status="on_hold"))
        db.add(Invoice(id=new_uuid(), business_id=biz_id, supplier_id=sup["id"], invoice_number="INV-REJ", invoice_date=old_day, total_amount=9000, status="rejected"))
        db.add(Invoice(id=new_uuid(), business_id=biz_id, supplier_id=sup["id"], invoice_number="INV-BLK", invoice_date=old_day, total_amount=8000, status="blocked"))
        db.commit()

    # 3. Cash purchase today (₹2000) + old month (₹1500)
    client.post("/cash-purchases", headers=h, json={"txn_date": str(today), "party": "Wholesale Cash", "amount": 2000})
    client.post("/cash-purchases", headers=h, json={"txn_date": str(old_day), "party": "Old Cash", "amount": 1500})

    # 4. Sale today with profit (₹15000 sale, ₹3000 profit) + Shop expense today (₹4000 -> Net earning = -1000!)
    client.post("/sales", headers=h, json={"txn_date": str(today), "category": "retail", "amount": 15000, "profit": 3000})
    client.post("/expenses", headers=h, json={"txn_date": str(today), "category": "rent", "amount": 4000})

    s_today = client.get("/analytics/summary?period=today", headers=h).json()
    assert s_today["total_sales"] == 17000.0  # 15000 + 2000 (legacy)
    assert s_today["total_sale_profit"] == 3000.0  # legacy NULL excluded
    assert s_today["sales_without_profit_count"] == 1
    assert s_today["total_expenses"] == 4000.0  # shop expense ONLY
    assert s_today["paid_supplier_payments"] == 8000.0  # 3000 auto + 5000 manual (DEDUPED, NOT 13000!)
    assert s_today["cash_purchases"] == 2000.0  # today only
    assert s_today["total_purchase"] == 10000.0  # 8000 + 2000
    assert s_today["net_earning"] == -1000.0  # 3000 - 4000 (purchases NOT subtracted!)
    assert s_today["net_cash"] == 3000.0  # 17000 - 10000 - 4000
    assert s_today["supplier_dues"] == 9500.0  # 7000 + 2500 (all time, excludes rejected/blocked/paid_mock)

    # Old month period excludes today's cash purchase but STILL shows all-time supplier_dues!
    s_all = client.get("/analytics/summary?period=all", headers=h).json()
    assert s_all["cash_purchases"] == 3500.0
    assert s_all["total_purchase"] == 11500.0
    assert s_all["supplier_dues"] == 9500.0


def test_migration_0002_creates_cash_purchases_safely():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    try:
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE sales (id VARCHAR(36) PRIMARY KEY, amount FLOAT, profit FLOAT)")
        con.execute("INSERT INTO sales VALUES ('s1', 1000.0, 200.0)")
        con.commit()
        con.close()

        eng = create_engine(f"sqlite:///{path}")
        mig_path = os.path.join(os.path.dirname(__file__), "..", "alembic", "versions", "0002_add_cash_purchases.py")
        spec = importlib.util.spec_from_file_location("mig0002", mig_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        with eng.begin() as conn:
            ctx = MigrationContext.configure(conn)
            mod.op = Operations(ctx)
            mod.upgrade()
            # Idempotent second run
            mod.upgrade()

        con = sqlite3.connect(path)
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert "cash_purchases" in tables
        sale_row = con.execute("SELECT id, amount, profit FROM sales WHERE id='s1'").fetchone()
        con.close()
        eng.dispose()
        assert sale_row == ("s1", 1000.0, 200.0)
    finally:
        if os.path.exists(path):
            os.remove(path)
