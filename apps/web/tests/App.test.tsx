import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App, { queryClient } from "@/App";
import { useAuthStore } from "@/stores/authStore";

describe("EFTP Web Console", () => {
  beforeEach(() => {
    queryClient.clear();
    useAuthStore.getState().clearSession();
    window.history.pushState({}, "", "/");
  });

  it("renders authentication screen when signed out and toggles to registration", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(screen.getByText(/Enterprise Frontend Transformation Platform/i)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Sign in$/i }).length).toBeGreaterThanOrEqual(1);

    await user.click(screen.getByRole("button", { name: /^Register$/i }));
    expect(screen.getByLabelText(/Organization Name/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Create account & organization/i })).toBeInTheDocument();
  });

  it("renders live dashboard metrics when authenticated", async () => {
    useAuthStore.getState().setSession({
      access_token: "test-access-token",
      refresh_token: "test-refresh-token",
      token_type: "bearer",
      expires_in_seconds: 1800,
      active_organization_id: "org-1",
      user: {
        id: "user-1",
        email: "alice@acme.dev",
        full_name: "Alice Architect",
        is_active: true,
        created_at: "2026-12-05T00:00:00Z",
      },
      organizations: [
        {
          id: "org-1",
          name: "Acme Frontend",
          slug: "acme-frontend-123",
          role: "organization_owner",
        },
      ],
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/analytics/budget")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              organization_id: "org-1",
              monthly_tokens_used: 1200,
              monthly_token_budget: 2000000,
              monthly_cost_usd_used: 0.0012,
              monthly_cost_budget_usd: 50.0,
              token_utilization_pct: 0.06,
              cost_utilization_pct: 0.0,
              prometheus_metrics_path: "/metrics",
              rls_policies_count: 22,
              rls_dialect_active: false,
              otel_configured: false,
              langfuse_configured: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            organization_id: "org-1",
            projects_count: 3,
            policies_confirmed_count: 2,
            teams_count: 1,
            members_count: 4,
            audit_events_count: 12,
            connected_repositories_count: 0,
            indexed_components_count: 0,
            active_transformations_count: 0,
            completed_transformations_count: 0,
            pending_approvals_count: 0,
            test_success_rate: null,
            avg_transformation_duration_seconds: null,
            model_cost_usd: null,
            module_statuses: [
              {
                module: "Identity, Orgs, Projects & Policy Engine",
                phase: "Phase 1",
                available: true,
                detail: "Operational",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    });

    render(<App />);

    expect(await screen.findByText("Organization Overview")).toBeInTheDocument();
    expect(await screen.findByText("2 policy-confirmed")).toBeInTheDocument();
    expect(screen.getByText("Phase 1: Operational")).toBeInTheDocument();
    expect(await screen.findByText("Enterprise Hardening & Budget Controls")).toBeInTheDocument();
    expect(await screen.findByText(/RLS Policies Defined: 22/)).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("renders repository management and shows GitHub App credentials status", async () => {
    useAuthStore.getState().setSession({
      access_token: "test-access-token",
      refresh_token: "test-refresh-token",
      token_type: "bearer",
      expires_in_seconds: 1800,
      active_organization_id: "org-1",
      user: {
        id: "user-1",
        email: "alice@acme.dev",
        full_name: "Alice Architect",
        is_active: true,
        created_at: "2026-12-05T00:00:00Z",
      },
      organizations: [
        {
          id: "org-1",
          name: "Acme Frontend",
          slug: "acme-frontend-123",
          role: "organization_owner",
        },
      ],
    });
    window.history.pushState({}, "", "/repositories");

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/integrations/github/status")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              configured: false,
              has_app_id: false,
              has_private_key: false,
              has_webhook_secret: false,
              api_base_url: "https://api.github.com",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.includes("/projects")) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } }),
      );
    });

    render(<App />);

    expect(await screen.findByText("Repository Management")).toBeInTheDocument();
    expect(
      await screen.findByText("GitHub App credentials are not configured on this server"),
    ).toBeInTheDocument();
    expect(screen.getByText("Credentials Pending")).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("renders component explorer with AST-discovered component props and relationships", async () => {
    useAuthStore.getState().setSession({
      access_token: "test-access-token",
      refresh_token: "test-refresh-token",
      token_type: "bearer",
      expires_in_seconds: 1800,
      active_organization_id: "org-1",
      user: {
        id: "user-1",
        email: "alice@acme.dev",
        full_name: "Alice Architect",
        is_active: true,
        created_at: "2026-12-05T00:00:00Z",
      },
      organizations: [
        {
          id: "org-1",
          name: "Acme Frontend",
          slug: "acme-frontend-123",
          role: "organization_owner",
        },
      ],
    });
    window.history.pushState({}, "", "/components");

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith("/repositories")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "repo-1",
                organization_id: "org-1",
                project_id: "proj-1",
                integration_connection_id: "conn-1",
                provider: "github",
                github_repo_id: 1001,
                owner: "acme",
                name: "web",
                full_name: "acme/web",
                default_branch: "main",
                is_private: true,
                framework_metadata: {
                  adapter: "ReactTypeScriptViteAdapter",
                  framework: "react",
                  reactVersion: "^18.3.1",
                },
                last_synced_at: null,
                created_at: "2026-12-05T00:00:00Z",
                latest_snapshot: null,
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.includes("/repositories/repo-1/snapshots")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "snap-1",
                repository_id: "repo-1",
                commit_sha: "abc1234567",
                branch: "main",
                status: "ready",
                file_count: 5,
                error_message: null,
                indexed_at: "2026-12-05T00:00:00Z",
                created_at: "2026-12-05T00:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.includes("/components/comp-1")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "comp-1",
              organization_id: "org-1",
              project_id: "proj-1",
              snapshot_id: "snap-1",
              name: "Sidebar",
              file_path: "src/components/Sidebar.tsx",
              framework: "react",
              export_type: "named",
              category: "component",
              props_type_name: "SidebarProps",
              props_schema: [{ name: "collapsed", type: "boolean", required: false }],
              hooks: ["useState"],
              imports: ["react"],
              styles: [],
              test_files: ["src/components/Sidebar.test.tsx"],
              last_commit_sha: "abc1234567",
              created_at: "2026-12-05T00:00:00Z",
              dependencies: [],
              usages: [],
              is_shared: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.includes("/components?")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  id: "comp-1",
                  organization_id: "org-1",
                  project_id: "proj-1",
                  snapshot_id: "snap-1",
                  name: "Sidebar",
                  file_path: "src/components/Sidebar.tsx",
                  framework: "react",
                  export_type: "named",
                  category: "component",
                  props_type_name: "SidebarProps",
                  props_schema: [{ name: "collapsed", type: "boolean", required: false }],
                  hooks: ["useState"],
                  imports: ["react"],
                  styles: [],
                  test_files: ["src/components/Sidebar.test.tsx"],
                  last_commit_sha: "abc1234567",
                  created_at: "2026-12-05T00:00:00Z",
                },
              ],
              total: 1,
              limit: 200,
              offset: 0,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<App />);

    expect(await screen.findByText("Component Explorer")).toBeInTheDocument();
    expect(await screen.findByText("ReactTypeScriptViteAdapter")).toBeInTheDocument();
    expect(await screen.findByText("SidebarProps", { exact: false })).toBeInTheDocument();
    expect(await screen.findByText("collapsed")).toBeInTheDocument();
    expect(screen.getByText("useState")).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("renders transformation planning and agent registry views", async () => {
    useAuthStore.getState().setSession({
      access_token: "test-access-token",
      refresh_token: "test-refresh-token",
      token_type: "bearer",
      expires_in_seconds: 1800,
      active_organization_id: "org-1",
      user: {
        id: "user-1",
        email: "alice@acme.dev",
        full_name: "Alice Architect",
        is_active: true,
        created_at: "2026-12-05T00:00:00Z",
      },
      organizations: [
        {
          id: "org-1",
          name: "Acme Frontend",
          slug: "acme-frontend-123",
          role: "organization_owner",
        },
      ],
    });
    window.history.pushState({}, "", "/transformations");

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/mcp/llm-status")) {
        return Promise.resolve(
          new Response(JSON.stringify({ configured: false, default_model: "gpt-4o-mini" }), { status: 200 }),
        );
      }
      if (url.includes("/projects")) {
        return Promise.resolve(
          new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }), { status: 200 }),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<App />);

    expect(await screen.findByText("Transformation Requests & Agent Planning")).toBeInTheDocument();
    expect(await screen.findByText("Deterministic Planner (No LLM Key)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Agents & MCP Registry/i })).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("renders transformation diff viewer when file changes exist", async () => {
    useAuthStore.getState().setSession({
      access_token: "test-access-token",
      refresh_token: "test-refresh-token",
      token_type: "bearer",
      expires_in_seconds: 1800,
      active_organization_id: "org-1",
      user: {
        id: "user-1",
        email: "alice@acme.dev",
        full_name: "Alice Architect",
        is_active: true,
        created_at: "2026-12-06T00:00:00Z",
      },
      organizations: [
        {
          id: "org-1",
          name: "Acme Frontend",
          slug: "acme-frontend-123",
          role: "organization_owner",
        },
      ],
    });
    window.history.pushState({}, "", "/transformations");

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/mcp/llm-status")) {
        return Promise.resolve(new Response(JSON.stringify({ configured: false, default_model: "gpt-4o-mini" }), { status: 200 }));
      }
      if (url.includes("/projects")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  id: "proj-1",
                  organization_id: "org-1",
                  name: "Portal",
                  slug: "portal-1",
                  description: null,
                  default_framework: "react-ts-vite",
                  status: "active",
                  effective_role: "organization_owner",
                  policy_confirmed: true,
                  created_at: "2026-12-06T00:00:00Z",
                  updated_at: "2026-12-06T00:00:00Z",
                },
              ],
              total: 1,
              limit: 50,
              offset: 0,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.endsWith("/requirements")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "cr-1",
                organization_id: "org-1",
                project_id: "proj-1",
                snapshot_id: "snap-1",
                figma_reference_id: null,
                title: "Collapsible Sidebar",
                description: "Make sidebar collapsible",
                target_component_names: ["Sidebar"],
                acceptance_criteria: [],
                constraints: [],
                structured_spec: {},
                ambiguities: [],
                impact_analysis: {},
                clarification_needed: false,
                base_commit_sha: "abc1234",
                status: "Testing",
                temporal_workflow_id: "eftp-cr-1",
                max_cycles: 3,
                created_at: "2026-12-06T00:00:00Z",
                updated_at: "2026-12-06T00:00:00Z",
              },
            ]),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/requirements/cr-1")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "cr-1",
              organization_id: "org-1",
              project_id: "proj-1",
              snapshot_id: "snap-1",
              figma_reference_id: null,
              title: "Collapsible Sidebar",
              description: "Make sidebar collapsible",
              target_component_names: ["Sidebar"],
              acceptance_criteria: [],
              constraints: [],
              structured_spec: {},
              ambiguities: [],
              impact_analysis: { blast_radius_count: 1, regression_risk: "low" },
              clarification_needed: false,
              base_commit_sha: "abc1234",
              status: "Testing",
              temporal_workflow_id: "eftp-cr-1",
              max_cycles: 3,
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
              plans: [
                {
                  id: "plan-1",
                  change_request_id: "cr-1",
                  cycle_number: 1,
                  plan_json: { steps: [] },
                  policy_validated: true,
                  policy_violations: [],
                  created_at: "2026-12-06T00:00:00Z",
                },
              ],
              cycles: [{ id: "cyc-1", cycle_number: 1, status: "transformed", repair_attempts: 0, summary: "Done" }],
              jobs: [],
              events: [],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/transformations/cr-1/changes")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "fc-1",
                cycle_id: "cyc-1",
                change_request_id: "cr-1",
                file_path: "src/components/Sidebar.tsx",
                change_type: "modified",
                additions: 3,
                deletions: 0,
                diff_object_key: "key-1",
                original_content: "export function Sidebar() { return <aside />; }",
                modified_content: "export function Sidebar() { return <aside data-collapsed={false} />; }",
                policy_status: "allowed",
                created_at: "2026-12-06T00:00:00Z",
              },
            ]),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/tests/cr-1")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "tr-1",
                organization_id: "org-1",
                project_id: "proj-1",
                change_request_id: "cr-1",
                cycle_id: "cyc-1",
                suite_type: "accessibility",
                status: "passed",
                summary_json: { log_excerpt: "0 accessibility issues found." },
                duration_ms: 14,
                created_at: "2026-12-06T00:00:00Z",
                artifacts: [],
              },
            ]),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/comparisons/cr-1")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "vc-1",
                change_request_id: "cr-1",
                cycle_id: "cyc-1",
                viewport: "desktop",
                width: 1440,
                height: 900,
                baseline_object_key: "org-1/base.png",
                modified_object_key: "org-1/mod.png",
                diff_object_key: "org-1/diff.png",
                pixel_diff_ratio: 0.032,
                threshold: 0.05,
                layout_metrics: { capture_mode: "structural_layout_preview" },
                passed: true,
                notes: null,
                created_at: "2026-12-06T00:00:00Z",
              },
            ]),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<App />);

    expect(await screen.findByText("Code Diff Viewer (Monaco)")).toBeInTheDocument();
    expect(await screen.findByText(/src\/components\/Sidebar\.tsx \(\+3\/-0\)/)).toBeInTheDocument();
    expect(screen.getByText(/data-collapsed=\{false\}/)).toBeInTheDocument();
    expect(await screen.findByText("Test Reports")).toBeInTheDocument();
    expect(await screen.findByText("accessibility")).toBeInTheDocument();
    expect(await screen.findByText("Visual Comparison")).toBeInTheDocument();
    expect(await screen.findByText(/1440×900/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Create Pull Request/i })).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("renders PullRequestsPage with SHA-bound human approvals and PR sync", async () => {
    useAuthStore.getState().setSession({
      access_token: "test-access-token",
      refresh_token: "test-refresh-token",
      token_type: "bearer",
      expires_in_seconds: 1800,
      active_organization_id: "org-1",
      user: {
        id: "user-1",
        email: "reviewer@acme.dev",
        full_name: "Staff Reviewer",
        is_active: true,
        created_at: "2026-12-06T00:00:00Z",
      },
      organizations: [{ id: "org-1", name: "Acme", slug: "acme", role: "reviewer" }],
    });
    window.history.pushState({}, "", "/pull-requests");

    const prRecord = {
      id: "pr-1",
      organization_id: "org-1",
      project_id: "proj-1",
      change_request_id: "cr-1",
      repository_id: "repo-1",
      pr_number: 42,
      title: "[EFTP] Modernize Sidebar",
      description: "## [EFTP] Modernize Sidebar\n### 1. Transformation Objective\nMake Sidebar collapsible.",
      branch_name: "eftp/cr-1/cycle-1",
      base_branch: "main",
      base_commit_sha: "aaa1111222233334444",
      head_commit_sha: "bbb5555666677778888",
      url: "https://github.com/acme/demo/pull/42",
      status: "open",
      mergeable_state: "clean",
      changed_files_summary: [
        {
          file_path: "src/components/Sidebar.tsx",
          change_type: "modified",
          additions: 4,
          deletions: 1,
          policy_status: "allowed",
        },
      ],
      test_summary: { total_runs: 7, passed_runs: 7, failed_runs: 0, all_passed: true },
      visual_summary: { total_viewports: 3, passed_viewports: 3, failed_viewports: 0, all_passed: true },
      risk_assessment: "low",
      created_at: "2026-12-06T00:00:00Z",
      updated_at: "2026-12-06T00:00:00Z",
      approvals: [
        {
          id: "appr-old",
          organization_id: "org-1",
          project_id: "proj-1",
          pull_request_id: "pr-1",
          change_request_id: "cr-1",
          reviewer_user_id: "user-1",
          reviewed_commit_sha: "old9999000011112222",
          decision: "approved",
          comment: "Cycle 1 check",
          is_valid: false,
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith("/pull-requests")) {
        return Promise.resolve(new Response(JSON.stringify([prRecord]), { status: 200 }));
      }
      if (url.endsWith("/pull-requests/pr-1")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              ...prRecord,
              file_changes: [
                {
                  id: "fc-1",
                  cycle_id: "cyc-1",
                  file_path: "src/components/Sidebar.tsx",
                  change_type: "modified",
                  additions: 4,
                  deletions: 1,
                  original_content: "export function Sidebar() { return <aside />; }",
                  modified_content: "export function Sidebar() { return <aside data-modernized />; }",
                  policy_status: "allowed",
                },
              ],
              test_runs: [],
              visual_comparisons: [],
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    render(<App />);

    expect(await screen.findByText("Pull Requests & Human Review")).toBeInTheDocument();
    expect(await screen.findByText("SHA-Bound Human Approval Gate")).toBeInTheDocument();
    expect((await screen.findAllByText(/bbb5555666677778888/)).length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText("Invalidated (Stale SHA)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Submit Human Review/i })).toBeEnabled();

    vi.restoreAllMocks();
  });
});
