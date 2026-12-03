"""Durable set catalogue sync and normalized minifigure membership.

Revision ID: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("owned_sets") as batch:
        batch.add_column(sa.Column("variant_candidates", sa.Text()))
        batch.add_column(sa.Column("sync_page", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("sync_attempts", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("sync_after", sa.String()))
        batch.add_column(sa.Column("sync_error", sa.String(60)))
        batch.add_column(sa.Column("catalog_synced_at", sa.String()))
    op.create_table(
        "set_figures",
        sa.Column("owned_set_id", sa.String(36), sa.ForeignKey("owned_sets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("external_id", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("image_url", sa.String(500)),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="positive_set_figure_quantity"),
    )


def downgrade():
    op.drop_table("set_figures")
    with op.batch_alter_table("owned_sets") as batch:
        batch.drop_column("catalog_synced_at")
        batch.drop_column("sync_error")
        batch.drop_column("sync_after")
        batch.drop_column("sync_attempts")
        batch.drop_column("sync_page")
        batch.drop_column("variant_candidates")
