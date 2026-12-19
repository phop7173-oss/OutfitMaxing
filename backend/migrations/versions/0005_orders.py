"""orders: shop_settings singleton, orders, order_items, order_events, payments

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

ORDER_STATUSES = (
    "pending_payment",
    "payment_review",
    "paid",
    "confirmed",
    "processing",
    "packing",
    "ready_for_dispatch",
    "shipped",
    "delivered",
    "cancelled",
    "refund_pending",
    "refunded",
)


def _id() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        server_default=sa.text("gen_random_uuid()"),
        nullable=False,
    )


def _uuid(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=nullable)


def _now(name: str, default: str = "now()") -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text(default), nullable=False
    )


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({','.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.execute("CREATE SEQUENCE order_code_seq START WITH 1 INCREMENT BY 1")

    op.create_table(
        "shop_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "delivery_fee_yangon_mmk", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "delivery_fee_other_mmk", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("free_delivery_threshold_mmk", sa.BigInteger(), nullable=True),
        sa.Column("kbzpay_display_name", sa.String(100), nullable=True),
        sa.Column("kbzpay_number", sa.String(30), nullable=True),
        sa.Column("wavepay_display_name", sa.String(100), nullable=True),
        sa.Column("wavepay_number", sa.String(30), nullable=True),
        sa.Column("cod_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("cod_areas_note", sa.String(500), nullable=True),
        sa.Column(
            "reservation_expiry_hours", sa.Integer(), server_default=sa.text("24"), nullable=False
        ),
        _now("created_at"),
        _now("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shop_settings")),
        sa.CheckConstraint("id = 1", name=op.f("ck_shop_settings_singleton")),
        sa.CheckConstraint(
            "delivery_fee_yangon_mmk >= 0", name=op.f("ck_shop_settings_yangon_fee_non_negative")
        ),
        sa.CheckConstraint(
            "delivery_fee_other_mmk >= 0", name=op.f("ck_shop_settings_other_fee_non_negative")
        ),
        sa.CheckConstraint(
            "free_delivery_threshold_mmk IS NULL OR free_delivery_threshold_mmk >= 0",
            name=op.f("ck_shop_settings_free_threshold_non_negative"),
        ),
        sa.CheckConstraint(
            "reservation_expiry_hours >= 1 AND reservation_expiry_hours <= 168",
            name=op.f("ck_shop_settings_expiry_hours_valid"),
        ),
    )
    # Defaults are placeholders, not business decisions: fees 0, COD off,
    # no payment display numbers until the owner sets them in Admin.
    op.execute("INSERT INTO shop_settings (id) VALUES (1)")

    op.create_table(
        "orders",
        _id(),
        sa.Column("order_code", sa.String(20), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("address", sa.String(500), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("township", sa.String(100), nullable=False),
        sa.Column("instructions", sa.String(1000), nullable=True),
        sa.Column("payment_method", sa.String(12), nullable=False),
        sa.Column(
            "payment_status", sa.String(12), server_default=sa.text("'unpaid'"), nullable=False
        ),
        sa.Column(
            "status",
            sa.String(20),
            server_default=sa.text("'pending_payment'"),
            nullable=False,
        ),
        sa.Column("subtotal_mmk", sa.BigInteger(), nullable=False),
        sa.Column("delivery_fee_mmk", sa.BigInteger(), nullable=False),
        sa.Column("total_mmk", sa.BigInteger(), nullable=False),
        sa.Column("payment_reference", sa.String(100), nullable=True),
        sa.Column("reservation_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refund_restock", sa.Boolean(), nullable=True),
        _now("created_at"),
        _now("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("order_code", name=op.f("uq_orders_order_code")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_orders_idempotency_key")),
        sa.CheckConstraint(_in("status", ORDER_STATUSES), name=op.f("ck_orders_status_valid")),
        sa.CheckConstraint(
            _in("payment_method", ("cod", "kbzpay", "wavepay")),
            name=op.f("ck_orders_payment_method_valid"),
        ),
        sa.CheckConstraint(
            _in("payment_status", ("unpaid", "under_review", "paid", "rejected", "refunded")),
            name=op.f("ck_orders_payment_status_valid"),
        ),
        sa.CheckConstraint("subtotal_mmk >= 0", name=op.f("ck_orders_subtotal_non_negative")),
        sa.CheckConstraint(
            "delivery_fee_mmk >= 0", name=op.f("ck_orders_delivery_fee_non_negative")
        ),
        sa.CheckConstraint(
            "total_mmk = subtotal_mmk + delivery_fee_mmk", name=op.f("ck_orders_total_matches")
        ),
    )
    op.create_index("ix_orders_status_created", "orders", ["status", "created_at"])
    op.create_index("ix_orders_phone", "orders", ["phone"])

    op.create_table(
        "order_items",
        _id(),
        _uuid("order_id"),
        _uuid("variant_id", nullable=True),
        _uuid("reservation_id", nullable=True),
        sa.Column("product_code", sa.String(20), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("colour", sa.String(30), nullable=True),
        sa.Column("size", sa.String(30), nullable=True),
        sa.Column("unit_price_mmk", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_mmk", sa.BigInteger(), nullable=False),
        sa.Column("image_url", sa.Text(), nullable=True),
        _now("created_at", "clock_timestamp()"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_order_items_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["product_variants.id"],
            name=op.f("fk_order_items_variant_id_product_variants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reservation_id"],
            ["inventory_reservations.id"],
            name=op.f("fk_order_items_reservation_id_inventory_reservations"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_order_items_quantity_positive")),
        sa.CheckConstraint("unit_price_mmk > 0", name=op.f("ck_order_items_unit_price_positive")),
        sa.CheckConstraint(
            "line_total_mmk = unit_price_mmk * quantity",
            name=op.f("ck_order_items_line_total_matches"),
        ),
    )
    op.create_index("ix_order_items_order", "order_items", ["order_id"])

    op.create_table(
        "order_events",
        _id(),
        _uuid("order_id"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        _uuid("actor_user_id", nullable=True),
        _now("created_at", "clock_timestamp()"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_events")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_order_events_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["staff_users.id"],
            name=op.f("fk_order_events_actor_user_id_staff_users"),
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            _in("status", ORDER_STATUSES), name=op.f("ck_order_events_status_valid")
        ),
    )
    op.create_index("ix_order_events_order_created", "order_events", ["order_id", "created_at"])

    op.create_table(
        "payments",
        _id(),
        _uuid("order_id"),
        sa.Column("method", sa.String(12), nullable=False),
        sa.Column("reference", sa.String(100), nullable=True),
        sa.Column("amount_mmk", sa.BigInteger(), nullable=False),
        sa.Column(
            "status", sa.String(12), server_default=sa.text("'under_review'"), nullable=False
        ),
        sa.Column("note", sa.String(500), nullable=True),
        _uuid("verified_by_user_id", nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        _now("created_at"),
        _now("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_payments_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by_user_id"],
            ["staff_users.id"],
            name=op.f("fk_payments_verified_by_user_id_staff_users"),
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            _in("method", ("cod", "kbzpay", "wavepay")), name=op.f("ck_payments_method_valid")
        ),
        sa.CheckConstraint(
            "status IN ('under_review','approved','rejected')",
            name=op.f("ck_payments_status_valid"),
        ),
        sa.CheckConstraint("amount_mmk >= 0", name=op.f("ck_payments_amount_non_negative")),
    )
    op.create_index("ix_payments_order_created", "payments", ["order_id", "created_at"])


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("order_events")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("shop_settings")
    op.execute("DROP SEQUENCE order_code_seq")
