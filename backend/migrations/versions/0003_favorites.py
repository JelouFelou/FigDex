"""Favorite marker per figure and origin.

Revision ID: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "favorites",
        sa.Column("figure_id", sa.String(36), sa.ForeignKey("minifigures.id"), primary_key=True),
        sa.Column("origin", sa.String(20), primary_key=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.CheckConstraint("origin IN ('lego','replica','third_party')", name="valid_origin"),
    )


def downgrade():
    op.drop_table("favorites")
