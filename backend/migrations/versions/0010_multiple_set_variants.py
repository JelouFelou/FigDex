"""Allow several owned catalogue variants for one imported set number.

Revision ID: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "owned_set_variants",
        sa.Column("owned_set_id", sa.String(36), sa.ForeignKey("owned_sets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.String(15), primary_key=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("catalog_status", sa.String(20), nullable=False),
        sa.Column("sync_page", sa.Integer(), nullable=False),
        sa.Column("sync_attempts", sa.Integer(), nullable=False),
        sa.Column("sync_after", sa.String()),
        sa.Column("sync_error", sa.String(60)),
        sa.CheckConstraint("quantity > 0", name="positive_owned_set_variant_quantity"),
        sa.CheckConstraint(
            "catalog_status IN ('pending','ready','no_minifigs','failed')",
            name="valid_owned_set_variant_status",
        ),
    )
    op.create_table(
        "set_variant_figures",
        sa.Column("owned_set_id", sa.String(36), primary_key=True),
        sa.Column("variant_number", sa.String(15), primary_key=True),
        sa.Column("external_id", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("image_url", sa.String(500)),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owned_set_id", "variant_number"],
            ["owned_set_variants.owned_set_id", "owned_set_variants.number"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("quantity > 0", name="positive_set_variant_figure_quantity"),
    )


def downgrade():
    op.drop_table("set_variant_figures")
    op.drop_table("owned_set_variants")
