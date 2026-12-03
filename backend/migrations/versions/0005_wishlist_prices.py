"""Wishlist priority and prices paid per collection copy.

Revision ID: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("wishlist") as batch:
        batch.add_column(sa.Column("priority", sa.Integer(), nullable=False, server_default="2"))
        batch.add_column(sa.Column("target_price_minor", sa.Integer()))
        batch.create_check_constraint("valid_wishlist_priority", "priority BETWEEN 1 AND 3")
        batch.create_check_constraint(
            "nonnegative_target_price", "target_price_minor IS NULL OR target_price_minor >= 0"
        )
    with op.batch_alter_table("collection_items") as batch:
        batch.add_column(sa.Column("purchase_price_minor", sa.Integer()))
        batch.create_check_constraint(
            "nonnegative_purchase_price",
            "purchase_price_minor IS NULL OR purchase_price_minor >= 0",
        )


def downgrade():
    with op.batch_alter_table("collection_items") as batch:
        batch.drop_constraint("nonnegative_purchase_price", type_="check")
        batch.drop_column("purchase_price_minor")
    with op.batch_alter_table("wishlist") as batch:
        batch.drop_constraint("nonnegative_target_price", type_="check")
        batch.drop_constraint("valid_wishlist_priority", type_="check")
        batch.drop_column("target_price_minor")
        batch.drop_column("priority")
