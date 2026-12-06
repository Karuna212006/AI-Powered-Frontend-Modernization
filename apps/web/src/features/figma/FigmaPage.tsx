import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Link2, Palette, Search, Trash2 } from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type {
  FigmaConnectionRead,
  FigmaDesignReferenceRead,
  FigmaFileInspectResponse,
  PaginatedResponse,
  ProjectRead,
} from "@/types/api";

export function FigmaPage() {
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const [accessToken, setAccessToken] = useState("");
  const [accountName, setAccountName] = useState("");
  const [selectedConnId, setSelectedConnId] = useState("");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [fileKey, setFileKey] = useState("");
  const [inspectedFile, setInspectedFile] = useState<FigmaFileInspectResponse | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState("");
  const [activeRefId, setActiveRefId] = useState<string | null>(null);

  const connectionsQuery = useQuery({
    queryKey: ["figma-connections"],
    queryFn: () => apiRequest<FigmaConnectionRead[]>("/figma/connections"),
  });

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiRequest<PaginatedResponse<ProjectRead>>("/projects?limit=50&offset=0"),
  });

  const refsQuery = useQuery({
    queryKey: ["figma-references"],
    queryFn: () => apiRequest<FigmaDesignReferenceRead[]>("/figma/references"),
  });

  const activeConnId = selectedConnId || connectionsQuery.data?.[0]?.id || "";
  const activeProjectId = selectedProjectId || projectsQuery.data?.items[0]?.id || "";
  const activeRef = refsQuery.data?.find((r) => r.id === activeRefId) ?? refsQuery.data?.[0] ?? null;

  const connectMutation = useMutation({
    mutationFn: () =>
      apiRequest<FigmaConnectionRead>("/figma/connections", {
        method: "POST",
        body: JSON.stringify({
          access_token: accessToken,
          account_name: accountName.trim() || null,
        }),
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["figma-connections"] });
      setAccessToken("");
      setAccountName("");
      setSelectedConnId(created.id);
      pushToast({ title: `Connected Figma (${created.account_name})`, tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Figma connection failed",
        description: err instanceof ApiError ? err.message : "Invalid Figma token",
        tone: "error",
      });
    },
  });

  const disconnectMutation = useMutation({
    mutationFn: (id: string) => apiRequest<void>(`/figma/connections/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["figma-connections"] });
      pushToast({ title: "Figma connection removed", tone: "info" });
    },
  });

  const inspectFileMutation = useMutation({
    mutationFn: () =>
      apiRequest<FigmaFileInspectResponse>(`/figma/connections/${activeConnId}/files/${encodeURIComponent(fileKey.trim())}`),
    onSuccess: (data) => {
      setInspectedFile(data);
      setSelectedNodeId(data.nodes[0]?.id ?? "");
      pushToast({ title: `Loaded Figma file "${data.file_name}"`, tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Failed to inspect Figma file",
        description: err instanceof ApiError ? err.message : "Error fetching file",
        tone: "error",
      });
    },
  });

  const extractRefMutation = useMutation({
    mutationFn: () =>
      apiRequest<FigmaDesignReferenceRead>("/figma/references", {
        method: "POST",
        body: JSON.stringify({
          project_id: activeProjectId,
          figma_connection_id: activeConnId,
          file_key: fileKey.trim(),
          node_id: selectedNodeId || null,
        }),
      }),
    onSuccess: (ref) => {
      queryClient.invalidateQueries({ queryKey: ["figma-references"] });
      setActiveRefId(ref.id);
      pushToast({ title: `Extracted design spec for ${ref.node_name || ref.file_name}`, tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Design extraction failed",
        description: err instanceof ApiError ? err.message : "Error extracting Figma node",
        tone: "error",
      });
    },
  });

  const handleConnect = (e: FormEvent) => {
    e.preventDefault();
    connectMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">Figma Integration</h1>
        <p className="text-sm text-ink-muted">
          Connect authorized Figma access, inspect design frames, extract tokens, and map elements to React components.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Link2 className="h-4 w-4 text-accent" aria-hidden="true" />
              Figma Connections
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleConnect} className="space-y-3">
              <div>
                <label htmlFor="figma-token" className="block text-xs font-medium text-ink">
                  Figma Personal / OAuth Access Token
                </label>
                <span className="block text-[11px] text-ink-muted">
                  Verified via Figma <code className="font-mono">/v1/me</code> and encrypted at rest.
                </span>
                <input
                  id="figma-token"
                  type="password"
                  required
                  minLength={10}
                  value={accessToken}
                  onChange={(e) => setAccessToken(e.target.value)}
                  placeholder="figd_..."
                  className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 font-mono text-xs"
                />
              </div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={accountName}
                  onChange={(e) => setAccountName(e.target.value)}
                  placeholder="Optional label (e.g. Design Systems)"
                  aria-label="Workspace label"
                  className="flex-1 rounded-md border border-border bg-surface px-3 py-2 text-sm"
                />
                <Button type="submit" disabled={connectMutation.isPending}>
                  {connectMutation.isPending ? "Verifying..." : "Connect Figma"}
                </Button>
              </div>
            </form>

            {connectionsQuery.isLoading ? (
              <Skeleton className="h-20" />
            ) : connectionsQuery.data?.length ? (
              <div className="divide-y divide-border rounded-md border border-border">
                {connectionsQuery.data.map((c) => (
                  <div key={c.id} className="flex items-center justify-between px-3 py-2 text-sm">
                    <button type="button" onClick={() => setSelectedConnId(c.id)} className="text-left">
                      <p className="font-medium text-ink">{c.account_name}</p>
                      <p className="text-xs text-ink-muted">{c.account_email || "Authorized connection"}</p>
                    </button>
                    <div className="flex items-center gap-2">
                      <Badge tone="success">{c.status}</Badge>
                      <button
                        type="button"
                        onClick={() => disconnectMutation.mutate(c.id)}
                        aria-label={`Disconnect ${c.account_name}`}
                        className="rounded p-1 text-ink-muted hover:text-danger"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-ink-muted">No Figma connections configured yet.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Palette className="h-4 w-4 text-accent" aria-hidden="true" />
              Extract Design Node & Component Mapping
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div>
              <label htmlFor="figma-proj" className="block text-xs font-medium text-ink-muted">
                Target Project
              </label>
              <select
                id="figma-proj"
                value={activeProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
              >
                {projectsQuery.data?.items.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex gap-2">
              <input
                type="text"
                value={fileKey}
                onChange={(e) => setFileKey(e.target.value)}
                placeholder="Figma File Key (from figma.com/design/<KEY>/...)"
                aria-label="Figma File Key"
                className="flex-1 rounded-md border border-border bg-surface px-3 py-2 font-mono text-xs"
              />
              <Button
                variant="secondary"
                disabled={!activeConnId || !fileKey.trim() || inspectFileMutation.isPending}
                onClick={() => inspectFileMutation.mutate()}
              >
                <Search className="h-3.5 w-3.5" aria-hidden="true" />
                Inspect
              </Button>
            </div>

            {inspectedFile ? (
              <div className="space-y-2 rounded-md border border-border bg-surface-subtle p-3">
                <p className="text-xs font-semibold text-ink">
                  File: {inspectedFile.file_name} ({inspectedFile.nodes.length} nodes)
                </p>
                <select
                  aria-label="Select Figma node"
                  value={selectedNodeId}
                  onChange={(e) => setSelectedNodeId(e.target.value)}
                  className="w-full rounded-md border border-border bg-surface px-2.5 py-1.5 font-mono text-xs"
                >
                  <option value="">Entire File Document</option>
                  {inspectedFile.nodes.map((n) => (
                    <option key={n.id} value={n.id}>
                      [{n.type}] {n.name} ({n.id})
                    </option>
                  ))}
                </select>
              </div>
            ) : null}

            <Button
              disabled={!activeConnId || !activeProjectId || !fileKey.trim() || extractRefMutation.isPending}
              onClick={() => extractRefMutation.mutate()}
            >
              {extractRefMutation.isPending ? "Extracting Spec..." : "Extract Design Specification"}
            </Button>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Extracted Figma Design References</CardTitle>
        </CardHeader>
        <CardContent>
          {!refsQuery.data?.length ? (
            <EmptyState
              title="No Figma references extracted yet"
              description="Connect a Figma token and extract a file or frame node above to preview colors, spacing, typography, and component mappings."
            />
          ) : (
            <div className="grid gap-6 lg:grid-cols-3">
              <div className="space-y-2">
                {refsQuery.data.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => setActiveRefId(r.id)}
                    className={`w-full rounded-md border p-3 text-left ${
                      r.id === activeRef?.id ? "border-accent bg-blue-50/60" : "border-border hover:bg-surface-subtle"
                    }`}
                  >
                    <p className="text-sm font-semibold text-ink">{r.node_name || r.file_name}</p>
                    <p className="font-mono text-xs text-ink-muted">
                      {r.file_key} {r.node_id ? `· ${r.node_id}` : ""}
                    </p>
                  </button>
                ))}
              </div>

              {activeRef ? (
                <div className="space-y-4 lg:col-span-2">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">Extracted Palette</h3>
                    <div className="mt-2 flex flex-wrap gap-2">
                      {(activeRef.extracted_spec.colors ?? []).map((hex) => (
                        <div key={hex} className="flex items-center gap-1.5 rounded border border-border px-2 py-1 text-xs">
                          <span className="h-3.5 w-3.5 rounded border border-border" style={{ backgroundColor: hex }} />
                          <code className="font-mono">{hex}</code>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
                      Component Mapping & Confidence
                    </h3>
                    <div className="mt-2 divide-y divide-border rounded-md border border-border">
                      {activeRef.mapped_components.map((m, idx) => (
                        <div key={`${m.figma_node_id}-${idx}`} className="flex items-center justify-between px-3 py-2 text-xs">
                          <div>
                            <span className="font-medium text-ink">{m.figma_node_name}</span>
                            <span className="mx-2 text-ink-muted">→</span>
                            <code className="font-mono text-ink">{m.component_name || "Unmapped"}</code>
                          </div>
                          <Badge tone={m.confidence === "high" ? "success" : m.confidence === "medium" ? "warning" : "danger"}>
                            {m.confidence}
                          </Badge>
                        </div>
                      ))}
                    </div>
                  </div>

                  {(activeRef.extracted_spec.uncertainties ?? []).length ? (
                    <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
                      <p className="flex items-center gap-1.5 font-semibold">
                        <AlertCircle className="h-4 w-4" aria-hidden="true" />
                        Mapping Uncertainties Reported
                      </p>
                      <ul className="mt-1 list-disc pl-5">
                        {activeRef.extracted_spec.uncertainties!.map((u) => (
                          <li key={u}>{u}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
