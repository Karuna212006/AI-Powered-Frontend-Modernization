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
