"""Durable user photos per figure and origin.

Revision ID: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_media",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("content_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("original_ext", sa.String(5), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.CheckConstraint("width > 0 AND height > 0", name="positive_user_media_size"),
    )
    op.create_table(
        "figure_photos",
        sa.Column("figure_id", sa.String(36), sa.ForeignKey("minifigures.id"), primary_key=True),
        sa.Column("origin", sa.String(20), primary_key=True),
        sa.Column("media_id", sa.String(36), sa.ForeignKey("user_media.id"), nullable=False),
        sa.CheckConstraint("origin IN ('lego','replica','third_party')", name="valid_photo_origin"),
    )
    op.create_index("ix_figure_photos_media_id", "figure_photos", ["media_id"])


def downgrade():
    op.drop_index("ix_figure_photos_media_id", table_name="figure_photos")
    op.drop_table("figure_photos")
    op.drop_table("user_media")
