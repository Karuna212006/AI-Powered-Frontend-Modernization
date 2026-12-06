# API Documentation (`/api/v1`)

Interactive OpenAPI documentation is served by FastAPI at `/docs` and `/api/v1/openapi.json`.

## System Endpoints
- `GET /health` — Liveness probe (`{"status": "ok", "service": "eftp-api"}`)
- `GET /ready` — Readiness probe reporting real database and Redis status

## Phase 1 Endpoints (`/api/v1`)

### Authentication (`/auth`)
- `POST /auth/register` — Register user, bootstrap initial organization as `organization_owner`, return JWT pair
- `POST /auth/login` — Authenticate email/password and optional `organization_id`
- `POST /auth/refresh` — Rotate refresh token (revokes previous session JTI)
- `POST /auth/logout` — Revoke current access token JTI
- `GET /auth/me` — Current user, active organization, active role, and memberships
- `POST /auth/switch-organization` — Switch active organization after server-side membership check

### Organizations & Teams (`/organizations`, `/teams`)
- `GET /organizations` — List user's organizations
- `POST /organizations` — Create organization (caller becomes `organization_owner`)
- `GET /organizations/current` — Active organization metadata
- `GET /organizations/current/members` — List members in active organization
- `POST /organizations/current/members` — Add registered user by email with RBAC role (`organization_admin`+)
- `PATCH /organizations/current/members/{member_id}` — Update member role (protects last `organization_owner`)
- `DELETE /organizations/current/members/{member_id}` — Remove member
- `GET /teams` — List teams in active organization
- `POST /teams` — Create team (`organization_admin`+)
- `GET /teams/{team_id}/members` — List team members
- `POST /teams/{team_id}/members` — Add organization user to team
- `DELETE /teams/{team_id}/members/{user_id}` — Remove user from team

### Projects & Frontend-Only Policies (`/projects`)
- `GET /projects` — Paginated list of projects authorized for caller in active organization
- `POST /projects` — Create project with default `ProjectPolicy` (`project_admin`+)
- `GET /projects/{project_id}` — Get authorized project
- `PATCH /projects/{project_id}` — Update project (`project_admin`+)
- `DELETE /projects/{project_id}` — Soft-delete project (`organization_admin`+)
- `GET /projects/{project_id}/members` — List project user/team assignments
- `POST /projects/{project_id}/members` — Assign user or team from same organization
- `DELETE /projects/{project_id}/members/{member_id}` — Remove assignment
- `GET /projects/{project_id}/policy` — Retrieve frontend-only `ProjectPolicy`
- `PUT /projects/{project_id}/policy` — Update & confirm `ProjectPolicy` (enforces `modify_backend=false`, `modify_infrastructure=false`, `automatic_merge=false`, `human_approval_required=true`)

### Analytics & Audit Logs
- `GET /analytics/dashboard` — Real organization-scoped counts and module availability flags
- `GET /audit-logs` — Paginated organization-scoped audit log entries (`reviewer`+)

## Phase 2 Endpoints (`/api/v1`)

### GitHub App Integrations & Webhooks (`/integrations/github`, `/webhooks`)
- `GET /integrations/github/status` — Configuration status of GitHub App credentials and webhook secret
- `GET /integrations/github/connections` — List organization GitHub App installation connections
- `POST /integrations/github/connections` — Verify and connect a GitHub App `installation_id` (`organization_admin`+)
- `GET /integrations/github/connections/{connection_id}/repositories` — List accessible repositories for installation
- `DELETE /integrations/github/connections/{connection_id}` — Disconnect installation (`organization_admin`+)
- `POST /webhooks/github` — HMAC-SHA256 signed webhook receiver (`installation` suspend/unsuspend/delete)

### Repositories & Isolated Snapshots (`/repositories`)
- `GET /repositories` — List repositories linked to authorized projects in active organization
- `POST /repositories` — Link GitHub repository to an authorized project (`project_admin`+)
- `GET /repositories/{repo_id}` — Repository metadata and latest snapshot
- `GET /repositories/{repo_id}/branches` — Live branches from GitHub API
- `GET /repositories/{repo_id}/commits` — Live commits for a branch from GitHub API
- `POST /repositories/{repo_id}/snapshots` — Clone repository branch into isolated workspace, extract tracked files, record exact `commit_sha`
- `GET /repositories/{repo_id}/snapshots` — List snapshots for a repository
- `GET /repositories/snapshots/{snapshot_id}/files` — Paginated extracted source file inventory
- `GET /repositories/snapshots/{snapshot_id}/file-content` — Path-traversal-guarded file reader for snapshot workspace

## Phase 3 Endpoints (`/api/v1`)

### Repository Intelligence & Components (`/components`)
- `POST /components/snapshots/{snapshot_id}/analyze` — Select framework adapter (`ReactTypeScriptViteAdapter`), execute `ts-morph` AST analysis on isolated snapshot workspace, persist components, dependency graph, and design tokens
- `GET /components` — Paginated search/filter of discovered components scoped to authorized projects
- `GET /components/{component_id}` — Detailed component metadata (props, hooks, styles, test files, child dependencies, parent usages, `is_shared`, `last_commit_sha`)
- `GET /components/snapshots/{snapshot_id}/graph` — Directed component dependency graph nodes and edges
- `GET /components/snapshots/{snapshot_id}/tokens` — Extracted CSS/theme design tokens

## Phase 4 & Phase 5 Endpoints (`/api/v1`)

### Figma Integration (`/figma`)
- `GET /figma/connections` — List organization Figma connections (tokens encrypted at rest, never returned)
- `POST /figma/connections` — Verify token via Figma `/v1/me` and store encrypted connection (`organization_admin`+)
- `DELETE /figma/connections/{connection_id}` — Disconnect Figma workspace
- `GET /figma/connections/{connection_id}/files/{file_key}` — Inspect file pages/frames/nodes
- `POST /figma/references` — Extract palette, typography, spacing, layout, and component mappings with uncertainty flags
- `GET /figma/references` — List extracted Figma design references

### Requirement Processing, Impact Analysis & Planning (`/requirements`)
- `POST /requirements` — Execute Agents 1–4 (Repo Context, Requirement Understanding, Impact Graph BFS, Policy-Validated Transformation Plan) and create `ChangeRequest` + `TransformationCycle` + `ExecutionJob`s
- `GET /requirements` — List change requests scoped to authorized projects
- `GET /requirements/{request_id}` — Detailed change request with plans, cycles, jobs, and workflow events
- `POST /requirements/{request_id}/cancel` — Cancel change request workflow

### MCP Gateway & Agent Registry (`/mcp`)
- `GET /mcp/tools` — List registered MCP tools across `github`, `repo_analysis`, `figma`, `transformation`, `testing`, `review`
- `GET /mcp/agents` — List the 8 specialized Pydantic-typed agents and their tool permissions
- `GET /mcp/llm-status` — LiteLLM gateway configuration status
- `POST /mcp/invoke` — Controlled, audited invocation of authorized MCP tools (e.g., `transformation.validate_paths`, `repo_analysis.list_components`)

## Phase 6 Endpoints (`/api/v1`)

### Sandboxed Transformation & Security Enforcement (`/transformations`, `/security`)
- `POST /transformations/{change_request_id}/execute` — Execute bounded transformation cycle (1..`max_cycles`) using `ts-morph` AST transformer inside isolated sandbox workspace, validate resulting Git tree/diff via Frontend-Only Security Gate, store artifacts & `FileChange` patches, or record `SecurityEvent` and revert on violation
- `GET /transformations/{change_request_id}/changes` — Retrieve per-file `original_content`, `modified_content`, additions/deletions, and policy status for Monaco Diff Viewer
- `GET /security/events` — Paginated frontend-only security violation events (`reviewer`+)

## Phase 7 Endpoints (`/api/v1`)

### Testing, Visual Comparison & Artifacts (`/tests`, `/comparisons`, `/artifacts`)
- `POST /tests/{change_request_id}/run` — Execute `TestingEngine` (`typecheck`, `lint`, `build`, `unit_tests`, `playwright`, `storybook`, `accessibility`) inside transformed sandbox, record `TestRun` & `TestArtifact` logs, transition to `Visual validation` or `Repairing`
- `GET /tests/{change_request_id}` — List test suite results and log artifact metadata
- `POST /comparisons/{change_request_id}/run` — Execute multi-viewport (`desktop`, `tablet`, `mobile`) visual & pixel comparison via Pillow with antialiasing tolerance, store PNG artifacts, transition to `Awaiting review` or `Repairing`
- `GET /comparisons/{change_request_id}` — List viewport visual comparisons
- `GET /artifacts/content?key=...` — Tenant-verified artifact byte retrieval (`image/png`, diffs, logs)

## Phase 8 Endpoints (`/api/v1`)

### GitHub Pull Requests, SHA-Bound Human Approvals & Sync (`/pull-requests`)
- `GET /pull-requests` — List pull requests across authorized projects (optional `project_id`, `change_request_id` filters), including SHA-bound `Approval` records
- `POST /pull-requests/{change_request_id}/create` — Re-verify frontend-only security compliance, push sandbox branch via `WorkspaceService`, generate markdown PR evidence via `ReviewAndReportingAgent` (objective, base/head SHAs, diffs, risk, test summary, visual summary, cycle history), and create GitHub PR via `GitHubAppService`
- `GET /pull-requests/{pr_id}` — Detailed PR evidence bundle including approvals, file changes, test runs, and visual comparisons
- `POST /pull-requests/{pr_id}/review` — Record mandatory human decision (`approved` | `changes_requested` | `rejected`) bound strictly to `pr.head_commit_sha`; restricted to `reviewer`, `project_admin`, `organization_admin`, and `organization_owner` roles (`developer` and `viewer` receive `403`, `automatic_merge=False`)
- `POST /pull-requests/{pr_id}/sync` — Synchronize live GitHub PR state, `mergeable_state`, and review comments; automatically invalidates prior `Approval` rows (`is_valid=False`) whenever `head_commit_sha` advances

## Phase 9 Endpoints (`/api/v1` & System)

### Enterprise Hardening, Observability & Budgets (`/analytics/budget`, `/metrics`)
- `GET /analytics/budget` — Retrieve active organization monthly LLM token and USD cost usage against configured budget ceilings, plus PostgreSQL RLS policy count and OTel/Langfuse telemetry readiness
- `GET /metrics` (root HTTP endpoint) — Prometheus text exposition metrics (`eftp_http_requests_total`, `eftp_http_request_duration_seconds`, `eftp_llm_tokens_total`, `eftp_llm_cost_usd_total`, `eftp_llm_budget_rejections_total`, `eftp_security_violations_total`, `eftp_pr_reviews_total`)
