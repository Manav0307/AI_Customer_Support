"""webhook events, and how we heard about each failed delivery

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("awb", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("signals", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column(
            "next_attempt_at", sa.DateTime(timezone=True), server_default=now, nullable=False
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "uq_webhook_events_one_waiting",
        "webhook_events",
        ["awb"],
        unique=True,
        postgresql_where=sa.text("status = 'waiting'"),
    )
    op.add_column("ndrs", sa.Column("found_by", sa.String(), server_default="poll", nullable=False))
    op.add_column("tenants", sa.Column("webhook_mark", sa.String()))
    op.add_column("tenants", sa.Column("webhook_registered_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("tenants", "webhook_registered_at")
    op.drop_column("tenants", "webhook_mark")
    op.drop_column("ndrs", "found_by")
    op.drop_table("webhook_events")
