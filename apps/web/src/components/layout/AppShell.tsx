import { useState, type FormEvent } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  ChevronLeft,
  ChevronRight,
  FolderGit2,
  FolderKanban,
  GitPullRequest,
  LayoutDashboard,
  Layers,
  LogOut,
  Menu,
  Palette,
  Plus,
  ShieldCheck,
  Wand2,
} from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ModalDialog } from "@/components/ui/Dialog";
import { useToastStore } from "@/components/ui/Toast";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/authStore";
import type { AuthTokenResponse, OrganizationSummary } from "@/types/api";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  phaseBadge?: string;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/governance", label: "Governance", icon: ShieldCheck },
  { to: "/repositories", label: "Repositories", icon: FolderGit2, phaseBadge: "Ph 2" },
  { to: "/components", label: "Components", icon: Layers, phaseBadge: "Ph 3" },
  { to: "/figma", label: "Figma", icon: Palette, phaseBadge: "Ph 4" },
  { to: "/transformations", label: "Transformations", icon: Wand2, phaseBadge: "Ph 5–6" },
  { to: "/pull-requests", label: "Pull Requests", icon: GitPullRequest, phaseBadge: "Ph 8" },
];

export function AppShell() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [newOrgOpen, setNewOrgOpen] = useState(false);
  const [newOrgName, setNewOrgName] = useState("");

  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);
  const { user, organizations, activeOrganizationId, setSession, clearSession } = useAuthStore();

  const activeOrg = organizations.find((o) => o.id === activeOrganizationId) ?? organizations[0];

  const switchOrgMutation = useMutation({
    mutationFn: (organizationId: string) =>
      apiRequest<AuthTokenResponse>("/auth/switch-organization", {
        method: "POST",
        body: JSON.stringify({ organization_id: organizationId }),
      }),
    onSuccess: (data) => {
      setSession(data);
      queryClient.invalidateQueries();
      pushToast({ title: "Organization switched", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Unable to switch organization",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const createOrgMutation = useMutation({
    mutationFn: async (name: string) => {
      const created = await apiRequest<{ id: string }>("/organizations", {
        method: "POST",
        body: JSON.stringify({ name }),
      });
      return apiRequest<AuthTokenResponse>("/auth/switch-organization", {
        method: "POST",
        body: JSON.stringify({ organization_id: created.id }),
      });
    },
    onSuccess: (data) => {
      setSession(data);
      setNewOrgName("");
      setNewOrgOpen(false);
      queryClient.invalidateQueries();
      pushToast({ title: "Organization created", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Failed to create organization",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const handleLogout = async () => {
    try {
      await apiRequest<void>("/auth/logout", { method: "POST" });
    } catch {
      // Clear local session regardless of server revocation status
    } finally {
      clearSession();
      queryClient.clear();
      navigate("/auth", { replace: true });
    }
  };

  const handleCreateOrg = (e: FormEvent) => {
    e.preventDefault();
    if (!newOrgName.trim()) return;
    createOrgMutation.mutate(newOrgName.trim());
  };

  const renderNavLinks = (isMobile = false) => (
    <nav aria-label="Primary navigation" className="flex flex-1 flex-col gap-1 px-2 py-3">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        return (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            onClick={() => {
              if (isMobile) setMobileNavOpen(false);
            }}
            className={({ isActive }) =>
              cn(
                "flex items-center justify-between rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-blue-50 text-accent"
                  : "text-ink-muted hover:bg-surface-subtle hover:text-ink",
              )
            }
          >
            <span className="flex items-center gap-2.5 truncate">
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              {!collapsed || isMobile ? <span className="truncate">{item.label}</span> : null}
            </span>
            {(!collapsed || isMobile) && item.phaseBadge ? (
              <Badge tone="neutral" className="ml-2 font-mono text-[10px]">
                {item.phaseBadge}
              </Badge>
            ) : null}
          </NavLink>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      {/* Desktop collapsible sidebar */}
      <aside
        className={cn(
          "hidden border-r border-border bg-surface transition-[width] duration-150 md:flex md:flex-col",
          collapsed ? "w-16" : "w-64",
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-3">
          {!collapsed ? (
            <div className="flex items-center gap-2 truncate">
              <Activity className="h-5 w-5 text-accent" aria-hidden="true" />
              <span className="truncate text-sm font-semibold tracking-tight">EFTP Control Plane</span>
            </div>
          ) : (
            <Activity className="mx-auto h-5 w-5 text-accent" aria-hidden="true" />
          )}
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!collapsed}
            className="rounded-md p-1 text-ink-muted hover:bg-surface-subtle hover:text-ink"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {renderNavLinks(false)}

        <div className="border-t border-border p-3">
          {!collapsed ? (
            <div className="space-y-2">
              <p className="truncate text-xs font-medium text-ink">{user?.full_name}</p>
              <p className="truncate text-xs text-ink-muted">{user?.email}</p>
              <Button variant="secondary" size="sm" className="w-full" onClick={handleLogout}>
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                Sign out
              </Button>
            </div>
          ) : (
            <button
              type="button"
              onClick={handleLogout}
              aria-label="Sign out"
              className="mx-auto flex rounded-md p-1.5 text-ink-muted hover:bg-surface-subtle hover:text-ink"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </aside>

      {/* Main workspace column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-border bg-surface px-4 md:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
              aria-expanded={mobileNavOpen}
              className="rounded-md border border-border p-1.5 text-ink-muted hover:bg-surface-subtle md:hidden"
            >
              <Menu className="h-4 w-4" aria-hidden="true" />
            </button>
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-ink-muted" aria-hidden="true" />
              <label htmlFor="org-switcher" className="sr-only">
                Active Organization
              </label>
              <select
                id="org-switcher"
                value={activeOrg?.id ?? ""}
                onChange={(e) => {
                  if (e.target.value) switchOrgMutation.mutate(e.target.value);
                }}
                disabled={switchOrgMutation.isPending}
                className="h-8 rounded-md border border-border bg-surface px-2.5 text-sm font-medium text-ink focus:border-accent focus:outline-none"
              >
                {organizations.map((org: OrganizationSummary) => (
                  <option key={org.id} value={org.id}>
                    {org.name} ({org.role})
                  </option>
                ))}
              </select>
              <Button variant="ghost" size="sm" onClick={() => setNewOrgOpen(true)}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">New Org</span>
              </Button>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Badge tone="accent" className="font-mono">
              Phase 1 Active
            </Badge>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>

      {/* Mobile navigation modal drawer */}
      <ModalDialog
        open={mobileNavOpen}
        onClose={() => setMobileNavOpen(false)}
        title="Navigation"
      >
        {renderNavLinks(true)}
        <div className="mt-4 border-t border-border pt-4">
          <p className="text-xs font-medium text-ink">{user?.full_name}</p>
          <p className="mb-3 text-xs text-ink-muted">{user?.email}</p>
          <Button variant="secondary" size="sm" className="w-full" onClick={handleLogout}>
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            Sign out
          </Button>
        </div>
      </ModalDialog>

      {/* Create organization dialog */}
      <ModalDialog
        open={newOrgOpen}
        onClose={() => setNewOrgOpen(false)}
        title="Create Organization"
        description="Organizations isolate teams, projects, policies, and audit logs."
      >
        <form onSubmit={handleCreateOrg} className="space-y-4">
          <div>
            <label htmlFor="new-org-name" className="block text-sm font-medium text-ink">
              Organization Name
            </label>
            <span id="new-org-hint" className="mt-0.5 block text-xs text-ink-muted">
              Minimum 2 characters.
            </span>
            <input
              id="new-org-name"
              type="text"
              required
              minLength={2}
              autoFocus
              aria-describedby="new-org-hint"
              value={newOrgName}
              onChange={(e) => setNewOrgName(e.target.value)}
              placeholder="Acme Platform Engineering"
              className="mt-1.5 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setNewOrgOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createOrgMutation.isPending}>
              {createOrgMutation.isPending ? "Creating..." : "Create Organization"}
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
