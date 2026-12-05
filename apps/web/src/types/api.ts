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
