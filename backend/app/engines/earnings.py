"""Shared deterministic earnings & shop-expense rules (IST-aware)."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.business import Expense, Payment, Sale, Transaction

# Fixed UTC+05:30 (India has no DST; avoids missing tzdata on Windows/minimal containers)
IST = timezone(timedelta(hours=5, minutes=30))

SHOP_EXPENSE_CATEGORIES = (
    "rent",
    "electricity",
    "salary",
    "tea",
    "transport",
    "repairs",
    "other",
)

EXPENSE_CATEGORY_ERROR = (
    "Only shop running expenses are allowed: "
    + ", ".join(SHOP_EXPENSE_CATEGORIES)
    + ". Do not add supplier stock payments here."
)


def ist_today(now: datetime | None = None) -> date:
    return (now or datetime.now(IST)).astimezone(IST).date()


def period_bounds_ist(period: str = "all", now: datetime | None = None) -> tuple[date | None, date | None]:
    """Return inclusive (start_date, end_date) in IST for today/week/month/all."""
    p = (period or "all").strip().lower()
    today = ist_today(now)
    if p == "today":
        return today, today
    if p == "week":
        start = today - timedelta(days=today.weekday())  # Monday
        return start, today
    if p == "month":
        start = today.replace(day=1)
        return start, today
    return None, None


def normalize_expense_category(category: str | None) -> str:
    cat = (category or "").strip().lower()
    if cat not in SHOP_EXPENSE_CATEGORIES:
        raise ValueError(EXPENSE_CATEGORY_ERROR)
    return cat


def earnings_summary(
    db: Session,
    business_id: str,
    period: str = "all",
    now: datetime | None = None,
) -> dict:
    """Single source of truth for Dashboard, Analytics, and ONE assistant.

    Net earning = sum(sale.profit where profit IS NOT NULL) - sum(shop expenses).
    Supplier/invoice payments are NOT expenses and never appear in shop expenses.
    """
    date_from, date_to = period_bounds_ist(period, now=now)

    sale_stmt = select(
        func.coalesce(func.sum(Sale.amount), 0.0),
        func.coalesce(func.sum(Sale.profit), 0.0),
        func.count(Sale.id),
        func.count(Sale.profit),
    ).where(Sale.business_id == business_id)

    exp_stmt = select(func.coalesce(func.sum(Expense.amount), 0.0)).where(
        Expense.business_id == business_id
    )

    if date_from is not None:
        sale_stmt = sale_stmt.where(Sale.txn_date >= date_from)
        exp_stmt = exp_stmt.where(Expense.txn_date >= date_from)
    if date_to is not None:
        sale_stmt = sale_stmt.where(Sale.txn_date <= date_to)
        exp_stmt = exp_stmt.where(Expense.txn_date <= date_to)

    total_sales, total_sale_profit, sales_count, sales_with_profit = db.execute(sale_stmt).one()
    total_expenses = db.scalar(exp_stmt) or 0.0

    total_sales_f = round(float(total_sales or 0.0), 2)
    total_sale_profit_f = round(float(total_sale_profit or 0.0), 2)
    total_expenses_f = round(float(total_expenses or 0.0), 2)
    net_earning_f = round(total_sale_profit_f - total_expenses_f, 2)
    missing_profit = int((sales_count or 0) - (sales_with_profit or 0))

    return {
        "period": (period or "all").lower(),
        "timezone": "IST",
        "date_from": str(date_from) if date_from else None,
        "date_to": str(date_to) if date_to else None,
        "total_sales": total_sales_f,
        "total_sale_profit": total_sale_profit_f,
        "total_expenses": total_expenses_f,
        "net_earning": net_earning_f,
        "profit": net_earning_f,  # backwards-compatible alias
        "sales_count": int(sales_count or 0),
        "sales_without_profit_count": missing_profit,
    }


def weekly_supplier_payments(db: Session, business_id: str) -> dict[str, float]:
    """Aggregate executed sandbox supplier payments by IST week_start (Monday)."""
    rows = db.execute(
        select(Transaction.simulated_at, Transaction.amount)
        .join(Payment, Transaction.payment_id == Payment.id)
        .where(
            Payment.business_id == business_id,
            Transaction.status == "simulated_success",
        )
    ).all()
    weeks: dict[str, float] = {}
    for sim_at, amt in rows:
        if sim_at is None:
            continue
        dt = sim_at if sim_at.tzinfo else sim_at.replace(tzinfo=timezone.utc)
        d = dt.astimezone(IST).date()
        key = str(d - timedelta(days=d.weekday()))
        weeks[key] = round(weeks.get(key, 0.0) + float(amt or 0.0), 2)
    return weeks
