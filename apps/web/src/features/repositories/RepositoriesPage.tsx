import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  FileCode2,
  FolderGit2,
  GitBranch,
  GitCommitHorizontal,
  Link2,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { ConfirmDialog, EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type {
  BranchRead,
  CommitRead,
  FileContentResponse,
  GitHubRemoteRepositoryRead,
  GitHubStatusResponse,
  IntegrationConnectionRead,
  PaginatedResponse,
  ProjectRead,
  RepositoryFileRead,
  RepositoryRead,
  RepositorySnapshotRead,
} from "@/types/api";

export function RepositoriesPage() {
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const [installationIdInput, setInstallationIdInput] = useState("");
  const [selectedConnectionId, setSelectedConnectionId] = useState("");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const [selectedBranch, setSelectedBranch] = useState("");
  const [fileSearch, setFileSearch] = useState("");
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [connToDelete, setConnToDelete] = useState<IntegrationConnectionRead | null>(null);

  const statusQuery = useQuery({
    queryKey: ["github-status"],
    queryFn: () => apiRequest<GitHubStatusResponse>("/integrations/github/status"),
  });

  const connectionsQuery = useQuery({
    queryKey: ["github-connections"],
    queryFn: () => apiRequest<IntegrationConnectionRead[]>("/integrations/github/connections"),
  });

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiRequest<PaginatedResponse<ProjectRead>>("/projects?limit=50&offset=0"),
  });

  const repositoriesQuery = useQuery({
    queryKey: ["repositories"],
    queryFn: () => apiRequest<RepositoryRead[]>("/repositories"),
  });

  const activeConnectionId = selectedConnectionId || connectionsQuery.data?.[0]?.id || "";
  const activeRepo =
    repositoriesQuery.data?.find((r) => r.id === selectedRepoId) ?? repositoriesQuery.data?.[0] ?? null;

  const remoteReposQuery = useQuery({
    queryKey: ["github-remote-repos", activeConnectionId],
    queryFn: () =>
      apiRequest<GitHubRemoteRepositoryRead[]>(`/integrations/github/connections/${activeConnectionId}/repositories`),
    enabled: Boolean(activeConnectionId && statusQuery.data?.configured),
  });

  const branchesQuery = useQuery({
    queryKey: ["repo-branches", activeRepo?.id],
    queryFn: () => apiRequest<BranchRead[]>(`/repositories/${activeRepo!.id}/branches`),
    enabled: Boolean(activeRepo && statusQuery.data?.configured),
  });

  const commitsQuery = useQuery({
    queryKey: ["repo-commits", activeRepo?.id, selectedBranch || activeRepo?.default_branch],
    queryFn: () =>
      apiRequest<CommitRead[]>(
        `/repositories/${activeRepo!.id}/commits?branch=${encodeURIComponent(selectedBranch || activeRepo!.default_branch)}`,
      ),
    enabled: Boolean(activeRepo && statusQuery.data?.configured),
  });

  const snapshotsQuery = useQuery({
    queryKey: ["repo-snapshots", activeRepo?.id],
    queryFn: () => apiRequest<RepositorySnapshotRead[]>(`/repositories/${activeRepo!.id}/snapshots`),
    enabled: Boolean(activeRepo),
  });

  const latestSnapshot = snapshotsQuery.data?.[0] ?? activeRepo?.latest_snapshot ?? null;

  const filesQuery = useQuery({
    queryKey: ["snapshot-files", latestSnapshot?.id, fileSearch],
    queryFn: () =>
      apiRequest<PaginatedResponse<RepositoryFileRead>>(
        `/repositories/snapshots/${latestSnapshot!.id}/files?limit=200&search=${encodeURIComponent(fileSearch)}`,
      ),
    enabled: Boolean(latestSnapshot?.id),
  });

  const fileContentQuery = useQuery({
    queryKey: ["snapshot-file-content", latestSnapshot?.id, selectedFilePath],
    queryFn: () =>
      apiRequest<FileContentResponse>(
        `/repositories/snapshots/${latestSnapshot!.id}/file-content?path=${encodeURIComponent(selectedFilePath!)}`,
      ),
    enabled: Boolean(latestSnapshot?.id && selectedFilePath),
  });

  const connectInstallationMutation = useMutation({
    mutationFn: () =>
      apiRequest<IntegrationConnectionRead>("/integrations/github/connections", {
        method: "POST",
        body: JSON.stringify({ installation_id: Number(installationIdInput) }),
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["github-connections"] });
      setInstallationIdInput("");
      setSelectedConnectionId(created.id);
      pushToast({ title: `Connected GitHub installation (${created.account_login})`, tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Failed to connect GitHub installation",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const disconnectMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest<void>(`/integrations/github/connections/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["github-connections"] });
      setConnToDelete(null);
      pushToast({ title: "GitHub installation disconnected", tone: "info" });
    },
    onError: (err) => {
      pushToast({
        title: "Failed to disconnect installation",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const linkRepoMutation = useMutation({
    mutationFn: (repo: GitHubRemoteRepositoryRead) =>
      apiRequest<RepositoryRead>("/repositories", {
        method: "POST",
        body: JSON.stringify({
          project_id: selectedProjectId || projectsQuery.data?.items[0]?.id,
          integration_connection_id: activeConnectionId,
          owner: repo.owner,
          name: repo.name,
        }),
      }),
    onSuccess: (linked) => {
      queryClient.invalidateQueries({ queryKey: ["repositories"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      setSelectedRepoId(linked.id);
      pushToast({ title: `Linked ${linked.full_name}`, tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Could not link repository",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const snapshotMutation = useMutation({
    mutationFn: (repo: RepositoryRead) =>
      apiRequest<RepositorySnapshotRead>(`/repositories/${repo.id}/snapshots`, {
        method: "POST",
        body: JSON.stringify({ branch: selectedBranch || repo.default_branch }),
      }),
    onSuccess: (snap) => {
      queryClient.invalidateQueries({ queryKey: ["repo-snapshots", activeRepo?.id] });
      queryClient.invalidateQueries({ queryKey: ["repositories"] });
      setSelectedFilePath(null);
      pushToast({
        title: `Snapshot created (${snap.commit_sha.slice(0, 7)})`,
        description: `Extracted ${snap.file_count} source files into isolated workspace.`,
        tone: "success",
      });
    },
    onError: (err) => {
      pushToast({
        title: "Snapshot clone failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const handleConnectInstallation = (e: FormEvent) => {
    e.preventDefault();
    if (!installationIdInput.trim()) return;
    connectInstallationMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">Repository Management</h1>
        <p className="text-sm text-ink-muted">
          Connect enterprise GitHub App installations, link repositories to projects, and clone isolated snapshots.
        </p>
      </div>

      {/* GitHub App Configuration Banner */}
      {statusQuery.data && !statusQuery.data.configured ? (
        <div
          role="status"
          className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-amber-950"
        >
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
          <div className="text-sm">
            <p className="font-semibold">GitHub App credentials are not configured on this server</p>
            <p className="mt-1 text-xs text-amber-900">
              Set <code className="font-mono">GITHUB_APP_ID</code> and{" "}
              <code className="font-mono">GITHUB_APP_PRIVATE_KEY_PATH</code> (or{" "}
              <code className="font-mono">GITHUB_APP_PRIVATE_KEY</code>) in your backend{" "}
              <code className="font-mono">.env</code> to verify live installations and clone private repositories.
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* GitHub App Connections */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              <span className="flex items-center gap-2">
                <Link2 className="h-4 w-4 text-accent" aria-hidden="true" />
                GitHub App Installations
              </span>
              {statusQuery.data ? (
                <Badge tone={statusQuery.data.configured ? "success" : "warning"} className="font-mono">
                  {statusQuery.data.configured ? "App Configured" : "Credentials Pending"}
                </Badge>
              ) : null}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleConnectInstallation} className="flex gap-2">
              <input
                type="number"
                min={1}
                required
                value={installationIdInput}
                onChange={(e) => setInstallationIdInput(e.target.value)}
                placeholder="GitHub App Installation ID (e.g. 54321098)"
                aria-label="GitHub App Installation ID"
                className="flex-1 rounded-md border border-border bg-surface px-3 py-2 font-mono text-sm"
              />
              <Button
                type="submit"
                disabled={connectInstallationMutation.isPending || !statusQuery.data?.configured}
              >
                Connect
              </Button>
            </form>

            {connectionsQuery.isLoading ? (
              <Skeleton className="h-24" />
            ) : connectionsQuery.data?.length ? (
              <div className="divide-y divide-border rounded-md border border-border">
                {connectionsQuery.data.map((conn) => (
                  <div key={conn.id} className="flex items-center justify-between px-3 py-2.5 text-sm">
                    <button
                      type="button"
                      onClick={() => setSelectedConnectionId(conn.id)}
                      className="text-left"
                    >
                      <p className="font-medium text-ink">{conn.account_login}</p>
                      <p className="font-mono text-xs text-ink-muted">
                        Installation #{conn.installation_id} · {conn.account_type}
                      </p>
                    </button>
                    <div className="flex items-center gap-2">
                      <Badge tone={conn.status === "active" ? "success" : "warning"}>{conn.status}</Badge>
                      <button
                        type="button"
                        onClick={() => setConnToDelete(conn)}
                        aria-label={`Disconnect ${conn.account_login}`}
                        className="rounded p-1 text-ink-muted hover:bg-surface-subtle hover:text-danger"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-ink-muted">No GitHub App installations connected to this organization.</p>
            )}
          </CardContent>
        </Card>

        {/* Link Accessible Remote Repository to Project */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <FolderGit2 className="h-4 w-4 text-accent" aria-hidden="true" />
              Link Repository to Project
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <label htmlFor="link-project-select" className="block text-xs font-medium text-ink-muted">
                Target Project
              </label>
              <select
                id="link-project-select"
                value={selectedProjectId || projectsQuery.data?.items[0]?.id || ""}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
              >
                {projectsQuery.data?.items.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.slug})
                  </option>
                ))}
              </select>
            </div>

            {!activeConnectionId ? (
              <p className="text-xs text-ink-muted">Connect a GitHub App installation first to browse repositories.</p>
            ) : remoteReposQuery.isLoading ? (
              <Skeleton className="h-28" />
            ) : remoteReposQuery.error ? (
              <ErrorState message={remoteReposQuery.error.message} />
            ) : remoteReposQuery.data?.length ? (
              <div className="max-h-52 divide-y divide-border overflow-y-auto rounded-md border border-border">
                {remoteReposQuery.data.map((repo) => (
                  <div key={repo.github_repo_id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                    <div className="min-w-0">
                      <p className="truncate font-mono text-xs font-semibold text-ink">{repo.full_name}</p>
                      <p className="truncate text-xs text-ink-muted">
                        Default: {repo.default_branch} · {repo.is_private ? "Private" : "Public"}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={linkRepoMutation.isPending || !projectsQuery.data?.items.length}
                      onClick={() => linkRepoMutation.mutate(repo)}
                    >
                      Link
                    </Button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-ink-muted">No repositories visible to this installation.</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Connected Repositories & Snapshot Workspace Inspector */}
      <Card>
        <CardHeader>
          <CardTitle>Connected Repositories & Isolated Snapshots</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {repositoriesQuery.isLoading ? (
            <Skeleton className="h-32" />
          ) : !repositoriesQuery.data?.length ? (
            <EmptyState
              title="No connected repositories yet"
              description="Link a repository from a connected GitHub App installation above to inspect branches, commits, and isolated workspace snapshots."
            />
          ) : (
            <div className="grid gap-6 lg:grid-cols-3">
              {/* Repository Selector List */}
              <div className="space-y-2">
                {repositoriesQuery.data.map((repo) => {
                  const selected = repo.id === activeRepo?.id;
                  return (
                    <button
                      key={repo.id}
                      type="button"
                      onClick={() => {
                        setSelectedRepoId(repo.id);
                        setSelectedBranch(repo.default_branch);
                        setSelectedFilePath(null);
                      }}
                      className={`w-full rounded-md border p-3 text-left transition-colors ${
                        selected
                          ? "border-accent bg-blue-50/60"
                          : "border-border bg-surface hover:bg-surface-subtle"
                      }`}
                    >
                      <p className="font-mono text-xs font-semibold text-ink">{repo.full_name}</p>
                      <p className="mt-1 text-xs text-ink-muted">
                        Branch: <code className="font-mono">{repo.default_branch}</code>
                      </p>
                      {repo.latest_snapshot ? (
                        <p className="mt-1 font-mono text-[11px] text-ink-muted">
                          Snapshot {repo.latest_snapshot.commit_sha.slice(0, 7)} ({repo.latest_snapshot.file_count}{" "}
                          files)
                        </p>
                      ) : null}
                    </button>
                  );
                })}
              </div>

              {/* Branches, Commits, Snapshot Action & File Explorer */}
              {activeRepo ? (
                <div className="space-y-4 lg:col-span-2">
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-surface-subtle px-4 py-3">
                    <div className="flex items-center gap-2">
                      <GitBranch className="h-4 w-4 text-ink-muted" aria-hidden="true" />
                      <select
                        aria-label="Target branch"
                        value={selectedBranch || activeRepo.default_branch}
                        onChange={(e) => setSelectedBranch(e.target.value)}
                        className="rounded-md border border-border bg-surface px-2.5 py-1.5 font-mono text-xs"
                      >
                        {branchesQuery.data?.length ? (
                          branchesQuery.data.map((b) => (
                            <option key={b.name} value={b.name}>
                              {b.name}
                            </option>
                          ))
                        ) : (
                          <option value={activeRepo.default_branch}>{activeRepo.default_branch}</option>
                        )}
                      </select>
                    </div>
                    <Button
                      size="sm"
                      disabled={snapshotMutation.isPending}
                      onClick={() => snapshotMutation.mutate(activeRepo)}
                    >
                      <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                      {snapshotMutation.isPending ? "Cloning..." : "Clone & Scan Snapshot"}
                    </Button>
                  </div>

                  {commitsQuery.data?.length ? (
                    <div className="rounded-md border border-border">
                      <div className="border-b border-border bg-surface-subtle px-3 py-2 text-xs font-medium text-ink-muted">
                        Recent Commits
                      </div>
                      <div className="max-h-36 divide-y divide-border overflow-y-auto">
                        {commitsQuery.data.slice(0, 5).map((c) => (
                          <div key={c.sha} className="flex items-center justify-between gap-3 px-3 py-2 text-xs">
                            <span className="flex items-center gap-2 truncate text-ink">
                              <GitCommitHorizontal className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
                              <span className="truncate">{c.message}</span>
                            </span>
                            <code className="shrink-0 font-mono text-ink-muted">{c.sha.slice(0, 7)}</code>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {latestSnapshot ? (
                    <div className="grid gap-4 md:grid-cols-2">
                      <div className="rounded-md border border-border">
                        <div className="border-b border-border bg-surface-subtle p-2">
                          <input
                            type="search"
                            value={fileSearch}
                            onChange={(e) => setFileSearch(e.target.value)}
                            placeholder="Filter extracted files..."
                            aria-label="Filter extracted files"
                            className="w-full rounded border border-border bg-surface px-2.5 py-1 text-xs"
                          />
                        </div>
                        <div className="max-h-72 divide-y divide-border overflow-y-auto">
                          {filesQuery.data?.items.map((f) => (
                            <button
                              key={f.id}
                              type="button"
                              onClick={() => setSelectedFilePath(f.file_path)}
                              className={`flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-xs ${
                                selectedFilePath === f.file_path
                                  ? "bg-blue-50 text-accent"
                                  : "text-ink hover:bg-surface-subtle"
                              }`}
                            >
                              <span className="flex items-center gap-1.5 truncate font-mono">
                                <FileCode2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                                <span className="truncate">{f.file_path}</span>
                              </span>
                              <span className="shrink-0 text-[11px] text-ink-muted">{f.language || "-"}</span>
                            </button>
                          ))}
                        </div>
                      </div>

                      <div className="rounded-md border border-border bg-slate-950 p-3 text-slate-100">
                        <p className="mb-2 border-b border-slate-800 pb-1.5 font-mono text-xs text-slate-300">
                          {selectedFilePath || "Select a file from the snapshot tree"}
                        </p>
                        <pre className="max-h-64 overflow-auto font-mono text-xs leading-relaxed">
                          {fileContentQuery.isLoading
                            ? "Loading file..."
                            : fileContentQuery.data?.content || "// Source preview appears here"}
                        </pre>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-ink-muted">
                      No isolated snapshot cloned yet. Click "Clone & Scan Snapshot" to extract source files.
                    </p>
                  )}
                </div>
              ) : null}
            </div>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={Boolean(connToDelete)}
        title="Disconnect GitHub App installation?"
        message={`Disconnect ${connToDelete?.account_login ?? ""}? Linked repositories will no longer sync.`}
        confirmLabel="Disconnect"
        onConfirm={() => {
          if (connToDelete) disconnectMutation.mutate(connToDelete.id);
        }}
        onClose={() => setConnToDelete(null)}
        isPending={disconnectMutation.isPending}
      />
    </div>
  );
}
