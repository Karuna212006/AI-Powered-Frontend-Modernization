import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Cpu, GitFork, Layers, Palette, Search, Sparkles } from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type {
  ComponentDetailRead,
  ComponentGraphResponse,
  ComponentSummaryRead,
  DesignTokenRead,
  PaginatedResponse,
  RepositoryRead,
  RepositorySnapshotRead,
  SnapshotAnalysisResponse,
} from "@/types/api";

export function ComponentsPage() {
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const [selectedRepoId, setSelectedRepoId] = useState("");
  const [selectedSnapshotId, setSelectedSnapshotId] = useState("");
  const [selectedComponentId, setSelectedComponentId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [activeTab, setActiveTab] = useState<"explorer" | "graph" | "tokens">("explorer");

  const reposQuery = useQuery({
    queryKey: ["repositories"],
    queryFn: () => apiRequest<RepositoryRead[]>("/repositories"),
  });

  const activeRepo = reposQuery.data?.find((r) => r.id === selectedRepoId) ?? reposQuery.data?.[0] ?? null;

  const snapshotsQuery = useQuery({
    queryKey: ["repo-snapshots", activeRepo?.id],
    queryFn: () => apiRequest<RepositorySnapshotRead[]>(`/repositories/${activeRepo!.id}/snapshots`),
    enabled: Boolean(activeRepo?.id),
  });

  const activeSnapshot =
    snapshotsQuery.data?.find((s) => s.id === selectedSnapshotId) ??
    snapshotsQuery.data?.[0] ??
    activeRepo?.latest_snapshot ??
    null;

  const componentsQuery = useQuery({
    queryKey: ["components", activeSnapshot?.id, search, category],
    queryFn: () =>
      apiRequest<PaginatedResponse<ComponentSummaryRead>>(
        `/components?snapshot_id=${activeSnapshot!.id}&category=${encodeURIComponent(category)}&search=${encodeURIComponent(search)}&limit=200`,
      ),
    enabled: Boolean(activeSnapshot?.id),
  });

  const activeComponentId = selectedComponentId || componentsQuery.data?.items[0]?.id || null;

  const detailQuery = useQuery({
    queryKey: ["component-detail", activeComponentId],
    queryFn: () => apiRequest<ComponentDetailRead>(`/components/${activeComponentId}`),
    enabled: Boolean(activeComponentId),
  });

  const graphQuery = useQuery({
    queryKey: ["component-graph", activeSnapshot?.id],
    queryFn: () => apiRequest<ComponentGraphResponse>(`/components/snapshots/${activeSnapshot!.id}/graph`),
    enabled: Boolean(activeSnapshot?.id && activeTab === "graph"),
  });

  const tokensQuery = useQuery({
    queryKey: ["snapshot-tokens", activeSnapshot?.id],
    queryFn: () => apiRequest<DesignTokenRead[]>(`/components/snapshots/${activeSnapshot!.id}/tokens`),
    enabled: Boolean(activeSnapshot?.id && activeTab === "tokens"),
  });

  const analyzeMutation = useMutation({
    mutationFn: (snapshotId: string) =>
      apiRequest<SnapshotAnalysisResponse>(`/components/snapshots/${snapshotId}/analyze`, {
        method: "POST",
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["components"] });
      queryClient.invalidateQueries({ queryKey: ["component-graph"] });
      queryClient.invalidateQueries({ queryKey: ["snapshot-tokens"] });
      queryClient.invalidateQueries({ queryKey: ["repositories"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      setSelectedComponentId(null);
      pushToast({
        title: `AST Analysis complete (${res.components_count} components)`,
        description: `Detected ${res.dependencies_count} dependency edges and ${res.tokens_count} design tokens.`,
        tone: "success",
      });
    },
    onError: (err) => {
      pushToast({
        title: "AST analysis failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const flowData = useMemo(() => {
    const nodes: Node[] = (graphQuery.data?.nodes ?? []).map((n, index) => {
      const col = index % 3;
      const row = Math.floor(index / 3);
      return {
        id: n.id,
        position: { x: col * 240, y: row * 120 },
        data: {
          label: `${n.name} (${n.category})${n.consumer_count > 1 ? " ★" : ""}`,
        },
        style: {
          border: n.id === activeComponentId ? "2px solid #1d4ed8" : "1px solid #cbd5e1",
          borderRadius: 8,
          background: "#ffffff",
          padding: 10,
          fontSize: 12,
          fontFamily: "Inter, sans-serif",
          width: 200,
        },
      };
    });

    const edges: Edge[] = (graphQuery.data?.edges ?? []).map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.dependency_type,
      animated: e.dependency_type === "renders",
    }));

    return { nodes, edges };
  }, [graphQuery.data, activeComponentId]);

  const fw = (activeRepo?.framework_metadata ?? {}) as SnapshotAnalysisResponse["framework_metadata"];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Component Explorer</h1>
          <p className="text-sm text-ink-muted">
            AST-discovered React & TypeScript components, props, hooks, dependency graphs, and design tokens.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select repository"
            value={activeRepo?.id ?? ""}
            onChange={(e) => {
              setSelectedRepoId(e.target.value);
              setSelectedSnapshotId("");
              setSelectedComponentId(null);
            }}
            className="h-9 rounded-md border border-border bg-surface px-3 text-sm"
          >
            {reposQuery.data?.length ? (
              reposQuery.data.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.full_name}
                </option>
              ))
            ) : (
              <option value="">No connected repositories</option>
            )}
          </select>

          <select
            aria-label="Select snapshot"
            value={activeSnapshot?.id ?? ""}
            onChange={(e) => {
              setSelectedSnapshotId(e.target.value);
              setSelectedComponentId(null);
            }}
            className="h-9 rounded-md border border-border bg-surface px-3 font-mono text-xs"
          >
            {snapshotsQuery.data?.length ? (
              snapshotsQuery.data.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.branch} @ {s.commit_sha.slice(0, 7)}
                </option>
              ))
            ) : (
              <option value="">No snapshots</option>
            )}
          </select>

          <Button
            disabled={!activeSnapshot?.id || analyzeMutation.isPending}
            onClick={() => activeSnapshot && analyzeMutation.mutate(activeSnapshot.id)}
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {analyzeMutation.isPending ? "Analyzing AST..." : "Run AST Analysis"}
          </Button>
        </div>
      </div>

      {/* Framework Stack Banner */}
      {fw.framework ? (
        <Card>
          <CardContent className="flex flex-wrap items-center gap-3 py-3 text-xs">
            <span className="flex items-center gap-1.5 font-semibold text-ink">
              <Cpu className="h-4 w-4 text-accent" aria-hidden="true" />
              Detected Stack:
            </span>
            <Badge tone="accent" className="font-mono">
              {fw.adapter || "ReactTypeScriptViteAdapter"}
            </Badge>
            {fw.reactVersion ? <Badge tone="neutral">react {fw.reactVersion}</Badge> : null}
            {fw.typescriptVersion ? <Badge tone="neutral">ts {fw.typescriptVersion}</Badge> : null}
            {fw.buildSystem ? <Badge tone="neutral">{fw.buildSystem}</Badge> : null}
            {fw.packageManager ? <Badge tone="neutral">pkg: {fw.packageManager}</Badge> : null}
            {fw.cssFrameworks?.map((css) => (
              <Badge key={css} tone="neutral">
                {css}
              </Badge>
            ))}
            {fw.testingFrameworks?.map((t) => (
              <Badge key={t} tone="success">
                {t}
              </Badge>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {/* View Switcher Tabs */}
      <div className="flex gap-2 border-b border-border pb-2">
        <Button
          size="sm"
          variant={activeTab === "explorer" ? "primary" : "ghost"}
          onClick={() => setActiveTab("explorer")}
        >
          <Layers className="h-3.5 w-3.5" aria-hidden="true" />
          Component Tree & Inspector
        </Button>
        <Button
          size="sm"
          variant={activeTab === "graph" ? "primary" : "ghost"}
          onClick={() => setActiveTab("graph")}
        >
          <GitFork className="h-3.5 w-3.5" aria-hidden="true" />
          Dependency Graph
        </Button>
        <Button
          size="sm"
          variant={activeTab === "tokens" ? "primary" : "ghost"}
          onClick={() => setActiveTab("tokens")}
        >
          <Palette className="h-3.5 w-3.5" aria-hidden="true" />
          Design Tokens
        </Button>
      </div>

      {!activeSnapshot ? (
        <EmptyState
          title="No repository snapshot available"
          description="Connect a repository and clone a snapshot on the Repositories page first, then run AST analysis here."
        />
      ) : activeTab === "graph" ? (
        <Card>
          <CardHeader>
            <CardTitle>Component Dependency Graph (React Flow)</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {graphQuery.isLoading ? (
              <div className="p-4">
                <Skeleton className="h-96" />
              </div>
            ) : !graphQuery.data?.nodes.length ? (
              <div className="p-6">
                <EmptyState
                  title="No graph nodes indexed yet"
                  description="Click 'Run AST Analysis' to parse components and dependency edges for this snapshot."
                />
              </div>
            ) : (
              <div className="h-[460px] w-full">
                <ReactFlow
                  nodes={flowData.nodes}
                  edges={flowData.edges}
                  fitView
                  onNodeClick={(_evt, node) => {
                    setSelectedComponentId(node.id);
                    setActiveTab("explorer");
                  }}
                >
                  <Background />
                  <Controls />
                </ReactFlow>
              </div>
            )}
          </CardContent>
        </Card>
      ) : activeTab === "tokens" ? (
        <Card>
          <CardHeader>
            <CardTitle>Extracted Design Tokens</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {tokensQuery.isLoading ? (
              <div className="p-4">
                <Skeleton className="h-40" />
              </div>
            ) : !tokensQuery.data?.length ? (
              <div className="p-6">
                <EmptyState
                  title="No CSS variables detected"
                  description="Run AST analysis on a repository with CSS/SCSS custom properties (--token) to populate this table."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-surface-subtle text-ink-muted">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Token</th>
                      <th className="px-4 py-2.5 font-medium">Category</th>
                      <th className="px-4 py-2.5 font-medium">Value</th>
                      <th className="px-4 py-2.5 font-medium">Source</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {tokensQuery.data.map((tok) => (
                      <tr key={tok.id}>
                        <td className="px-4 py-2 font-mono font-semibold text-ink">{tok.token_name}</td>
                        <td className="px-4 py-2">
                          <Badge tone="neutral">{tok.category}</Badge>
                        </td>
                        <td className="px-4 py-2 font-mono text-ink-muted">{tok.value}</td>
                        <td className="px-4 py-2 font-mono text-ink-muted">{tok.source_path}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Component Tree / List */}
          <Card>
            <CardHeader className="space-y-2">
              <CardTitle>Discovered Components ({componentsQuery.data?.total ?? 0})</CardTitle>
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <Search
                    className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-muted"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search component..."
                    aria-label="Search component"
                    className="w-full rounded-md border border-border bg-surface py-1.5 pl-8 pr-2.5 text-xs"
                  />
                </div>
                <select
                  aria-label="Filter category"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="rounded-md border border-border bg-surface px-2 py-1.5 text-xs"
                >
                  <option value="all">All</option>
                  <option value="page">Pages</option>
                  <option value="layout">Layouts</option>
                  <option value="reusable">Reusable</option>
                  <option value="component">Components</option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="max-h-[520px] divide-y divide-border overflow-y-auto p-0">
              {componentsQuery.isLoading ? (
                <div className="p-4">
                  <Skeleton className="h-40" />
                </div>
              ) : !componentsQuery.data?.items.length ? (
                <div className="p-4 text-center text-xs text-ink-muted">
                  No components indexed for this snapshot yet. Click "Run AST Analysis" above.
                </div>
              ) : (
                componentsQuery.data.items.map((comp) => (
                  <button
                    key={comp.id}
                    type="button"
                    onClick={() => setSelectedComponentId(comp.id)}
                    className={`flex w-full items-start justify-between gap-2 px-4 py-2.5 text-left transition-colors ${
                      comp.id === activeComponentId ? "bg-blue-50/70" : "hover:bg-surface-subtle"
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="truncate font-mono text-xs font-semibold text-ink">{comp.name}</p>
                      <p className="truncate font-mono text-[11px] text-ink-muted">{comp.file_path}</p>
                    </div>
                    <Badge tone="neutral" className="shrink-0 text-[10px]">
                      {comp.category}
                    </Badge>
                  </button>
                ))
              )}
            </CardContent>
          </Card>

          {/* Component Detail Inspector */}
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Component Metadata & Relationships</CardTitle>
            </CardHeader>
            <CardContent>
              {!activeComponentId ? (
                <p className="text-sm text-ink-muted">Select a component to inspect its props, hooks, and graph.</p>
              ) : detailQuery.isLoading ? (
                <Skeleton className="h-64" />
              ) : detailQuery.error || !detailQuery.data ? (
                <ErrorState message={detailQuery.error?.message || "Failed to load component details"} />
              ) : (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
                    <div>
                      <h2 className="font-mono text-lg font-semibold text-ink">{detailQuery.data.name}</h2>
                      <p className="font-mono text-xs text-ink-muted">{detailQuery.data.file_path}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <Badge tone="accent" className="font-mono">
                        export: {detailQuery.data.export_type}
                      </Badge>
                      {detailQuery.data.is_shared ? <Badge tone="warning">Shared Component</Badge> : null}
                      <Badge tone="neutral" className="font-mono">
                        {detailQuery.data.last_commit_sha.slice(0, 7)}
                      </Badge>
                    </div>
                  </div>

                  {/* Props Table */}
                  <div>
                    <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                      Props {detailQuery.data.props_type_name ? `(${detailQuery.data.props_type_name})` : ""}
                    </h3>
                    {detailQuery.data.props_schema.length ? (
                      <div className="overflow-x-auto rounded-md border border-border">
                        <table className="w-full text-left text-xs">
                          <thead className="border-b border-border bg-surface-subtle text-ink-muted">
                            <tr>
                              <th className="px-3 py-2 font-medium">Prop</th>
                              <th className="px-3 py-2 font-medium">Type</th>
                              <th className="px-3 py-2 font-medium">Required</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {detailQuery.data.props_schema.map((p) => (
                              <tr key={p.name}>
                                <td className="px-3 py-1.5 font-mono font-semibold text-ink">{p.name}</td>
                                <td className="px-3 py-1.5 font-mono text-ink-muted">{p.type}</td>
                                <td className="px-3 py-1.5">{p.required ? "Yes" : "Optional"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="text-xs text-ink-muted">No typed props detected.</p>
                    )}
                  </div>

                  {/* Hooks, Tests & Styles */}
                  <div className="grid gap-4 sm:grid-cols-3">
                    <div>
                      <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-muted">Hooks</h3>
                      <div className="flex flex-wrap gap-1">
                        {detailQuery.data.hooks.length ? (
                          detailQuery.data.hooks.map((h) => (
                            <Badge key={h} tone="neutral" className="font-mono">
                              {h}
                            </Badge>
                          ))
                        ) : (
                          <span className="text-xs text-ink-muted">None</span>
                        )}
                      </div>
                    </div>
                    <div>
                      <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-muted">Styles</h3>
                      {detailQuery.data.styles.length ? (
                        <ul className="space-y-0.5 font-mono text-xs text-ink-muted">
                          {detailQuery.data.styles.map((s) => (
                            <li key={s}>{s}</li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-xs text-ink-muted">None</span>
                      )}
                    </div>
                    <div>
                      <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-ink-muted">Test Files</h3>
                      {detailQuery.data.test_files.length ? (
                        <ul className="space-y-0.5 font-mono text-xs text-ink-muted">
                          {detailQuery.data.test_files.map((t) => (
                            <li key={t}>{t}</li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-xs text-ink-muted">No matching test files</span>
                      )}
                    </div>
                  </div>

                  {/* Dependencies & Usages */}
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="rounded-md border border-border p-3">
                      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                        Child Dependencies ({detailQuery.data.dependencies.length})
                      </h3>
                      {detailQuery.data.dependencies.length ? (
                        <div className="space-y-1.5">
                          {detailQuery.data.dependencies.map((d) => (
                            <button
                              key={`${d.id}-${d.dependency_type}`}
                              type="button"
                              onClick={() => setSelectedComponentId(d.id)}
                              className="flex w-full items-center justify-between rounded bg-surface-subtle px-2.5 py-1.5 text-left text-xs hover:bg-blue-50"
                            >
                              <span className="font-mono font-semibold text-ink">{d.name}</span>
                              <span className="font-mono text-[11px] text-ink-muted">{d.dependency_type}</span>
                            </button>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-ink-muted">Leaf component (no internal child components).</p>
                      )}
                    </div>

                    <div className="rounded-md border border-border p-3">
                      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                        Parent Consumers ({detailQuery.data.usages.length})
                      </h3>
                      {detailQuery.data.usages.length ? (
                        <div className="space-y-1.5">
                          {detailQuery.data.usages.map((u) => (
                            <button
                              key={`${u.id}-${u.dependency_type}`}
                              type="button"
                              onClick={() => setSelectedComponentId(u.id)}
                              className="flex w-full items-center justify-between rounded bg-surface-subtle px-2.5 py-1.5 text-left text-xs hover:bg-blue-50"
                            >
                              <span className="font-mono font-semibold text-ink">{u.name}</span>
                              <span className="font-mono text-[11px] text-ink-muted">{u.dependency_type}</span>
                            </button>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-ink-muted">Root/entry component (no internal consumers).</p>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
