"""Track one approved set figure import for safe transaction undo.

Revision ID: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("set_figure_allocations", sa.Column("mutation_key", sa.String(36)))
    op.create_index(
        "ix_set_figure_allocations_mutation_key",
        "set_figure_allocations", ["mutation_key"],
    )


def downgrade():
    op.drop_index("ix_set_figure_allocations_mutation_key", table_name="set_figure_allocations")
    op.drop_column("set_figure_allocations", "mutation_key")
