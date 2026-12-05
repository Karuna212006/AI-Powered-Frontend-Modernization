import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ShieldCheck, Trash2, UserPlus } from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { ConfirmDialog, ErrorState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type {
  OrganizationMemberRead,
  ProjectMemberRead,
  ProjectPolicyRead,
  ProjectRead,
  Role,
  TeamRead,
} from "@/types/api";

const ASSIGNABLE_ROLES: Role[] = ["project_admin", "developer", "reviewer", "viewer"];

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const [allowedText, setAllowedText] = useState("");
  const [restrictedText, setRestrictedText] = useState("");
  const [createComponents, setCreateComponents] = useState(true);
  const [modifyComponents, setModifyComponents] = useState(true);
  const [deleteComponents, setDeleteComponents] = useState(false);
  const [maxCycles, setMaxCycles] = useState(3);

  const [principalType, setPrincipalType] = useState<"user" | "team">("user");
  const [selectedPrincipalId, setSelectedPrincipalId] = useState("");
  const [selectedRole, setSelectedRole] = useState<Role>("developer");
  const [memberToRemove, setMemberToRemove] = useState<ProjectMemberRead | null>(null);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => apiRequest<ProjectRead>(`/projects/${projectId}`),
    enabled: Boolean(projectId),
  });

  const policyQuery = useQuery({
    queryKey: ["project-policy", projectId],
    queryFn: () => apiRequest<ProjectPolicyRead>(`/projects/${projectId}/policy`),
    enabled: Boolean(projectId),
  });

  const membersQuery = useQuery({
    queryKey: ["project-members", projectId],
    queryFn: () => apiRequest<ProjectMemberRead[]>(`/projects/${projectId}/members`),
    enabled: Boolean(projectId),
  });

  const orgMembersQuery = useQuery({
    queryKey: ["org-members"],
    queryFn: () => apiRequest<OrganizationMemberRead[]>("/organizations/current/members"),
  });

  const teamsQuery = useQuery({
    queryKey: ["teams"],
    queryFn: () => apiRequest<TeamRead[]>("/teams"),
  });

  useEffect(() => {
    if (!policyQuery.data) return;
    setAllowedText(policyQuery.data.allowed_paths.join("\n"));
    setRestrictedText(policyQuery.data.restricted_paths.join("\n"));
    setCreateComponents(policyQuery.data.permissions.create_components);
    setModifyComponents(policyQuery.data.permissions.modify_components);
    setDeleteComponents(policyQuery.data.permissions.delete_components);
    setMaxCycles(policyQuery.data.delivery.max_transformation_cycles);
  }, [policyQuery.data]);

  const updatePolicyMutation = useMutation({
    mutationFn: () =>
      apiRequest<ProjectPolicyRead>(`/projects/${projectId}/policy`, {
        method: "PUT",
        body: JSON.stringify({
          allowed_paths: allowedText
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean),
          restricted_paths: restrictedText
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean),
          permissions: {
            create_components: createComponents,
            modify_components: modifyComponents,
            delete_components: deleteComponents,
            modify_backend: false,
            modify_infrastructure: false,
          },
          delivery: {
            automatic_pr_creation: true,
            automatic_merge: false,
            human_approval_required: true,
            max_transformation_cycles: maxCycles,
          },
          confirm_policy: true,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project-policy", projectId] });
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      pushToast({ title: "Frontend-only policy saved and confirmed", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Policy update rejected",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const addMemberMutation = useMutation({
    mutationFn: () =>
      apiRequest<ProjectMemberRead>(`/projects/${projectId}/members`, {
        method: "POST",
        body: JSON.stringify({
          user_id: principalType === "user" ? selectedPrincipalId : null,
          team_id: principalType === "team" ? selectedPrincipalId : null,
          role: selectedRole,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project-members", projectId] });
      setSelectedPrincipalId("");
      pushToast({ title: "Project access granted", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Could not add member",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const removeMemberMutation = useMutation({
    mutationFn: (memberId: string) =>
      apiRequest<void>(`/projects/${projectId}/members/${memberId}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project-members", projectId] });
      setMemberToRemove(null);
      pushToast({ title: "Project access removed", tone: "info" });
    },
    onError: (err) => {
      pushToast({
        title: "Could not remove member",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  if (projectQuery.isLoading || policyQuery.isLoading) {
    return <Skeleton className="h-64 w-full" />;
  }

  if (projectQuery.error || !projectQuery.data) {
    return (
      <ErrorState
        message={projectQuery.error instanceof Error ? projectQuery.error.message : "Project not found"}
        onRetry={() => projectQuery.refetch()}
      />
    );
  }

  const project = projectQuery.data;

  const handleSavePolicy = (e: FormEvent) => {
    e.preventDefault();
    updatePolicyMutation.mutate();
  };

  const handleAddMember = (e: FormEvent) => {
    e.preventDefault();
    if (!selectedPrincipalId) return;
    addMemberMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/projects" className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Projects
          </Link>
          <div className="mt-1 flex items-center gap-3">
            <h1 className="text-xl font-semibold tracking-tight text-ink">{project.name}</h1>
            <Badge tone="neutral" className="font-mono">
              {project.default_framework}
            </Badge>
            <Badge tone={project.policy_confirmed ? "success" : "warning"}>
              {project.policy_confirmed ? "Policy Confirmed" : "Confirmation Required"}
            </Badge>
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-accent" aria-hidden="true" />
              Frontend-Only Security Policy
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSavePolicy} className="space-y-4">
              <div>
                <label htmlFor="allowed-paths" className="block text-sm font-medium text-ink">
                  Allowed Frontend Paths (one glob per line)
                </label>
                <textarea
                  id="allowed-paths"
                  rows={5}
                  required
                  value={allowedText}
                  onChange={(e) => setAllowedText(e.target.value)}
                  className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 font-mono text-xs focus:border-accent focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="restricted-paths" className="block text-sm font-medium text-ink">
                  Restricted Paths (always blocked)
                </label>
                <textarea
                  id="restricted-paths"
                  rows={4}
                  required
                  value={restrictedText}
                  onChange={(e) => setRestrictedText(e.target.value)}
                  className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 font-mono text-xs focus:border-accent focus:outline-none"
                />
              </div>

              <div className="grid gap-2 sm:grid-cols-2">
                <label className="flex items-center gap-2 text-sm text-ink">
                  <input
                    type="checkbox"
                    checked={createComponents}
                    onChange={(e) => setCreateComponents(e.target.checked)}
                  />
                  Allow creating components
                </label>
                <label className="flex items-center gap-2 text-sm text-ink">
                  <input
                    type="checkbox"
                    checked={modifyComponents}
                    onChange={(e) => setModifyComponents(e.target.checked)}
                  />
                  Allow modifying components
                </label>
                <label className="flex items-center gap-2 text-sm text-ink">
                  <input
                    type="checkbox"
                    checked={deleteComponents}
                    onChange={(e) => setDeleteComponents(e.target.checked)}
                  />
                  Allow deleting components
                </label>
                <div className="flex items-center gap-2 text-sm text-ink">
                  <label htmlFor="max-cycles">Max cycles:</label>
                  <input
                    id="max-cycles"
                    type="number"
                    min={1}
                    max={5}
                    value={maxCycles}
                    onChange={(e) => setMaxCycles(Number(e.target.value))}
                    className="w-16 rounded-md border border-border px-2 py-1 text-sm"
                  />
                </div>
              </div>

              <div className="rounded-md border border-border bg-surface-subtle px-3 py-2 text-xs text-ink-muted">
                Non-negotiable invariants enforced server-side: <code className="font-mono">modify_backend=false</code>,{" "}
                <code className="font-mono">modify_infrastructure=false</code>,{" "}
                <code className="font-mono">automatic_merge=false</code>,{" "}
                <code className="font-mono">human_approval_required=true</code>.
              </div>

              <Button type="submit" disabled={updatePolicyMutation.isPending}>
                {updatePolicyMutation.isPending ? "Saving..." : "Save & Confirm Policy"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <UserPlus className="h-4 w-4 text-accent" aria-hidden="true" />
              Project Members & Teams
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleAddMember} className="grid gap-2 sm:grid-cols-4">
              <select
                aria-label="Principal type"
                value={principalType}
                onChange={(e) => {
                  setPrincipalType(e.target.value as "user" | "team");
                  setSelectedPrincipalId("");
                }}
                className="rounded-md border border-border bg-surface px-2.5 py-2 text-sm"
              >
                <option value="user">User</option>
                <option value="team">Team</option>
              </select>

              <select
                aria-label="Select user or team"
                value={selectedPrincipalId}
                onChange={(e) => setSelectedPrincipalId(e.target.value)}
                required
                className="rounded-md border border-border bg-surface px-2.5 py-2 text-sm sm:col-span-2"
              >
                <option value="">Select {principalType}...</option>
                {principalType === "user"
                  ? orgMembersQuery.data?.map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.full_name} ({m.email})
                      </option>
                    ))
                  : teamsQuery.data?.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
              </select>

              <select
                aria-label="Project role"
                value={selectedRole}
                onChange={(e) => setSelectedRole(e.target.value as Role)}
                className="rounded-md border border-border bg-surface px-2.5 py-2 text-sm"
              >
                {ASSIGNABLE_ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>

              <Button type="submit" size="sm" className="sm:col-span-4" disabled={addMemberMutation.isPending}>
                Assign to Project
              </Button>
            </form>

            <div className="divide-y divide-border rounded-md border border-border">
              {membersQuery.data?.length ? (
                membersQuery.data.map((pm) => (
                  <div key={pm.id} className="flex items-center justify-between px-3 py-2.5 text-sm">
                    <div>
                      <p className="font-medium text-ink">{pm.principal_name}</p>
                      {pm.principal_email ? (
                        <p className="text-xs text-ink-muted">{pm.principal_email}</p>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge tone="neutral" className="font-mono">
                        {pm.role}
                      </Badge>
                      <button
                        type="button"
                        onClick={() => setMemberToRemove(pm)}
                        aria-label={`Remove ${pm.principal_name}`}
                        className="rounded p-1 text-ink-muted hover:bg-surface-subtle hover:text-danger"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                ))
              ) : (
                <p className="px-3 py-4 text-center text-xs text-ink-muted">No explicit project members assigned.</p>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={Boolean(memberToRemove)}
        title="Remove project access?"
        message={`Remove ${memberToRemove?.principal_name ?? ""} from this project?`}
        confirmLabel="Remove"
        onConfirm={() => {
          if (memberToRemove) removeMemberMutation.mutate(memberToRemove.id);
        }}
        onClose={() => setMemberToRemove(null)}
        isPending={removeMemberMutation.isPending}
      />
    </div>
  );
}
