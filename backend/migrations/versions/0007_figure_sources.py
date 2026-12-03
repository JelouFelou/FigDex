"""Persist source identity only after an explicit catalog choice.

Revision ID: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "figure_sources",
        sa.Column("figure_id", sa.String(36), sa.ForeignKey("minifigures.id"), primary_key=True),
        sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("external_id", sa.String(50), nullable=False),
        sa.Column("image_url", sa.String(500)),
        sa.UniqueConstraint("provider", "external_id"),
    )


def downgrade():
    op.drop_table("figure_sources")
