# Database Schema Specification

All tables use **UUID primary keys**, explicit foreign keys, `created_at` / `updated_at` UTC timestamps, soft-delete (`deleted_at`) where appropriate, and `organization_id` tenant scoping for isolation and future PostgreSQL Row-Level Security (RLS).

Large blobs (diffs, logs, screenshots) are stored in S3/MinIO object storage and referenced by URI/key in PostgreSQL.

## Table Groups

### 1. Identity & Organization (Implemented in Phase 1)
- `organizations`: `id`, `name`, `slug` (unique), `settings_json`, timestamps, `deleted_at`
- `users`: `id`, `email` (unique), `full_name`, `password_hash`, `is_active`, `is_superuser`, timestamps
- `organization_members`: `id`, `organization_id` (FK), `user_id` (FK), `role` (`organization_owner`, `organization_admin`, `project_admin`, `developer`, `reviewer`, `viewer`), timestamps
- `teams`: `id`, `organization_id` (FK), `name`, `description`, timestamps, `deleted_at`
- `team_members`: `id`, `team_id` (FK), `user_id` (FK), `role`, timestamps
- `projects`: `id`, `organization_id` (FK), `name`, `slug`, `description`, `default_framework`, `status`, timestamps, `deleted_at`
- `project_members`: `id`, `project_id` (FK), `user_id` (FK), `team_id` (nullable FK), `role`, timestamps
- `sessions`: `id`, `user_id` (FK), `active_organization_id` (FK), `refresh_token_jti` (unique), `ip_address`, `user_agent`, `expires_at`, `revoked_at`, timestamps

### 2. Security, Governance & Policies (Phase 1 Core + Phase 6–9 Extensions)
- `project_policies`: `id`, `project_id` (FK, unique), `allowed_paths` (JSONB), `restricted_paths` (JSONB), `permissions` (JSONB), `delivery` (JSONB), `confirmed_by_user_id`, `confirmed_at`, timestamps
- `audit_logs`: `id`, `organization_id` (FK), `project_id` (nullable FK), `actor_user_id` (nullable FK), `action`, `resource_type`, `resource_id`, `request_id`, `ip_address`, `metadata_json` (JSONB), `created_at`
- `security_events`: `id`, `organization_id` (FK), `project_id` (nullable FK), `change_request_id` (nullable FK), `severity`, `event_type`, `violated_path`, `details_json` (JSONB), `created_at`
- `model_usage`: `id`, `organization_id` (FK), `project_id`, `change_request_id`, `provider`, `model_name`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, `created_at`

### 3. Repository Intelligence (Phase 2–3)
- `repositories`: `id`, `organization_id`, `project_id`, `provider`, `owner`, `name`, `default_branch`, `framework_metadata` (JSONB), timestamps
- `repository_snapshots`: `id`, `repository_id`, `commit_sha`, `branch`, `status`, `indexed_at`, timestamps
- `repository_files`: `id`, `snapshot_id`, `file_path`, `language`, `sha256`, `byte_size`
- `components`: `id`, `snapshot_id`, `project_id`, `name`, `file_path`, `framework`, `export_type`, `props_schema` (JSONB), `hooks` (JSONB), `last_commit_sha`, timestamps
- `component_dependencies`: `id`, `snapshot_id`, `source_component_id`, `target_component_id`, `dependency_type`
- `design_tokens`: `id`, `snapshot_id`, `token_name`, `category`, `value`, `source_path`

### 4. Integrations (Phase 2 & 4)
- `integration_connections`: `id`, `organization_id`, `provider`, `installation_id`, `account_login`, `status`, `metadata_json`, timestamps
- `figma_connections`: `id`, `organization_id`, `account_name`, `encrypted_token_ref`, `status`, timestamps
- `figma_design_references`: `id`, `project_id`, `figma_connection_id`, `file_key`, `node_id`, `extracted_spec` (JSONB), timestamps

### 5. Transformation & Workflow (Phase 4–6)
- `change_requests`: `id`, `organization_id`, `project_id`, `created_by_user_id`, `title`, `description`, `structured_spec` (JSONB), `base_commit_sha`, `status`, `temporal_workflow_id`, timestamps
- `transformation_plans`: `id`, `change_request_id`, `cycle_number`, `plan_json` (JSONB), `policy_validated`, timestamps
- `transformation_cycles`: `id`, `change_request_id`, `cycle_number`, `status`, `repair_attempts`, `summary`, timestamps
- `execution_jobs`: `id`, `cycle_id`, `agent_name`, `status`, `started_at`, `finished_at`, `error_message`
- `file_changes`: `id`, `cycle_id`, `file_path`, `change_type`, `diff_object_key`, `policy_status`
- `execution_artifacts`: `id`, `cycle_id`, `artifact_type`, `object_key`, `content_type`, `byte_size`, `created_at`

### 6. Testing & Delivery (Phase 7–8)
- `test_runs`: `id`, `cycle_id`, `suite_type`, `status`, `summary_json` (JSONB), `duration_ms`, timestamps
- `test_artifacts`: `id`, `test_run_id`, `name`, `object_key`, `created_at`
- `visual_comparisons`: `id`, `cycle_id`, `viewport`, `baseline_object_key`, `modified_object_key`, `diff_object_key`, `pixel_diff_ratio`, `passed`, timestamps
- `approvals`: `id`, `change_request_id`, `reviewer_user_id`, `reviewed_commit_sha`, `decision`, `comment`, `created_at`
- `pull_requests`: `id`, `change_request_id`, `repository_id`, `pr_number`, `branch_name`, `head_commit_sha`, `url`, `status`, `mergeable_state`, timestamps
- `workflow_events`: `id`, `change_request_id`, `event_type`, `payload_json` (JSONB), `created_at`
