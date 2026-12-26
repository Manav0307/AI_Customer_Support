"""console

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

INDEX = "uq_tms_writes_one_per_ndr"


def _one_per_ndr(where: str) -> None:
    op.drop_index(INDEX, table_name="tms_writes")
    op.create_index(
        INDEX, "tms_writes", ["ndr_pk", "action"], unique=True, postgresql_where=sa.text(where)
    )


def upgrade() -> None:
    op.add_column("conversations", sa.Column("owner", sa.String(), nullable=True))
    op.add_column("tms_writes", sa.Column("after_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_tms_writes_after", "tms_writes", "tms_writes", ["after_id"], ["id"])
    _one_per_ndr("action <> 'address' AND status NOT IN ('rejected', 'replaced')")
    op.create_index("ix_ndrs_attempted_at", "ndrs", ["attempted_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_ndrs_attempted_at", table_name="ndrs")
    _one_per_ndr("action <> 'address' AND status <> 'rejected'")
    op.drop_constraint("fk_tms_writes_after", "tms_writes", type_="foreignkey")
    op.drop_column("tms_writes", "after_id")
    op.drop_column("conversations", "owner")
