"""Phase 9: PostgreSQL Row-Level Security tenant isolation policies.

Revision ID: 20261206_0008
Revises: 20261206_0007
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.core.rls import build_rls_disable_statements, build_rls_enable_statements

revision: str = "20261206_0008"
down_revision: str | None = "20261206_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for stmt in build_rls_enable_statements():
        op.execute(sa.text(stmt))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for stmt in build_rls_disable_statements():
        op.execute(sa.text(stmt))
