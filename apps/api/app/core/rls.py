from dataclasses import dataclass

# Tenant-scoped tables carrying a direct `organization_id` column.
DIRECT_ORG_RLS_TABLES: tuple[str, ...] = (
    "teams",
    "projects",
    "audit_logs",
    "integration_connections",
    "repositories",
    "repository_snapshots",
    "components",
    "figma_connections",
    "figma_design_references",
    "change_requests",
    "transformation_plans",
    "model_usage",
    "execution_artifacts",
    "security_events",
    "test_runs",
    "visual_comparisons",
    "pull_requests",
    "approvals",
)

# Child tables isolated via `snapshot_id -> repository_snapshots.organization_id`.
SNAPSHOT_CHILD_RLS_TABLES: tuple[str, ...] = (
    "repository_files",
    "component_dependencies",
    "design_tokens",
)

# Auth-bootstrap membership table: allows pre-tenant login lookup when GUC is unset,
# while enforcing strict organization isolation whenever `app.current_organization_id` is active.
AUTH_SCOPED_RLS_TABLES: tuple[str, ...] = ("organization_members",)

CURRENT_ORG_EXPR = "NULLIF(current_setting('app.current_organization_id', true), '')::uuid"


@dataclass(frozen=True)
class RlsPolicySpec:
    table_name: str
    policy_name: str
    using_expr: str


def build_rls_policy_specs() -> list[RlsPolicySpec]:
    specs: list[RlsPolicySpec] = []
    for table in DIRECT_ORG_RLS_TABLES:
        specs.append(
            RlsPolicySpec(
                table_name=table,
                policy_name=f"tenant_isolation_{table}",
                using_expr=f"organization_id = {CURRENT_ORG_EXPR}",
            )
        )
    for table in SNAPSHOT_CHILD_RLS_TABLES:
        specs.append(
            RlsPolicySpec(
                table_name=table,
                policy_name=f"tenant_isolation_{table}",
                using_expr=(
                    "EXISTS (SELECT 1 FROM repository_snapshots rs "
                    f"WHERE rs.id = {table}.snapshot_id AND rs.organization_id = {CURRENT_ORG_EXPR})"
                ),
            )
        )
    for table in AUTH_SCOPED_RLS_TABLES:
        specs.append(
            RlsPolicySpec(
                table_name=table,
                policy_name=f"tenant_isolation_{table}",
                using_expr=(f"({CURRENT_ORG_EXPR} IS NULL OR organization_id = {CURRENT_ORG_EXPR})"),
            )
        )
    return specs


def build_rls_enable_statements() -> list[str]:
    stmts: list[str] = []
    for spec in build_rls_policy_specs():
        stmts.append(f"ALTER TABLE {spec.table_name} ENABLE ROW LEVEL SECURITY;")
        stmts.append(f"ALTER TABLE {spec.table_name} FORCE ROW LEVEL SECURITY;")
        stmts.append(f"DROP POLICY IF EXISTS {spec.policy_name} ON {spec.table_name};")
        stmts.append(
            f"CREATE POLICY {spec.policy_name} ON {spec.table_name} "
            f"USING ({spec.using_expr}) WITH CHECK ({spec.using_expr});"
        )
    return stmts


def build_rls_disable_statements() -> list[str]:
    stmts: list[str] = []
    for spec in reversed(build_rls_policy_specs()):
        stmts.append(f"DROP POLICY IF EXISTS {spec.policy_name} ON {spec.table_name};")
        stmts.append(f"ALTER TABLE {spec.table_name} NO FORCE ROW LEVEL SECURITY;")
        stmts.append(f"ALTER TABLE {spec.table_name} DISABLE ROW LEVEL SECURITY;")
    return stmts
