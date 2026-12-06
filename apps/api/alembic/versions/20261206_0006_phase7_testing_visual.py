"""Phase 7 schema: test_runs, test_artifacts, visual_comparisons.

Revision ID: 20261206_0006
Revises: 20261206_0005
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_0006"
down_revision: str | Sequence[str] | None = "20261206_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PortableJSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "test_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id", sa.Uuid(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "change_request_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("change_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cycle_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("transformation_cycles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("suite_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("summary_json", PortableJSON, nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_test_runs_cr_cycle", "test_runs", ["change_request_id", "cycle_id"])
    op.create_index("ix_test_runs_org", "test_runs", ["organization_id"])

    op.create_table(
        "test_artifacts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "test_run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_test_artifacts_run", "test_artifacts", ["test_run_id"])

    op.create_table(
        "visual_comparisons",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id", sa.Uuid(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "change_request_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("change_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cycle_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("transformation_cycles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("viewport", sa.String(length=32), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("baseline_object_key", sa.String(length=512), nullable=False),
        sa.Column("modified_object_key", sa.String(length=512), nullable=False),
        sa.Column("diff_object_key", sa.String(length=512), nullable=False),
        sa.Column("pixel_diff_ratio", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("layout_metrics", PortableJSON, nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_visual_comp_cr_cycle", "visual_comparisons", ["change_request_id", "cycle_id"])
    op.create_index("ix_visual_comp_org", "visual_comparisons", ["organization_id"])


def downgrade() -> None:
    op.drop_table("visual_comparisons")
    op.drop_table("test_artifacts")
    op.drop_table("test_runs")
