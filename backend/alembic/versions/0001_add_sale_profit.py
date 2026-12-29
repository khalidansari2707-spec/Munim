"""Add nullable sales.profit column (keeps legacy sales intact with NULL profit)."""
from alembic import op
import sqlalchemy as sa

revision = "0001_add_sale_profit"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "sales" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("sales")}
    if "profit" not in cols:
        with op.batch_alter_table("sales") as batch_op:
            batch_op.add_column(sa.Column("profit", sa.Float(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "sales" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("sales")}
    if "profit" in cols:
        with op.batch_alter_table("sales") as batch_op:
            batch_op.drop_column("profit")
