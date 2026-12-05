# Security Architecture & Enforcement

## 1. Multi-Tenant Isolation & RBAC
- Every tenant-scoped resource carries `organization_id` (and `project_id` where applicable).
- Backend API routes never trust `organization_id` or `project_id` supplied in payloads or path parameters without verifying server-side membership via `OrganizationMember` / `ProjectMember` / `TeamMember`.
- Role hierarchy: `organization_owner` > `organization_admin` > `project_admin` > `developer` > `reviewer` > `viewer`.
- Sensitive mutations (role changes, policy edits, project creation, login/logout, future PR/transformation triggers) write immutable entries to `audit_logs`.

## 2. Frontend-Only Security Enforcement (Critical Invariant)
- AI agents are never trusted to enforce their own path permissions.
- Every `ProjectPolicy` defines explicit `allowed_paths` (e.g. `frontend/src/components/**`) and `restricted_paths` (e.g. `backend/**`, `database/**`, `infrastructure/**`, `.github/workflows/**`).
- Before any patch can be committed or turned into a PR, the **Policy Enforcement Engine** validates the actual Git diff and resulting filesystem tree against:
  - Added, modified, deleted, and renamed paths
  - Symlink targets and path traversal (`..`)
  - Package manifests (`package.json`), lockfiles, build configs, and CI workflows
- Any violation rejects the patch and records an entry in `security_events`.

## 3. GitHub App & Secret Isolation
- Enterprise GitHub integration uses **GitHub App** authentication (short-lived installation tokens signed via App private key).
- Private keys and installation tokens reside exclusively in the trusted control plane and are **never** mounted or passed into AI agent prompts or sandbox containers.
- Structured logging redacts `Authorization`, cookies, tokens, and secrets.

## 4. Sandbox Execution Isolation
- Untrusted repository code (`npm install`, `tsc`, `eslint`, `vitest`, `playwright`) runs exclusively inside disposable Docker containers using gVisor (`runsc`) or equivalent isolation with:
  - Strict CPU, memory, disk, and PID limits
  - No host Docker socket mount
  - Restricted network egress
  - No production database credentials or cloud metadata access

## 5. Human-in-the-Loop Delivery
- Agents cannot approve or merge pull requests.
- Approvals are cryptographically/record-bound to the exact `reviewed_commit_sha` / patch digest; subsequent modifications invalidate prior approvals.
