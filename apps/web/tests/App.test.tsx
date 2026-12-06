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

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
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

    render(<App />);

    expect(await screen.findByText("Organization Overview")).toBeInTheDocument();
    expect(await screen.findByText("2 policy-confirmed")).toBeInTheDocument();
    expect(screen.getByText("Phase 1: Operational")).toBeInTheDocument();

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
});
