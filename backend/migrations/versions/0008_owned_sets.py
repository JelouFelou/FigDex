"""User-owned sets and import audit, without raw exports.

Revision ID: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "owned_sets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("number", sa.String(15), nullable=False, unique=True),
        sa.Column("canonical_number", sa.String(15)),
        sa.Column("name", sa.String(200)),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("catalog_status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="positive_owned_set_quantity"),
        sa.CheckConstraint(
            "catalog_status IN ('unresolved','pending','ready','no_minifigs','failed')",
            name="valid_owned_set_status",
        ),
    )
    op.create_index("ix_owned_sets_canonical_number", "owned_sets", ["canonical_number"])
    op.create_table(
        "set_import_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_kind", sa.String(30), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("added", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("kept", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
    )


def downgrade():
    op.drop_table("set_import_sessions")
    op.drop_index("ix_owned_sets_canonical_number", table_name="owned_sets")
    op.drop_table("owned_sets")
