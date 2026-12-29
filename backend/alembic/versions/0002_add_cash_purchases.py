"""Add cash_purchases table (preserves all existing data; works on Postgres & SQLite)."""
from alembic import op
import sqlalchemy as sa

revision = "0002_add_cash_purchases"
down_revision = "0001_add_sale_profit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "cash_purchases" in insp.get_table_names():
        return
    op.create_table(
        "cash_purchases",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("party", sa.String(length=200), nullable=True),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_cash_purchases_business_id", "cash_purchases", ["business_id"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "cash_purchases" not in insp.get_table_names():
        return
    op.drop_index("ix_cash_purchases_business_id", table_name="cash_purchases")
    op.drop_table("cash_purchases")
