import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Shield, Users } from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type {
  AuditLogRead,
  OrganizationMemberRead,
  PaginatedResponse,
  Role,
  SecurityEventRead,
  TeamRead,
} from "@/types/api";

const ALL_ROLES: Role[] = [
  "organization_owner",
  "organization_admin",
  "project_admin",
  "developer",
  "reviewer",
  "viewer",
];

export function GovernancePage() {
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("developer");
  const [teamName, setTeamName] = useState("");
  const [teamDesc, setTeamDesc] = useState("");

  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const membersQuery = useQuery({
    queryKey: ["org-members"],
    queryFn: () => apiRequest<OrganizationMemberRead[]>("/organizations/current/members"),
  });

  const teamsQuery = useQuery({
    queryKey: ["teams"],
    queryFn: () => apiRequest<TeamRead[]>("/teams"),
  });

  const auditQuery = useQuery({
    queryKey: ["audit-logs"],
    queryFn: () => apiRequest<PaginatedResponse<AuditLogRead>>("/audit-logs?limit=25&offset=0"),
  });

  const securityEventsQuery = useQuery({
    queryKey: ["security-events"],
    queryFn: () => apiRequest<PaginatedResponse<SecurityEventRead>>("/security/events?limit=25&offset=0"),
  });

  const addMemberMutation = useMutation({
    mutationFn: () =>
      apiRequest<OrganizationMemberRead>("/organizations/current/members", {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["org-members"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["audit-logs"] });
      setInviteEmail("");
      pushToast({ title: "Member added to organization", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Unable to add member",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const updateRoleMutation = useMutation({
    mutationFn: ({ memberId, role }: { memberId: string; role: Role }) =>
      apiRequest<OrganizationMemberRead>(`/organizations/current/members/${memberId}`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["org-members"] });
      queryClient.invalidateQueries({ queryKey: ["audit-logs"] });
      pushToast({ title: "Role updated", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Role change rejected",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const createTeamMutation = useMutation({
    mutationFn: () =>
      apiRequest<TeamRead>("/teams", {
        method: "POST",
        body: JSON.stringify({ name: teamName, description: teamDesc.trim() || null }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["teams"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["audit-logs"] });
      setTeamName("");
      setTeamDesc("");
      pushToast({ title: "Team created", tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Unable to create team",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const handleAddMember = (e: FormEvent) => {
    e.preventDefault();
    addMemberMutation.mutate();
  };

  const handleCreateTeam = (e: FormEvent) => {
    e.preventDefault();
    createTeamMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">Governance & RBAC</h1>
        <p className="text-sm text-ink-muted">
          Manage organization members, teams, role assignments, and immutable audit trails.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-accent" aria-hidden="true" />
              Organization Members & Roles
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleAddMember} className="flex flex-col gap-2 sm:flex-row">
              <input
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="registered-user@company.com"
                aria-label="Member email"
                className="flex-1 rounded-md border border-border bg-surface px-3 py-2 text-sm"
              />
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value as Role)}
                aria-label="Member role"
                className="rounded-md border border-border bg-surface px-2.5 py-2 text-sm"
              >
                {ALL_ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
              <Button type="submit" disabled={addMemberMutation.isPending}>
                Add Member
              </Button>
            </form>

            {membersQuery.isLoading ? (
              <Skeleton className="h-32" />
            ) : membersQuery.error ? (
              <ErrorState message={membersQuery.error.message} />
            ) : (
              <div className="divide-y divide-border rounded-md border border-border">
                {membersQuery.data?.map((member) => (
                  <div key={member.id} className="flex items-center justify-between gap-2 px-3 py-2.5 text-sm">
                    <div className="min-w-0">
                      <p className="truncate font-medium text-ink">{member.full_name}</p>
                      <p className="truncate text-xs text-ink-muted">{member.email}</p>
                    </div>
                    <select
                      aria-label={`Role for ${member.email}`}
                      value={member.role}
                      onChange={(e) =>
                        updateRoleMutation.mutate({ memberId: member.id, role: e.target.value as Role })
                      }
                      className="rounded-md border border-border bg-surface px-2 py-1 font-mono text-xs"
                    >
                      {ALL_ROLES.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Users className="h-4 w-4 text-accent" aria-hidden="true" />
              Teams
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleCreateTeam} className="space-y-2">
              <div className="flex gap-2">
                <input
                  type="text"
                  required
                  minLength={2}
                  value={teamName}
                  onChange={(e) => setTeamName(e.target.value)}
                  placeholder="Design Systems Squad"
                  aria-label="Team name"
                  className="flex-1 rounded-md border border-border bg-surface px-3 py-2 text-sm"
                />
                <Button type="submit" disabled={createTeamMutation.isPending}>
                  Create Team
                </Button>
              </div>
              <input
                type="text"
                value={teamDesc}
                onChange={(e) => setTeamDesc(e.target.value)}
                placeholder="Optional team scope description"
                aria-label="Team description"
                className="w-full rounded-md border border-border bg-surface px-3 py-1.5 text-xs"
              />
            </form>

            {teamsQuery.isLoading ? (
              <Skeleton className="h-24" />
            ) : teamsQuery.error ? (
              <ErrorState message={teamsQuery.error.message} />
            ) : (
              <div className="divide-y divide-border rounded-md border border-border">
                {teamsQuery.data?.length ? (
                  teamsQuery.data.map((team) => (
                    <div key={team.id} className="flex items-center justify-between px-3 py-2.5 text-sm">
                      <div>
                        <p className="font-medium text-ink">{team.name}</p>
                        {team.description ? <p className="text-xs text-ink-muted">{team.description}</p> : null}
                      </div>
                      <Badge tone="neutral" className="font-mono">
                        {team.member_count} members
                      </Badge>
                    </div>
                  ))
                ) : (
                  <p className="px-3 py-4 text-center text-xs text-ink-muted">No teams created yet.</p>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Frontend-Only Security Violations</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {securityEventsQuery.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-24" />
            </div>
          ) : !securityEventsQuery.data?.items.length ? (
            <p className="px-4 py-6 text-center text-xs text-ink-muted">
              No frontend-only security violations recorded.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-surface-subtle text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Timestamp</th>
                    <th className="px-4 py-2.5 font-medium">Severity</th>
                    <th className="px-4 py-2.5 font-medium">Event</th>
                    <th className="px-4 py-2.5 font-medium">Violated Path</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {securityEventsQuery.data.items.map((ev) => (
                    <tr key={ev.id}>
                      <td className="whitespace-nowrap px-4 py-2 font-mono text-ink-muted">
                        {new Date(ev.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-2">
                        <Badge tone="danger">{ev.severity}</Badge>
                      </td>
                      <td className="px-4 py-2 font-mono text-ink">{ev.event_type}</td>
                      <td className="px-4 py-2 font-mono text-danger">{ev.violated_path || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Audit Logs</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {auditQuery.isLoading ? (
            <div className="p-4">
              <Skeleton className="h-32" />
            </div>
          ) : auditQuery.error ? (
            <div className="p-4">
              <ErrorState message={auditQuery.error.message} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-surface-subtle text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Timestamp</th>
                    <th className="px-4 py-2.5 font-medium">Action</th>
                    <th className="px-4 py-2.5 font-medium">Resource</th>
                    <th className="px-4 py-2.5 font-medium">Request ID</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {auditQuery.data?.items.map((log) => (
                    <tr key={log.id} className="hover:bg-surface-subtle/60">
                      <td className="whitespace-nowrap px-4 py-2.5 font-mono text-ink-muted">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-2.5 font-mono font-medium text-ink">{log.action}</td>
                      <td className="px-4 py-2.5 font-mono text-ink-muted">
                        {log.resource_type}
                        {log.resource_id ? `:${log.resource_id.slice(0, 8)}` : ""}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-ink-muted">{log.request_id || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
