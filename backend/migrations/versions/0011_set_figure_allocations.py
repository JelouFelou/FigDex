"""Track which physical collection copies came from owned LEGO sets.

Revision ID: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "set_figure_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("set_number", sa.String(15), nullable=False),
        sa.Column("external_id", sa.String(50), nullable=False),
        sa.Column(
            "collection_item_id", sa.String(36),
            sa.ForeignKey("collection_items.id", ondelete="SET NULL"),
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="positive_set_allocation_quantity"),
        sa.CheckConstraint("action IN ('add','link','skip')", name="valid_set_allocation_action"),
    )
    op.create_index(
        "ix_set_figure_allocations_set_number", "set_figure_allocations", ["set_number"],
    )
    op.create_index(
        "ix_set_figure_allocations_external_id", "set_figure_allocations", ["external_id"],
    )
    op.create_index(
        "ix_set_figure_allocations_collection_item_id",
        "set_figure_allocations", ["collection_item_id"],
    )


def downgrade():
    op.drop_table("set_figure_allocations")
