"""enable Row-Level Security on all tenant-scoped tables (T-007)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Tablas tenant-scoped con su columna de tenant.
# workspaces se filtra por id (no tiene workspace_id).
_TENANT_TABLES: list[tuple[str, str]] = [
    ("workspaces", "id"),
    ("workspace_members", "workspace_id"),
    ("creation_sessions", "workspace_id"),
    ("session_temp_files", "workspace_id"),
    ("creation_inputs", "workspace_id"),
    ("generation_jobs", "workspace_id"),
    ("generation_results", "workspace_id"),
    ("saved_results", "workspace_id"),
    ("editable_projects", "workspace_id"),
    ("publication_intents", "workspace_id"),
    ("library_assets", "workspace_id"),
]


def _is_postgresql() -> bool:
    bind = op.get_bind()
    return bind.dialect.name == "postgresql"


def upgrade() -> None:
    if not _is_postgresql():
        # SQLite (y otros) no soportan RLS: migracion no-op.
        return

    for table, column in _TENANT_TABLES:
        qtable = f'"{table}"'
        qcolumn = f'"{column}"'
        op.execute(sa.text(f"ALTER TABLE {qtable} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {qtable} FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {qtable}"))
        op.execute(
            sa.text(
                f"CREATE POLICY tenant_isolation ON {qtable} "
                f"USING ({qcolumn} = current_setting('app.current_workspace_id', true)::uuid) "
                f"WITH CHECK ({qcolumn} = current_setting('app.current_workspace_id', true)::uuid)"
            )
        )


def downgrade() -> None:
    if not _is_postgresql():
        return

    for table, _column in _TENANT_TABLES:
        qtable = f'"{table}"'
        op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {qtable}"))
        op.execute(sa.text(f"ALTER TABLE {qtable} NO FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {qtable} DISABLE ROW LEVEL SECURITY"))