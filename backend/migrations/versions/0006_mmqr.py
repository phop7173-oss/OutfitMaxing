"""mmqr: shop_settings MMQR columns + 'mmqr' payment method

Revision ID: 0006
Revises: 0005

Adds the static merchant MMQR payload settings (disabled, empty by
default -- placeholders until the owner pastes the payload issued by
their bank/wallet) and allows 'mmqr' in orders.payment_method /
payments.method. Downgrade restores the old check constraints, so it
will fail if MMQR orders/payments already exist; that is deliberate --
delete or convert those rows first rather than silently losing them.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({','.join(repr(v) for v in values)})"


def _replace_method_constraints(methods: tuple[str, ...]) -> None:
    op.drop_constraint("ck_orders_payment_method_valid", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_payment_method_valid", "orders", _in("payment_method", methods)
    )
    op.drop_constraint("ck_payments_method_valid", "payments", type_="check")
    op.create_check_constraint("ck_payments_method_valid", "payments", _in("method", methods))


def upgrade() -> None:
    op.add_column(
        "shop_settings",
        sa.Column("mmqr_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("shop_settings", sa.Column("mmqr_payload", sa.Text(), nullable=True))
    op.add_column("shop_settings", sa.Column("mmqr_display_name", sa.String(100), nullable=True))
    _replace_method_constraints(("cod", "kbzpay", "wavepay", "mmqr"))


def downgrade() -> None:
    _replace_method_constraints(("cod", "kbzpay", "wavepay"))
    op.drop_column("shop_settings", "mmqr_display_name")
    op.drop_column("shop_settings", "mmqr_payload")
    op.drop_column("shop_settings", "mmqr_enabled")
