"""Tests for real earnings tracking, shop running expenses, IST periods, migration, and cashflow."""
import importlib.util
import io
import os
import sqlite3
import tempfile
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import create_engine, select

from app.database.session import new_uuid
from app.engines.earnings import IST, SHOP_EXPENSE_CATEGORIES, ist_today, period_bounds_ist
from app.models.business import Expense, Sale
from tests.conftest import TestingSession


def hdr(reg):
    return {"Authorization": f"Bearer {reg['access_token']}"}


def test_sale_profit_validation_rules(client, registered):
    h = hdr(registered)
    today = str(ist_today())

    # 1. Missing profit on new sale -> 422
    r = client.post("/sales", headers=h, json={"txn_date": today, "category": "retail", "amount": 1000})
    assert r.status_code == 422, r.text

    # 2. Profit exceeding sale amount -> 422
    r = client.post("/sales", headers=h, json={"txn_date": today, "category": "retail", "amount": 1000, "profit": 1000.01})
    assert r.status_code == 422, r.text
    assert "exceed" in r.text.lower()

    # 3. Negative profit (loss) allowed
    r = client.post("/sales", headers=h, json={"txn_date": today, "category": "retail", "amount": 500, "profit": -80, "party": "Clearance"})
    assert r.status_code == 201, r.text
    assert r.json()["profit"] == -80.0

    # 4. Normal positive profit allowed
    r = client.post("/sales", headers=h, json={"txn_date": today, "category": "retail", "amount": 1200, "profit": 300, "party": "Walk-in"})
    assert r.status_code == 201, r.text
    assert r.json()["profit"] == 300.0

    # 5. Profit equal to sale amount (e.g. service/zero-cost) allowed
    r = client.post("/sales", headers=h, json={"txn_date": today, "category": "service", "amount": 200, "profit": 200})
    assert r.status_code == 201, r.text


def test_legacy_sale_keeps_null_profit_never_guessed(client, registered):
    h = hdr(registered)
    biz_id = registered["user"]["business_id"]
    today = ist_today()

    # Insert legacy sale directly with profit = NULL
    db = TestingSession()
    legacy_id = new_uuid()
    db.add(Sale(id=legacy_id, business_id=biz_id, txn_date=today, category="retail", amount=4000, profit=None, party="Old entry"))
    db.commit()
    db.close()

    # Add a new sale with profit
    client.post("/sales", headers=h, json={"txn_date": str(today), "category": "retail", "amount": 1000, "profit": 250})

    # Add a shop expense
    client.post("/expenses", headers=h, json={"txn_date": str(today), "category": "rent", "amount": 100})

    sales = client.get("/sales", headers=h).json()
    leg = next(s for s in sales if s["id"] == legacy_id)
    assert leg["profit"] is None

    # Editing party while leaving profit null keeps profit NULL (never guessed)
    upd = client.put(f"/sales/{legacy_id}", headers=h, json={"party": "Updated old entry", "profit": None})
    assert upd.status_code == 200, upd.text
    assert upd.json()["profit"] is None

    # Summary: total_sales = 5000, profit_from_sales = 250 (NOT guessed for legacy!), shop expenses = 100, net = 150
    summ = client.get("/analytics/summary?period=all", headers=h).json()
    assert summ["total_sales"] == 5000.0
    assert summ["total_sale_profit"] == 250.0
    assert summ["total_expenses"] == 100.0
    assert summ["net_earning"] == 150.0
    assert summ["sales_without_profit_count"] == 1


def test_expense_categories_and_stock_rejection(client, registered):
    h = hdr(registered)
    today = str(ist_today())

    # Endpoint returns exact 7 allowed categories
    cats = client.get("/expenses/categories", headers=h).json()
    assert cats == list(SHOP_EXPENSE_CATEGORIES)

    # All 7 allowed categories pass (case-insensitive)
    for c in SHOP_EXPENSE_CATEGORIES:
        r = client.post("/expenses", headers=h, json={"txn_date": today, "category": c.upper(), "amount": 50})
        assert r.status_code == 201, f"{c} failed: {r.text}"
        assert r.json()["category"] == c

    # Stock/non-running categories rejected with clear message
    for bad in ("stock", "supplier", "atta", "inventory", "wholesale", "packaging", "general"):
        r = client.post("/expenses", headers=h, json={"txn_date": today, "category": bad, "amount": 500})
        assert r.status_code == 422, f"{bad} should fail"
        assert "do not add supplier stock payments here" in r.text.lower()


def test_supplier_payment_does_not_create_expense_and_counts_in_cashflow(client, registered):
    h = hdr(registered)
    today = ist_today()

    # Add sale & shop expense
    client.post("/sales", headers=h, json={"txn_date": str(today), "category": "retail", "amount": 10000, "profit": 2000})
    client.post("/expenses", headers=h, json={"txn_date": str(today), "category": "tea", "amount": 300})

    # Supplier + verified bank + weekly budget + clean invoice
    sup = client.post("/suppliers", headers=h, json={
        "name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "status": "known",
        "account_number": "123456789012", "ifsc": "SBIN0123456",
    }).json()
    client.post(f"/suppliers/{sup['id']}/verify", headers=h)
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 50000, "is_hard_limit": True, "allow_override": False})

    inv_txt = (
        f"From: Pacific Wholesale Foods\nGSTIN: 27AAKCP5678A1Z2\nInvoice No: INV-EARN-1\nDate: {today.strftime('%d-%m-%Y')}\n"
        "Atta 10kg | 10 | 500.00 | 5000.00\nSubtotal: 5000.00\nTotal: 5000.00\n"
        "Account Number: 123456789012\nIFSC: SBIN0123456\n"
    )
    inv = client.post("/invoices/upload", headers=h, files={"file": ("i.txt", io.BytesIO(inv_txt.encode()), "text/plain")}).json()
    client.post(f"/invoices/{inv['id']}/verify", headers=h)
    pay = client.get(f"/payments?invoice_id={inv['id']}", headers=h).json()[0]
    client.post(f"/payments/{pay['id']}/decision", headers=h, json={"action": "approve", "reason": "ok"})
    sim = client.post(f"/payments/{pay['id']}/simulate", headers=h)
    assert sim.status_code == 200, sim.text

    # Expense table still has ONLY the tea expense (₹300) — NO supplier payment expense created!
    exps = client.get("/expenses", headers=h).json()
    assert len(exps) == 1 and exps[0]["category"] == "tea" and exps[0]["amount"] == 300.0

    # Weekly budget still tracks supplier payment (₹5000 used)
    bs = client.get("/budgets/status", headers=h).json()
    assert bs["used"] == 5000.0

    # Analytics & cashflow check
    pnl = client.get("/analytics/pnl?period=all", headers=h).json()
    assert pnl["total_expenses"] == 300.0
    assert pnl["expenses_by_category"] == {"tea": 300.0}
    assert pnl["net_earning"] == 1700.0  # 2000 profit - 300 shop expense

    cf = client.get("/analytics/cashflow", headers=h).json()
    assert cf["weekly_avg_shop_expenses"] == 300.0
    assert cf["weekly_avg_supplier_payments"] == 5000.0
    assert cf["weekly_avg_expenses"] == 5300.0  # total outflow = shop + supplier
    assert cf["projection"][0]["projected_supplier_payments"] == 5000.0
    assert cf["projection"][0]["projected_balance"] == 4700.0  # 10000 - 5300


def test_edit_delete_audit_log_and_isolation(client, registered):
    h1 = hdr(registered)
    other = client.post("/auth/register", json={
        "email": "other2@example.com", "password": "password123",
        "full_name": "Other Two", "business_name": "Other Shop",
    }).json()
    h2 = hdr(other)
    today = str(ist_today())

    sale = client.post("/sales", headers=h1, json={"txn_date": today, "category": "retail", "amount": 1000, "profit": 200}).json()
    exp = client.post("/expenses", headers=h1, json={"txn_date": today, "category": "electricity", "amount": 400}).json()

    # Cross-business edit/delete blocked (404)
    assert client.put(f"/sales/{sale['id']}", headers=h2, json={"amount": 999}).status_code == 404
    assert client.delete(f"/expenses/{exp['id']}", headers=h2).status_code == 404

    # Cannot update sale profit > amount
    assert client.put(f"/sales/{sale['id']}", headers=h1, json={"profit": 1500}).status_code == 422

    # Valid updates & deletes
    us = client.put(f"/sales/{sale['id']}", headers=h1, json={"amount": 1200, "profit": 350, "party": "Ramesh"})
    assert us.status_code == 200 and us.json()["profit"] == 350.0
    ue = client.put(f"/expenses/{exp['id']}", headers=h1, json={"category": "repairs", "amount": 450})
    assert ue.status_code == 200 and ue.json()["category"] == "repairs"
    assert client.delete(f"/sales/{sale['id']}", headers=h1).status_code == 200
    assert client.delete(f"/expenses/{exp['id']}", headers=h1).status_code == 200

    actions = {a["action"] for a in client.get("/audit", headers=h1).json()}
    for expected in ("sale.created", "sale.updated", "sale.deleted", "expense.created", "expense.updated", "expense.deleted"):
        assert expected in actions, f"Missing audit action {expected}"

    chain = client.get("/audit/verify", headers=h1).json()
    assert chain["valid"] is True


def test_analytics_and_one_share_same_formula_and_ist_periods(client, registered):
    h = hdr(registered)
    today = ist_today()
    prev_month_day = today.replace(day=1) - timedelta(days=5)

    # Today sale & expense
    client.post("/sales", headers=h, json={"txn_date": str(today), "category": "retail", "amount": 2000, "profit": 500})
    client.post("/expenses", headers=h, json={"txn_date": str(today), "category": "tea", "amount": 100})
    # Previous month sale & expense (excluded from today/week/month, included in all)
    client.post("/sales", headers=h, json={"txn_date": str(prev_month_day), "category": "retail", "amount": 5000, "profit": 1000})
    client.post("/expenses", headers=h, json={"txn_date": str(prev_month_day), "category": "rent", "amount": 400})

    # IST boundary check: 2026-12-28T20:00:00Z is 2026-12-29 01:30 AM IST!
    utc_dt = datetime(2026, 12, 28, 20, 0, tzinfo=timezone.utc)
    assert period_bounds_ist("today", now=utc_dt) == (date(2026, 12, 29), date(2026, 12, 29))
    assert period_bounds_ist("week", now=utc_dt) == (date(2026, 12, 28), date(2026, 12, 29))  # Mon -> Tue
    assert period_bounds_ist("month", now=utc_dt) == (date(2026, 12, 1), date(2026, 12, 29))

    s_today = client.get("/analytics/summary?period=today", headers=h).json()
    p_today = client.get("/analytics/pnl?period=today", headers=h).json()
    assert s_today["net_earning"] == p_today["net_earning"] == 400.0  # 500 - 100
    assert s_today["total_sales"] == 2000.0

    s_all = client.get("/analytics/summary?period=all", headers=h).json()
    assert s_all["net_earning"] == 1000.0  # (500 + 1000) - (100 + 400)

    # ONE answers in en / hi / mr match exact same formula
    for lang, msg, expected_net in [
        ("en", "total profit and earnings", "1,000.00"),
        ("hi", "aaj ki kamai aur profit batao", "400.00"),
        ("mr", "एकूण नफा आणि कमाई सांगा", "1,000.00"),
    ]:
        r = client.post("/assistant/message", headers=h, json={"message": msg, "language": lang})
        assert r.status_code == 200, r.text
        assert r.json()["intent"] == "sales_profit"
        assert expected_net in r.json()["reply"], f"{lang}: {r.json()['reply']}"


def test_migration_preserves_legacy_sales_with_null_profit():
    """Verify 0001_add_sale_profit adds nullable sales.profit without altering old rows."""
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    try:
        con = sqlite3.connect(path)
        con.execute(
            "CREATE TABLE sales (id VARCHAR(36) PRIMARY KEY, business_id VARCHAR(36), "
            "txn_date DATE, category VARCHAR(100), amount FLOAT, party VARCHAR(200), "
            "notes TEXT, payment_mode VARCHAR(30), created_at DATETIME, updated_at DATETIME)"
        )
        con.execute(
            "INSERT INTO sales (id, business_id, txn_date, category, amount, party) "
            "VALUES ('old-1', 'biz-1', '2026-12-01', 'retail', 5500.0, 'Old Customer')"
        )
        con.commit()
        con.close()

        eng = create_engine(f"sqlite:///{path}")
        mig_path = os.path.join(os.path.dirname(__file__), "..", "alembic", "versions", "0001_add_sale_profit.py")
        spec = importlib.util.spec_from_file_location("mig0001", mig_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        with eng.begin() as conn:
            ctx = MigrationContext.configure(conn)
            mod.op = Operations(ctx)
            mod.upgrade()
            # Idempotent second run must not fail
            mod.upgrade()

        con = sqlite3.connect(path)
        cols = [r[1] for r in con.execute("PRAGMA table_info(sales)").fetchall()]
        assert "profit" in cols
        row = con.execute("SELECT id, amount, profit, party FROM sales WHERE id='old-1'").fetchone()
        con.close()
        eng.dispose()
        assert row == ("old-1", 5500.0, None, "Old Customer")
    finally:
        if os.path.exists(path):
            os.remove(path)
