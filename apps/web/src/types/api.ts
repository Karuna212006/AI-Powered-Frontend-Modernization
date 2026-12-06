export type Role =
  | "organization_owner"
  | "organization_admin"
  | "project_admin"
  | "developer"
  | "reviewer"
  | "viewer";

export interface UserRead {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  role: Role;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in_seconds: number;
  active_organization_id: string | null;
  user: UserRead;
  organizations: OrganizationSummary[];
}

export interface MeResponse {
  user: UserRead;
  active_organization_id: string | null;
  active_role: Role | null;
  organizations: OrganizationSummary[];
}

export interface ModuleStatus {
  module: string;
  phase: string;
  available: boolean;
  detail: string;
}

export interface DashboardSummary {
  organization_id: string;
  projects_count: number;
  policies_confirmed_count: number;
  teams_count: number;
  members_count: number;
  audit_events_count: number;
  connected_repositories_count: number;
  indexed_components_count: number;
  active_transformations_count: number;
  completed_transformations_count: number;
  pending_approvals_count: number;
  test_success_rate: number | null;
  avg_transformation_duration_seconds: number | null;
  model_cost_usd: number | null;
  module_statuses: ModuleStatus[];
}

export interface ProjectRead {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string | null;
  default_framework: string;
  status: string;
  effective_role: Role | null;
  policy_confirmed: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProjectPolicyRead {
  id: string;
  project_id: string;
  allowed_paths: string[];
  restricted_paths: string[];
  permissions: {
    create_components: boolean;
    modify_components: boolean;
    delete_components: boolean;
    modify_backend: boolean;
    modify_infrastructure: boolean;
  };
  delivery: {
    automatic_pr_creation: boolean;
    automatic_merge: boolean;
    human_approval_required: boolean;
    max_transformation_cycles: number;
  };
  confirmed_by_user_id: string | null;
  confirmed_at: string | null;
  updated_at: string;
}

export interface ProjectMemberRead {
  id: string;
  project_id: string;
  user_id: string | null;
  team_id: string | null;
  principal_name: string;
  principal_email: string | null;
  role: Role;
  created_at: string;
}

export interface OrganizationMemberRead {
  id: string;
  organization_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  created_at: string;
}

export interface TeamRead {
  id: string;
  organization_id: string;
  name: string;
  description: string | null;
  member_count: number;
  created_at: string;
}

export interface AuditLogRead {
  id: string;
  organization_id: string;
  project_id: string | null;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  request_id: string | null;
  ip_address: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface GitHubStatusResponse {
  configured: boolean;
  has_app_id: boolean;
  has_private_key: boolean;
  has_webhook_secret: boolean;
  api_base_url: string;
}

export interface IntegrationConnectionRead {
  id: string;
  organization_id: string;
  provider: string;
  installation_id: number;
  account_login: string;
  account_type: string;
  status: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface GitHubRemoteRepositoryRead {
  github_repo_id: number;
  owner: string;
  name: string;
  full_name: string;
  default_branch: string;
  clone_url: string;
  is_private: boolean;
  description: string | null;
}

export interface RepositorySnapshotRead {
  id: string;
  repository_id: string;
  commit_sha: string;
  branch: string;
  status: string;
  file_count: number;
  error_message: string | null;
  indexed_at: string | null;
  created_at: string;
}

export interface RepositoryRead {
  id: string;
  organization_id: string;
  project_id: string;
  integration_connection_id: string | null;
  provider: string;
  github_repo_id: number;
  owner: string;
  name: string;
  full_name: string;
  default_branch: string;
  is_private: boolean;
  framework_metadata: Record<string, unknown>;
  last_synced_at: string | null;
  created_at: string;
  latest_snapshot: RepositorySnapshotRead | null;
}

export interface BranchRead {
  name: string;
  commit_sha: string;
  protected: boolean;
}

export interface CommitRead {
  sha: string;
  message: string;
  author_name: string;
  authored_at: string | null;
}

export interface RepositoryFileRead {
  id: string;
  snapshot_id: string;
  file_path: string;
  language: string | null;
  sha256: string;
  byte_size: number;
}

export interface FileContentResponse {
  snapshot_id: string;
  file_path: string;
  content: string;
}

export interface ComponentPropItem {
  name: string;
  type: string;
  required: boolean;
}

export interface ComponentSummaryRead {
  id: string;
  organization_id: string;
  project_id: string;
  snapshot_id: string;
  name: string;
  file_path: string;
  framework: string;
  export_type: string;
  category: string;
  props_type_name: string | null;
  props_schema: ComponentPropItem[];
  hooks: string[];
  imports: string[];
  styles: string[];
  test_files: string[];
  last_commit_sha: string;
  created_at: string;
}

export interface RelatedComponentRef {
  id: string;
  name: string;
  file_path: string;
  dependency_type: string;
}

export interface ComponentDetailRead extends ComponentSummaryRead {
  dependencies: RelatedComponentRef[];
  usages: RelatedComponentRef[];
  is_shared: boolean;
}

export interface SnapshotAnalysisResponse {
  snapshot_id: string;
  commit_sha: string;
  framework_metadata: {
    adapter?: string;
    framework?: string;
    reactVersion?: string | null;
    typescriptVersion?: string | null;
    buildSystem?: string | null;
    packageManager?: string;
    cssFrameworks?: string[];
    componentLibraries?: string[];
    testingFrameworks?: string[];
  };
  components_count: number;
  dependencies_count: number;
  tokens_count: number;
}

export interface GraphNodeRead {
  id: string;
  name: string;
  file_path: string;
  category: string;
  export_type: string;
  consumer_count: number;
}

export interface GraphEdgeRead {
  id: string;
  source: string;
  target: string;
  dependency_type: string;
}

export interface ComponentGraphResponse {
  snapshot_id: string;
  nodes: GraphNodeRead[];
  edges: GraphEdgeRead[];
}

export interface DesignTokenRead {
  id: string;
  snapshot_id: string;
  token_name: string;
  category: string;
  value: string;
  source_path: string;
}

export interface FigmaConnectionRead {
  id: string;
  organization_id: string;
  account_name: string;
  account_email: string | null;
  status: string;
  created_at: string;
}

export interface FigmaNodeSummary {
  id: string;
  name: string;
  type: string;
}

export interface FigmaFileInspectResponse {
  file_key: string;
  file_name: string;
  nodes: FigmaNodeSummary[];
}

export interface FigmaDesignReferenceRead {
  id: string;
  organization_id: string;
  project_id: string;
  figma_connection_id: string | null;
  file_key: string;
  file_name: string;
  node_id: string | null;
  node_name: string | null;
  screenshot_url: string | null;
  extracted_spec: {
    node_name?: string;
    colors?: string[];
    typography?: Array<Record<string, unknown>>;
    spacing?: Array<Record<string, unknown>>;
    layout_properties?: Array<Record<string, unknown>>;
    uncertainties?: string[];
  };
  mapped_components: Array<{
    figma_node_id: string;
    figma_node_name: string;
    component_name: string | null;
    file_path: string | null;
    confidence: string;
    uncertain: boolean;
  }>;
  created_at: string;
}

export interface ChangeRequestRead {
  id: string;
  organization_id: string;
  project_id: string;
  snapshot_id: string | null;
  figma_reference_id: string | null;
  title: string;
  description: string;
  target_component_names: string[];
  acceptance_criteria: string[];
  constraints: string[];
  structured_spec: {
    objective?: string;
    target_components?: string[];
    visual_changes?: string[];
    behavioral_changes?: string[];
    preserve?: string[];
    acceptance_criteria?: string[];
    risk_level?: string;
    ambiguities?: string[];
    conflicts?: string[];
    out_of_scope_flags?: string[];
    clarification_questions?: string[];
    analysis_source?: string;
  };
  ambiguities: string[];
  impact_analysis: {
    directly_affected?: Array<{ id: string; name: string; file_path: string; category: string }>;
    upstream_consumers?: Array<{ id: string; name: string; file_path: string; category: string }>;
    downstream_dependencies?: Array<{ id: string; name: string; file_path: string; category: string }>;
    shared_component_risks?: string[];
    affected_test_files?: string[];
    blast_radius_count?: number;
    regression_risk?: string;
  };
  clarification_needed: boolean;
  base_commit_sha: string | null;
  status: string;
  temporal_workflow_id: string | null;
  max_cycles: number;
  created_at: string;
  updated_at: string;
}

export interface TransformationPlanRead {
  id: string;
  change_request_id: string;
  cycle_number: number;
  plan_json: {
    objective?: string;
    strategy?: string;
    steps?: Array<{
      step_order: number;
      action: string;
      target_component: string;
      target_file_path: string;
      rationale: string;
    }>;
    verification_checks?: string[];
  };
  policy_validated: boolean;
  policy_violations: string[];
  created_at: string;
}

export interface ExecutionJobRead {
  id: string;
  cycle_id: string;
  agent_name: string;
  status: string;
  output_summary: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface ChangeRequestDetailRead extends ChangeRequestRead {
  plans: TransformationPlanRead[];
  cycles: Array<{ id: string; cycle_number: number; status: string; repair_attempts: number; summary: string | null }>;
  jobs: ExecutionJobRead[];
  events: Array<{ id: string; event_type: string; payload_json: Record<string, unknown>; created_at: string }>;
}

export interface MCPToolDefinition {
  server: string;
  name: string;
  description: string;
  read_only: boolean;
  implemented_phase: string;
}

export interface AgentDefinition {
  id: string;
  role: string;
  description: string;
  can_write_sandbox: boolean;
  allowed_mcp_tools: string[];
  implemented_phase: string;
}

export interface FileChangeRead {
  id: string;
  cycle_id: string;
  change_request_id: string;
  file_path: string;
  change_type: string;
  additions: number;
  deletions: number;
  diff_object_key: string;
  original_content: string;
  modified_content: string;
  policy_status: string;
  created_at: string;
}

export interface ExecutionArtifactRead {
  id: string;
  change_request_id: string;
  cycle_id: string;
  artifact_type: string;
  object_key: string;
  content_type: string;
  byte_size: number;
  sha256: string;
  created_at: string;
}

export interface SecurityEventRead {
  id: string;
  organization_id: string;
  project_id: string | null;
  change_request_id: string | null;
  severity: string;
  event_type: string;
  violated_path: string | null;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface TransformationExecutionResponse {
  change_request_id: string;
  cycle_id: string;
  cycle_number: number;
  status: string;
  isolation_mode: string;
  branch_name: string;
  commit_sha: string | null;
  policy_passed: boolean;
  file_changes: FileChangeRead[];
  security_events: SecurityEventRead[];
  artifacts: ExecutionArtifactRead[];
}

export interface TestArtifactRead {
  id: string;
  test_run_id: string;
  name: string;
  object_key: string;
  content_type: string;
  byte_size: number;
  created_at: string;
}

export interface TestRunRead {
  id: string;
  organization_id: string;
  project_id: string;
  change_request_id: string;
  cycle_id: string;
  suite_type: string;
  status: string;
  summary_json: Record<string, unknown>;
  duration_ms: number;
  created_at: string;
  artifacts: TestArtifactRead[];
}

export interface TestExecutionSummaryResponse {
  change_request_id: string;
  cycle_id: string;
  status: string;
  all_passed: boolean;
  runs: TestRunRead[];
}

export interface VisualComparisonRead {
  id: string;
  change_request_id: string;
  cycle_id: string;
  viewport: string;
  width: number;
  height: number;
  baseline_object_key: string;
  modified_object_key: string;
  diff_object_key: string;
  pixel_diff_ratio: number;
  threshold: number;
  layout_metrics: Record<string, unknown>;
  passed: boolean;
  notes: string | null;
  created_at: string;
}

export interface VisualComparisonSummaryResponse {
  change_request_id: string;
  cycle_id: string;
  status: string;
  all_passed: boolean;
  comparisons: VisualComparisonRead[];
}

export interface ApprovalRead {
  id: string;
  organization_id: string;
  project_id: string;
  pull_request_id: string;
  change_request_id: string;
  reviewer_user_id: string | null;
  reviewed_commit_sha: string;
  decision: "approved" | "changes_requested" | "rejected" | string;
  comment: string | null;
  is_valid: boolean;
  created_at: string;
}

export interface PullRequestRead {
  id: string;
  organization_id: string;
  project_id: string;
  change_request_id: string;
  repository_id: string;
  pr_number: number;
  title: string;
  description: string;
  branch_name: string;
  base_branch: string;
  base_commit_sha: string;
  head_commit_sha: string;
  url: string;
  status: string;
  mergeable_state: string;
  changed_files_summary: Array<{
    file_path: string;
    change_type: string;
    additions: number;
    deletions: number;
    policy_status: string;
  }>;
  test_summary: {
    total_runs?: number;
    passed_runs?: number;
    failed_runs?: number;
    all_passed?: boolean;
  };
  visual_summary: {
    total_viewports?: number;
    passed_viewports?: number;
    failed_viewports?: number;
    all_passed?: boolean;
  };
  risk_assessment: string;
  created_at: string;
  updated_at: string;
  approvals: ApprovalRead[];
}

export interface PullRequestDetailRead extends PullRequestRead {
  file_changes: Array<{
    id: string;
    cycle_id: string;
    file_path: string;
    change_type: string;
    additions: number;
    deletions: number;
    original_content: string;
    modified_content: string;
    policy_status: string;
  }>;
  test_runs: Array<{
    id: string;
    cycle_id: string;
    suite_type: string;
    status: string;
    summary_json: Record<string, unknown>;
    duration_ms: number;
    created_at: string;
  }>;
  visual_comparisons: Array<{
    id: string;
    cycle_id: string;
    viewport: string;
    width: number;
    height: number;
    pixel_diff_ratio: number;
    threshold: number;
    passed: boolean;
    notes: string | null;
  }>;
}

export interface RemoteReviewComment {
  id: number;
  author: string | null;
  body: string;
  path: string | null;
  commit_id: string | null;
  created_at: string | null;
}

export interface PullRequestSyncResponse {
  pull_request: PullRequestRead;
  invalidated_approvals_count: number;
  review_comments: RemoteReviewComment[];
}

export interface BudgetAndHardeningStatus {
  organization_id: string;
  monthly_tokens_used: number;
  monthly_token_budget: number;
  monthly_cost_usd_used: number;
  monthly_cost_budget_usd: number;
  token_utilization_pct: number;
  cost_utilization_pct: number;
  prometheus_metrics_path: string;
  rls_policies_count: number;
  rls_dialect_active: boolean;
  otel_configured: boolean;
  langfuse_configured: boolean;
}
