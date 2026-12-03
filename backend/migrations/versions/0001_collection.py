"""Initial manual collection and persistent preferences.

Revision ID: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "minifigures",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("theme", sa.String(120)),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.CheckConstraint("length(trim(name)) > 0", name="figure_name_required"),
    )
    op.create_table(
        "collection_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("figure_id", sa.String(36), sa.ForeignKey("minifigures.id"), nullable=False),
        sa.Column("origin", sa.String(20), nullable=False),
        sa.Column("condition", sa.String(20), nullable=False),
        sa.Column("completeness", sa.String(20)),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="positive_quantity"),
        sa.CheckConstraint("origin IN ('lego','replica','third_party')", name="valid_origin"),
        sa.CheckConstraint("condition IN ('new','used','damaged')", name="valid_condition"),
        sa.CheckConstraint(
            "completeness IS NULL OR completeness IN ('complete','incomplete')",
            name="valid_completeness",
        ),
    )
    op.create_index("ix_collection_items_figure_id", "collection_items", ["figure_id"])
    op.create_table(
        "mutations",
        sa.Column("key", sa.String(36), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.UniqueConstraint("key"),
    )
    op.create_table(
        "preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("language", sa.String(2), nullable=False),
        sa.CheckConstraint("language IN ('pl','en')", name="valid_language"),
    )
    op.execute("INSERT INTO preferences (id, language) VALUES (1, 'pl')")


def downgrade():
    op.drop_table("preferences")
    op.drop_table("mutations")
    op.drop_index("ix_collection_items_figure_id", table_name="collection_items")
    op.drop_table("collection_items")
    op.drop_table("minifigures")
