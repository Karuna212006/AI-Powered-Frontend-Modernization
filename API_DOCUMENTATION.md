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
