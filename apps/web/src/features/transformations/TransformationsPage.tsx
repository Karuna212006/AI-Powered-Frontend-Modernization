import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Cpu,
  Eye,
  FlaskConical,
  GitPullRequest,
  Play,
  ShieldAlert,
  ShieldCheck,
  Wand2,
} from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { ArtifactImage } from "@/components/ui/ArtifactImage";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { CodeDiffViewer } from "@/components/ui/CodeDiffViewer";
import { EmptyState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type {
  AgentDefinition,
  ChangeRequestDetailRead,
  ChangeRequestRead,
  ComponentSummaryRead,
  FigmaDesignReferenceRead,
  FileChangeRead,
  MCPToolDefinition,
  PaginatedResponse,
  ProjectRead,
  PullRequestRead,
  RepositoryRead,
  RepositorySnapshotRead,
  TestExecutionSummaryResponse,
  TestRunRead,
  TransformationExecutionResponse,
  VisualComparisonRead,
  VisualComparisonSummaryResponse,
} from "@/types/api";

export function TransformationsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [selectedSnapshotId, setSelectedSnapshotId] = useState("");
  const [selectedFigmaRefId, setSelectedFigmaRefId] = useState("");
  const [selectedTargets, setSelectedTargets] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [criteriaText, setCriteriaText] = useState("Works on desktop and mobile\nExisting navigation remains functional");
  const [constraintsText, setConstraintsText] = useState("Preserve routes and permissions");
  const [activeRequestId, setActiveRequestId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"requests" | "agents">("requests");
  const [selectedFileChangeId, setSelectedFileChangeId] = useState<string | null>(null);
  const [cycleFeedback, setCycleFeedback] = useState("");
  const [activeViewport, setActiveViewport] = useState<"desktop" | "tablet" | "mobile">("desktop");

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiRequest<PaginatedResponse<ProjectRead>>("/projects?limit=50&offset=0"),
  });

  const activeProjectId = selectedProjectId || projectsQuery.data?.items[0]?.id || "";

  const reposQuery = useQuery({
    queryKey: ["repositories", activeProjectId],
    queryFn: () => apiRequest<RepositoryRead[]>(`/repositories?project_id=${activeProjectId}`),
    enabled: Boolean(activeProjectId),
  });

  const firstRepoId = reposQuery.data?.[0]?.id;
  const snapshotsQuery = useQuery({
    queryKey: ["repo-snapshots", firstRepoId],
    queryFn: () => apiRequest<RepositorySnapshotRead[]>(`/repositories/${firstRepoId}/snapshots`),
    enabled: Boolean(firstRepoId),
  });

  const activeSnapshotId = selectedSnapshotId || snapshotsQuery.data?.[0]?.id || "";

  const componentsQuery = useQuery({
    queryKey: ["components-for-req", activeSnapshotId],
    queryFn: () =>
      apiRequest<PaginatedResponse<ComponentSummaryRead>>(`/components?snapshot_id=${activeSnapshotId}&limit=100`),
    enabled: Boolean(activeSnapshotId),
  });

  const figmaRefsQuery = useQuery({
    queryKey: ["figma-references", activeProjectId],
    queryFn: () => apiRequest<FigmaDesignReferenceRead[]>(`/figma/references?project_id=${activeProjectId}`),
    enabled: Boolean(activeProjectId),
  });

  const requestsQuery = useQuery({
    queryKey: ["change-requests"],
    queryFn: () => apiRequest<ChangeRequestRead[]>("/requirements"),
  });

  const selectedId = activeRequestId || requestsQuery.data?.[0]?.id || null;

  const detailQuery = useQuery({
    queryKey: ["change-request-detail", selectedId],
    queryFn: () => apiRequest<ChangeRequestDetailRead>(`/requirements/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const agentsQuery = useQuery({
    queryKey: ["mcp-agents"],
    queryFn: () => apiRequest<AgentDefinition[]>("/mcp/agents"),
    enabled: viewMode === "agents",
  });

  const toolsQuery = useQuery({
    queryKey: ["mcp-tools"],
    queryFn: () => apiRequest<MCPToolDefinition[]>("/mcp/tools"),
    enabled: viewMode === "agents",
  });

  const llmStatusQuery = useQuery({
    queryKey: ["llm-status"],
    queryFn: () => apiRequest<{ configured: boolean; default_model: string }>("/mcp/llm-status"),
  });

  const fileChangesQuery = useQuery({
    queryKey: ["transformation-changes", selectedId],
    queryFn: () => apiRequest<FileChangeRead[]>(`/transformations/${selectedId}/changes`),
    enabled: Boolean(selectedId),
  });

  const testRunsQuery = useQuery({
    queryKey: ["test-runs", selectedId],
    queryFn: () => apiRequest<TestRunRead[]>(`/tests/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const comparisonsQuery = useQuery({
    queryKey: ["visual-comparisons", selectedId],
    queryFn: () => apiRequest<VisualComparisonRead[]>(`/comparisons/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const createPrMutation = useMutation({
    mutationFn: (requestId: string) =>
      apiRequest<PullRequestRead>(`/pull-requests/${requestId}/create`, {
        method: "POST",
        body: JSON.stringify({}),
      }),
    onSuccess: (pr) => {
      queryClient.invalidateQueries({ queryKey: ["pull-requests"] });
      queryClient.invalidateQueries({ queryKey: ["change-requests"] });
      queryClient.invalidateQueries({ queryKey: ["change-request-detail", pr.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      pushToast({
        title: `Pull Request #${pr.pr_number} created`,
        description: `Pushed branch ${pr.branch_name}`,
        tone: "success",
      });
      navigate("/pull-requests");
    },
    onError: (err) => {
      pushToast({
        title: "Pull request creation failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const runTestsMutation = useMutation({
    mutationFn: (requestId: string) =>
      apiRequest<TestExecutionSummaryResponse>(`/tests/${requestId}/run`, { method: "POST" }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["test-runs", res.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["change-request-detail", res.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["change-requests"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      pushToast({
        title: res.all_passed ? "Validation tests completed" : "Some validation tests failed",
        tone: res.all_passed ? "success" : "error",
      });
    },
    onError: (err) => {
      pushToast({
        title: "Test execution failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const runVisualMutation = useMutation({
    mutationFn: (requestId: string) =>
      apiRequest<VisualComparisonSummaryResponse>(`/comparisons/${requestId}/run`, {
        method: "POST",
        body: JSON.stringify({ threshold: 0.05 }),
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["visual-comparisons", res.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["change-request-detail", res.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["change-requests"] });
      pushToast({
        title: res.all_passed ? "Visual comparison passed" : "Visual regression detected",
        tone: res.all_passed ? "success" : "error",
      });
    },
    onError: (err) => {
      pushToast({
        title: "Visual comparison failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const executeMutation = useMutation({
    mutationFn: (requestId: string) =>
      apiRequest<TransformationExecutionResponse>(`/transformations/${requestId}/execute`, {
        method: "POST",
        body: JSON.stringify({ cycle_feedback: cycleFeedback.trim() || null }),
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["change-requests"] });
      queryClient.invalidateQueries({ queryKey: ["change-request-detail", res.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["transformation-changes", res.change_request_id] });
      queryClient.invalidateQueries({ queryKey: ["security-events"] });
      setCycleFeedback("");
      pushToast({
        title: res.policy_passed
          ? `Cycle ${res.cycle_number} applied (${res.file_changes.length} files changed)`
          : "Security Gate blocked transformation",
        tone: res.policy_passed ? "success" : "error",
      });
    },
    onError: (err) => {
      pushToast({
        title: "Transformation execution failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const createRequestMutation = useMutation({
    mutationFn: () =>
      apiRequest<ChangeRequestDetailRead>("/requirements", {
        method: "POST",
        body: JSON.stringify({
          project_id: activeProjectId,
          snapshot_id: activeSnapshotId || null,
          figma_reference_id: selectedFigmaRefId || null,
          title,
          description,
          target_component_names: selectedTargets,
          acceptance_criteria: criteriaText.split("\n").map((s) => s.trim()).filter(Boolean),
          constraints: constraintsText.split("\n").map((s) => s.trim()).filter(Boolean),
        }),
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["change-requests"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      setActiveRequestId(created.id);
      setTitle("");
      setDescription("");
      pushToast({
        title: `Request processed (${created.status})`,
        tone: created.status === "Failed" ? "error" : "success",
      });
    },
    onError: (err) => {
      pushToast({
        title: "Failed to submit transformation request",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const toggleTarget = (name: string) => {
    setSelectedTargets((prev) => (prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]));
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createRequestMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Transformation Requests & Agent Planning</h1>
          <p className="text-sm text-ink-muted">
            Convert natural-language & Figma inputs into impact-analyzed, policy-validated transformation plans.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {llmStatusQuery.data ? (
            <Badge tone={llmStatusQuery.data.configured ? "success" : "neutral"} className="font-mono">
              {llmStatusQuery.data.configured
                ? `LiteLLM: ${llmStatusQuery.data.default_model}`
                : "Deterministic Planner (No LLM Key)"}
            </Badge>
          ) : null}
          <Button
            size="sm"
            variant={viewMode === "requests" ? "primary" : "secondary"}
            onClick={() => setViewMode("requests")}
          >
            <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
            Workspace
          </Button>
          <Button
            size="sm"
            variant={viewMode === "agents" ? "primary" : "secondary"}
            onClick={() => setViewMode("agents")}
          >
            <Bot className="h-3.5 w-3.5" aria-hidden="true" />
            Agents & MCP Registry
          </Button>
        </div>
      </div>

      {viewMode === "agents" ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Specialized AI Agents (8 Bounded Roles)</CardTitle>
            </CardHeader>
            <CardContent className="divide-y divide-border p-0">
              {agentsQuery.data?.map((agent) => (
                <div key={agent.id} className="space-y-1 px-4 py-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-ink">{agent.role}</span>
                    <div className="flex gap-1.5">
                      <Badge tone={agent.can_write_sandbox ? "warning" : "neutral"}>
                        {agent.can_write_sandbox ? "Sandbox Write" : "Read-Only"}
                      </Badge>
                      <Badge tone="accent" className="font-mono">
                        {agent.implemented_phase}
                      </Badge>
                    </div>
                  </div>
                  <p className="text-ink-muted">{agent.description}</p>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Controlled MCP Tool Catalog ({toolsQuery.data?.length ?? 0} Tools)</CardTitle>
            </CardHeader>
            <CardContent className="max-h-[560px] divide-y divide-border overflow-y-auto p-0">
              {toolsQuery.data?.map((t) => (
                <div key={`${t.server}.${t.name}`} className="flex items-center justify-between px-4 py-2 text-xs">
                  <div>
                    <code className="font-mono font-semibold text-ink">
                      {t.server}.{t.name}
                    </code>
                    <p className="text-ink-muted">{t.description}</p>
                  </div>
                  <Badge tone="neutral" className="font-mono">
                    {t.implemented_phase}
                  </Badge>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Request Submission Form */}
          <Card>
            <CardHeader>
              <CardTitle>New Transformation Request</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSubmit} className="space-y-3">
                <div>
                  <label htmlFor="req-project" className="block text-xs font-medium text-ink">
                    Project
                  </label>
                  <select
                    id="req-project"
                    value={activeProjectId}
                    onChange={(e) => {
                      setSelectedProjectId(e.target.value);
                      setSelectedSnapshotId("");
                    }}
                    className="mt-1 w-full rounded-md border border-border bg-surface px-2.5 py-2 text-sm"
                  >
                    {projectsQuery.data?.items.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="req-snapshot" className="block text-xs font-medium text-ink">
                    Repository Snapshot
                  </label>
                  <select
                    id="req-snapshot"
                    value={activeSnapshotId}
                    onChange={(e) => setSelectedSnapshotId(e.target.value)}
                    className="mt-1 w-full rounded-md border border-border bg-surface px-2.5 py-2 font-mono text-xs"
                  >
                    <option value="">No snapshot selected</option>
                    {snapshotsQuery.data?.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.branch} @ {s.commit_sha.slice(0, 7)}
                      </option>
                    ))}
                  </select>
                </div>

                {componentsQuery.data?.items.length ? (
                  <div>
                    <span className="block text-xs font-medium text-ink">Target Components</span>
                    <div className="mt-1 flex max-h-28 flex-wrap gap-1.5 overflow-y-auto rounded-md border border-border p-2">
                      {componentsQuery.data.items.map((c) => {
                        const checked = selectedTargets.includes(c.name);
                        return (
                          <button
                            key={c.id}
                            type="button"
                            onClick={() => toggleTarget(c.name)}
                            className={`rounded border px-2 py-0.5 font-mono text-xs ${
                              checked
                                ? "border-accent bg-blue-50 text-accent"
                                : "border-border bg-surface text-ink-muted"
                            }`}
                          >
                            {c.name}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ) : null}

                <div>
                  <label htmlFor="req-figma" className="block text-xs font-medium text-ink">
                    Figma Design Reference (Optional)
                  </label>
                  <select
                    id="req-figma"
                    value={selectedFigmaRefId}
                    onChange={(e) => setSelectedFigmaRefId(e.target.value)}
                    className="mt-1 w-full rounded-md border border-border bg-surface px-2.5 py-2 text-xs"
                  >
                    <option value="">None</option>
                    {figmaRefsQuery.data?.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.node_name || f.file_name} ({f.file_key})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="req-title" className="block text-xs font-medium text-ink">
                    Title
                  </label>
                  <input
                    id="req-title"
                    type="text"
                    required
                    minLength={3}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Redesign dashboard sidebar"
                    className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label htmlFor="req-desc" className="block text-xs font-medium text-ink">
                    Natural-Language Requirement
                  </label>
                  <textarea
                    id="req-desc"
                    rows={3}
                    required
                    minLength={5}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Make the sidebar collapsible, improve spacing, support mobile responsiveness, and preserve existing navigation."
                    className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-xs"
                  />
                </div>

                <div>
                  <label htmlFor="req-criteria" className="block text-xs font-medium text-ink">
                    Acceptance Criteria (one per line)
                  </label>
                  <textarea
                    id="req-criteria"
                    rows={2}
                    value={criteriaText}
                    onChange={(e) => setCriteriaText(e.target.value)}
                    className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-1.5 text-xs"
                  />
                </div>

                <div>
                  <label htmlFor="req-constraints" className="block text-xs font-medium text-ink">
                    Preserve / Constraints
                  </label>
                  <textarea
                    id="req-constraints"
                    rows={2}
                    value={constraintsText}
                    onChange={(e) => setConstraintsText(e.target.value)}
                    className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-1.5 text-xs"
                  />
                </div>

                <Button type="submit" className="w-full" disabled={!activeProjectId || createRequestMutation.isPending}>
                  {createRequestMutation.isPending ? "Running Agents 1–4..." : "Analyze & Generate Plan"}
                </Button>
              </form>
            </CardContent>
          </Card>

          {/* Request List & Detailed Agent Plan Workspace */}
          <div className="space-y-4 lg:col-span-2">
            {requestsQuery.isLoading ? (
              <Skeleton className="h-48" />
            ) : !requestsQuery.data?.length ? (
              <EmptyState
                title="No transformation requests submitted yet"
                description="Submit a natural-language frontend requirement on the left to run Requirement Understanding, Impact Analysis, and Policy-Validated Planning."
              />
            ) : (
              <>
                <div className="flex gap-2 overflow-x-auto pb-1">
                  {requestsQuery.data.map((req) => (
                    <button
                      key={req.id}
                      type="button"
                      onClick={() => setActiveRequestId(req.id)}
                      className={`shrink-0 rounded-md border px-3 py-2 text-left text-xs ${
                        req.id === selectedId
                          ? "border-accent bg-blue-50/70"
                          : "border-border bg-surface hover:bg-surface-subtle"
                      }`}
                    >
                      <p className="font-semibold text-ink">{req.title}</p>
                      <p className="mt-0.5 font-mono text-[11px] text-ink-muted">{req.status}</p>
                    </button>
                  ))}
                </div>

                {detailQuery.data ? (
                  <Card>
                    <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle>{detailQuery.data.title}</CardTitle>
                        <p className="mt-0.5 font-mono text-xs text-ink-muted">
                          Workflow: {detailQuery.data.temporal_workflow_id}
                        </p>
                      </div>
                      <Badge
                        tone={
                          detailQuery.data.status === "Failed"
                            ? "danger"
                            : detailQuery.data.clarification_needed
                              ? "warning"
                              : "success"
                        }
                      >
                        {detailQuery.data.status}
                      </Badge>
                    </CardHeader>
                    <CardContent className="space-y-5 text-xs">
                      {detailQuery.data.clarification_needed ? (
                        <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-950">
                          <p className="flex items-center gap-1.5 font-semibold">
                            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                            Ambiguity / Clarification Required
                          </p>
                          <ul className="mt-1 list-disc pl-5">
                            {detailQuery.data.ambiguities.map((a) => (
                              <li key={a}>{a}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="rounded-md border border-border p-3">
                          <h3 className="font-semibold uppercase tracking-wide text-ink-muted">
                            Impact Analysis (Blast Radius: {detailQuery.data.impact_analysis.blast_radius_count ?? 0})
                          </h3>
                          <p className="mt-1">
                            Regression Risk:{" "}
                            <strong className="font-mono">{detailQuery.data.impact_analysis.regression_risk}</strong>
                          </p>
                          <p className="mt-1 text-ink-muted">
                            Upstream consumers:{" "}
                            {(detailQuery.data.impact_analysis.upstream_consumers ?? []).map((u) => u.name).join(", ") ||
                              "None"}
                          </p>
                          <p className="mt-1 text-ink-muted">
                            Downstream deps:{" "}
                            {(detailQuery.data.impact_analysis.downstream_dependencies ?? [])
                              .map((d) => d.name)
                              .join(", ") || "None"}
                          </p>
                        </div>

                        <div className="rounded-md border border-border p-3">
                          <h3 className="font-semibold uppercase tracking-wide text-ink-muted">Agent Execution Jobs</h3>
                          <div className="mt-2 space-y-1.5">
                            {detailQuery.data.jobs.map((job) => (
                              <div key={job.id} className="flex items-center justify-between">
                                <span className="flex items-center gap-1.5 font-mono text-ink">
                                  <Cpu className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                                  {job.agent_name}
                                </span>
                                <Badge tone={job.status === "completed" ? "success" : "danger"}>{job.status}</Badge>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>

                      {detailQuery.data.plans[0] ? (
                        <div className="space-y-2 rounded-md border border-border p-3">
                          <div className="flex items-center justify-between">
                            <h3 className="font-semibold uppercase tracking-wide text-ink-muted">
                              Cycle 1 Transformation Plan
                            </h3>
                            {detailQuery.data.plans[0].policy_validated ? (
                              <Badge tone="success">
                                <ShieldCheck className="mr-1 h-3 w-3" aria-hidden="true" />
                                Frontend-Only Policy Validated
                              </Badge>
                            ) : (
                              <Badge tone="danger">
                                <ShieldAlert className="mr-1 h-3 w-3" aria-hidden="true" />
                                Policy Blocked
                              </Badge>
                            )}
                          </div>

                          {detailQuery.data.plans[0].policy_violations.length ? (
                            <ul className="list-disc pl-5 text-danger">
                              {detailQuery.data.plans[0].policy_violations.map((v) => (
                                <li key={v}>{v}</li>
                              ))}
                            </ul>
                          ) : null}

                          <div className="divide-y divide-border rounded border border-border">
                            {(detailQuery.data.plans[0].plan_json.steps ?? []).map((step) => (
                              <div key={step.step_order} className="flex items-start justify-between gap-3 px-3 py-2">
                                <div>
                                  <p className="font-medium text-ink">
                                    {step.step_order}. [{step.action}] {step.target_component}
                                  </p>
                                  <p className="text-ink-muted">{step.rationale}</p>
                                </div>
                                <code className="shrink-0 font-mono text-[11px] text-ink-muted">
                                  {step.target_file_path}
                                </code>
                              </div>
                            ))}
                          </div>
                          <p className="flex items-center gap-1.5 pt-1 text-ink-muted">
                            <CheckCircle2 className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                            Cycles completed: {detailQuery.data.cycles.length} / {detailQuery.data.max_cycles}
                          </p>

                          {detailQuery.data.plans[0].policy_validated &&
                          detailQuery.data.snapshot_id &&
                          !["Cancelled", "Merged", "Approved", "Failed"].includes(detailQuery.data.status) ? (
                            <div className="mt-3 flex flex-col gap-2 border-t border-border pt-3 sm:flex-row">
                              <input
                                type="text"
                                value={cycleFeedback}
                                onChange={(e) => setCycleFeedback(e.target.value)}
                                placeholder="Optional cycle refinement instruction..."
                                aria-label="Cycle refinement instruction"
                                className="flex-1 rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs"
                              />
                              <Button
                                size="sm"
                                disabled={executeMutation.isPending}
                                onClick={() => executeMutation.mutate(detailQuery.data!.id)}
                              >
                                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                                {executeMutation.isPending ? "Transforming in Sandbox..." : "Execute Sandbox Transformation"}
                              </Button>
                            </div>
                          ) : null}
                        </div>
                      ) : null}

                      {fileChangesQuery.data?.length ? (
                        <div className="space-y-3 rounded-md border border-border p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h3 className="font-semibold uppercase tracking-wide text-ink-muted">
                              Code Diff Viewer (Monaco)
                            </h3>
                            <div className="flex flex-wrap gap-1.5">
                              {fileChangesQuery.data.map((fc) => {
                                const active =
                                  (selectedFileChangeId || fileChangesQuery.data![0].id) === fc.id;
                                return (
                                  <button
                                    key={fc.id}
                                    type="button"
                                    onClick={() => setSelectedFileChangeId(fc.id)}
                                    className={`rounded border px-2 py-1 font-mono text-[11px] ${
                                      active
                                        ? "border-accent bg-blue-50 text-accent"
                                        : "border-border bg-surface text-ink-muted"
                                    }`}
                                  >
                                    {fc.file_path} (+{fc.additions}/-{fc.deletions})
                                  </button>
                                );
                              })}
                            </div>
                          </div>
                          {(() => {
                            const activeFc =
                              fileChangesQuery.data.find((f) => f.id === selectedFileChangeId) ??
                              fileChangesQuery.data[0];
                            return (
                              <CodeDiffViewer
                                filePath={activeFc.file_path}
                                original={activeFc.original_content}
                                modified={activeFc.modified_content}
                              />
                            );
                          })()}

                          <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                            <Button
                              size="sm"
                              variant="secondary"
                              disabled={runTestsMutation.isPending}
                              onClick={() => runTestsMutation.mutate(detailQuery.data!.id)}
                            >
                              <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
                              {runTestsMutation.isPending ? "Running Validation..." : "Run Validation Tests"}
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              disabled={runVisualMutation.isPending}
                              onClick={() => runVisualMutation.mutate(detailQuery.data!.id)}
                            >
                              <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                              {runVisualMutation.isPending ? "Comparing Viewports..." : "Run Visual Comparison"}
                            </Button>
                            <Button
                              size="sm"
                              disabled={createPrMutation.isPending}
                              onClick={() => createPrMutation.mutate(detailQuery.data!.id)}
                            >
                              <GitPullRequest className="h-3.5 w-3.5" aria-hidden="true" />
                              {createPrMutation.isPending ? "Creating Pull Request..." : "Create Pull Request"}
                            </Button>
                          </div>
                        </div>
                      ) : null}

                      {testRunsQuery.data?.length ? (
                        <div className="space-y-2 rounded-md border border-border p-3">
                          <h3 className="font-semibold uppercase tracking-wide text-ink-muted">Test Reports</h3>
                          <div className="divide-y divide-border rounded border border-border">
                            {testRunsQuery.data.slice(0, 7).map((run) => (
                              <div key={run.id} className="flex items-center justify-between gap-3 px-3 py-2">
                                <div>
                                  <p className="font-mono font-semibold text-ink">{run.suite_type}</p>
                                  <p className="text-[11px] text-ink-muted">
                                    {String(run.summary_json?.reason || run.summary_json?.log_excerpt || `${run.duration_ms}ms`)}
                                  </p>
                                </div>
                                <Badge
                                  tone={
                                    run.status === "passed"
                                      ? "success"
                                      : run.status === "failed"
                                        ? "danger"
                                        : "neutral"
                                  }
                                >
                                  {run.status}
                                </Badge>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {comparisonsQuery.data?.length ? (
                        <div className="space-y-3 rounded-md border border-border p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h3 className="font-semibold uppercase tracking-wide text-ink-muted">
                              Visual Comparison
                            </h3>
                            <div className="flex gap-1">
                              {(["desktop", "tablet", "mobile"] as const).map((vp) => (
                                <Button
                                  key={vp}
                                  size="sm"
                                  variant={activeViewport === vp ? "primary" : "ghost"}
                                  onClick={() => setActiveViewport(vp)}
                                >
                                  {vp}
                                </Button>
                              ))}
                            </div>
                          </div>
                          {(() => {
                            const comp =
                              comparisonsQuery.data.find((c) => c.viewport === activeViewport) ??
                              comparisonsQuery.data[0];
                            return (
                              <div className="space-y-3">
                                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                  <span className="font-mono text-ink-muted">
                                    {comp.width}×{comp.height} · Pixel Diff: {(comp.pixel_diff_ratio * 100).toFixed(2)}%
                                    {" "}· Mode: {String(comp.layout_metrics?.capture_mode || "preview")}
                                  </span>
                                  <Badge tone={comp.passed ? "success" : "danger"}>
                                    {comp.passed ? "Passed" : "Regression"}
                                  </Badge>
                                </div>
                                <div className="grid gap-3 md:grid-cols-3">
                                  <div>
                                    <p className="mb-1 text-[11px] font-medium text-ink-muted">Baseline</p>
                                    <ArtifactImage objectKey={comp.baseline_object_key} alt={`${comp.viewport} baseline`} />
                                  </div>
                                  <div>
                                    <p className="mb-1 text-[11px] font-medium text-ink-muted">Modified</p>
                                    <ArtifactImage objectKey={comp.modified_object_key} alt={`${comp.viewport} modified`} />
                                  </div>
                                  <div>
                                    <p className="mb-1 text-[11px] font-medium text-ink-muted">Diff Overlay</p>
                                    <ArtifactImage objectKey={comp.diff_object_key} alt={`${comp.viewport} diff`} />
                                  </div>
                                </div>
                              </div>
                            );
                          })()}
                        </div>
                      ) : null}
                    </CardContent>
                  </Card>
                ) : null}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
