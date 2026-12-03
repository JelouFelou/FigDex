"""Manual wishlist entries and atomic transfer support.

Revision ID: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wishlist",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("figure_id", sa.String(36), sa.ForeignKey("minifigures.id"), nullable=False),
        sa.Column("desired_origin", sa.String(20)),
        sa.Column("quantity_remaining", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("quantity_remaining > 0", name="positive_wishlist_quantity"),
        sa.CheckConstraint(
            "desired_origin IS NULL OR desired_origin IN ('lego','replica','third_party')",
            name="valid_desired_origin",
        ),
    )
    op.create_index("ix_wishlist_figure_id", "wishlist", ["figure_id"])


def downgrade():
    op.drop_index("ix_wishlist_figure_id", table_name="wishlist")
    op.drop_table("wishlist")
