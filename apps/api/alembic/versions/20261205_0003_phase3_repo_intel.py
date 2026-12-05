"""Phase 3 repository intelligence: components, component dependencies, design tokens.

Revision ID: 20261205_0003
Revises: 20261205_0002
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261205_0003"
down_revision: str | Sequence[str] | None = "20261205_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PortableJSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "components",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "snapshot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("repository_snapshots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("file_path", sa.String(length=1024), nullable=False),
        sa.Column("framework", sa.String(length=64), nullable=False),
        sa.Column("export_type", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("props_type_name", sa.String(length=200), nullable=True),
        sa.Column("props_schema", PortableJSON, nullable=False),
        sa.Column("hooks", PortableJSON, nullable=False),
        sa.Column("imports", PortableJSON, nullable=False),
        sa.Column("styles", PortableJSON, nullable=False),
        sa.Column("test_files", PortableJSON, nullable=False),
        sa.Column("last_commit_sha", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("snapshot_id", "file_path", "name", name="uq_component_snapshot_file_name"),
    )
    op.create_index("ix_components_snapshot_name", "components", ["snapshot_id", "name"])
    op.create_index("ix_components_project_name", "components", ["project_id", "name"])

    op.create_table(
        "component_dependencies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "snapshot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("repository_snapshots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_component_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "target_component_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dependency_type", sa.String(length=40), nullable=False),
        sa.UniqueConstraint(
            "snapshot_id",
            "source_component_id",
            "target_component_id",
            "dependency_type",
            name="uq_component_dep_edge",
        ),
    )
    op.create_index("ix_component_deps_source", "component_dependencies", ["source_component_id"])
    op.create_index("ix_component_deps_target", "component_dependencies", ["target_component_id"])

    op.create_table(
        "design_tokens",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "snapshot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("repository_snapshots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("value", sa.String(length=512), nullable=False),
        sa.Column("source_path", sa.String(length=1024), nullable=False),
    )
    op.create_index("ix_design_tokens_snapshot", "design_tokens", ["snapshot_id", "category"])


def downgrade() -> None:
    op.drop_table("design_tokens")
    op.drop_table("component_dependencies")
    op.drop_table("components")
