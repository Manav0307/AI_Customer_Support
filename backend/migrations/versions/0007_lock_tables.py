"""lock every table against Supabase's public data API

With row security on and no rules, only the owner of the tables (our app) can read them.

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TABLES = (
    "ai_calls alembic_version brand_settings conversations events messages ndrs opt_outs "
    "proposals tenants tms_writes webhook_events"
).split()


def upgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
