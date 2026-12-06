import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ExternalLink,
  GitPullRequest,
  MessageSquare,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { CodeDiffViewer } from "@/components/ui/CodeDiffViewer";
import { EmptyState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import { useAuthStore } from "@/stores/authStore";
import type {
  PullRequestDetailRead,
  PullRequestRead,
  PullRequestSyncResponse,
  RemoteReviewComment,
} from "@/types/api";

const APPROVAL_ELIGIBLE_ROLES = new Set([
  "reviewer",
  "project_admin",
  "organization_admin",
  "organization_owner",
]);

export function PullRequestsPage() {
  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);
  const { organizations, activeOrganizationId } = useAuthStore();
  const activeOrg = organizations.find((o) => o.id === activeOrganizationId) ?? organizations[0];
  const canApprove = activeOrg ? APPROVAL_ELIGIBLE_ROLES.has(activeOrg.role) : false;

  const [selectedPrId, setSelectedPrId] = useState<string | null>(null);
  const [selectedFileChangeId, setSelectedFileChangeId] = useState<string | null>(null);
  const [decision, setDecision] = useState<"approved" | "changes_requested" | "rejected">("approved");
  const [comment, setComment] = useState("");
  const [syncedComments, setSyncedComments] = useState<RemoteReviewComment[]>([]);

  const prsQuery = useQuery({
    queryKey: ["pull-requests"],
    queryFn: () => apiRequest<PullRequestRead[]>("/pull-requests"),
  });

  const activePrId = selectedPrId || prsQuery.data?.[0]?.id || null;

  const detailQuery = useQuery({
    queryKey: ["pull-request-detail", activePrId],
    queryFn: () => apiRequest<PullRequestDetailRead>(`/pull-requests/${activePrId}`),
    enabled: Boolean(activePrId),
  });

  const reviewMutation = useMutation({
    mutationFn: (prId: string) =>
      apiRequest(`/pull-requests/${prId}/review`, {
        method: "POST",
        body: JSON.stringify({ decision, comment: comment.trim() || null }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pull-requests"] });
      queryClient.invalidateQueries({ queryKey: ["pull-request-detail", activePrId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      queryClient.invalidateQueries({ queryKey: ["change-requests"] });
      setComment("");
      pushToast({
        title: `Human review recorded (${decision.replace("_", " ")})`,
        tone: decision === "approved" ? "success" : "info",
      });
    },
    onError: (err) => {
      pushToast({
        title: "Review submission failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const syncMutation = useMutation({
    mutationFn: (prId: string) =>
      apiRequest<PullRequestSyncResponse>(`/pull-requests/${prId}/sync`, { method: "POST" }),
    onSuccess: (res) => {
      setSyncedComments(res.review_comments);
      queryClient.invalidateQueries({ queryKey: ["pull-requests"] });
      queryClient.invalidateQueries({ queryKey: ["pull-request-detail", res.pull_request.id] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      pushToast({
        title:
          res.invalidated_approvals_count > 0
            ? `Synced PR #${res.pull_request.pr_number} (${res.invalidated_approvals_count} stale approval invalidated)`
            : `Synced PR #${res.pull_request.pr_number} (${res.pull_request.status})`,
        tone: res.invalidated_approvals_count > 0 ? "info" : "success",
      });
    },
    onError: (err) => {
      pushToast({
        title: "GitHub PR sync failed",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const handleReviewSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!activePrId) return;
    reviewMutation.mutate(activePrId);
  };

  const detail = detailQuery.data;
  const activeValidApproval = detail?.approvals.find(
    (a) => a.is_valid && a.decision === "approved" && a.reviewed_commit_sha === detail.head_commit_sha
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Pull Requests & Human Review</h1>
          <p className="text-sm text-ink-muted">
            Inspect verified frontend transformations, test reports, visual diffs, and issue SHA-bound human approvals.
          </p>
        </div>
        <Badge tone="accent" className="font-mono">
          automatic_merge = false (Human Gate Enforced)
        </Badge>
      </div>

      {prsQuery.isLoading ? (
        <Skeleton className="h-64" />
      ) : !prsQuery.data?.length ? (
        <EmptyState
          title="No pull requests created yet"
          description="Execute a frontend transformation cycle on the Transformations page, run tests/visual checks, and click Create Pull Request."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Left column: PR list */}
          <Card className="lg:col-span-1">
            <CardHeader>
              <CardTitle>GitHub Pull Requests ({prsQuery.data.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {prsQuery.data.map((pr) => {
                const isSelected = pr.id === activePrId;
                const approvedForHead = pr.approvals.some(
                  (a) => a.is_valid && a.decision === "approved" && a.reviewed_commit_sha === pr.head_commit_sha
                );
                return (
                  <button
                    key={pr.id}
                    type="button"
                    onClick={() => {
                      setSelectedPrId(pr.id);
                      setSelectedFileChangeId(null);
                      setSyncedComments([]);
                    }}
                    className={`w-full rounded-md border p-3 text-left text-xs transition ${
                      isSelected ? "border-accent bg-blue-50/70" : "border-border bg-surface hover:bg-surface-subtle"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-mono font-semibold text-ink">
                        <GitPullRequest className="h-3.5 w-3.5 text-accent" aria-hidden="true" />#{pr.pr_number}
                      </span>
                      <Badge
                        tone={
                          pr.status === "merged"
                            ? "success"
                            : approvedForHead
                              ? "accent"
                              : "warning"
                        }
                      >
                        {pr.status}
                      </Badge>
                    </div>
                    <p className="mt-1 font-semibold text-ink">{pr.title}</p>
                    <p className="mt-1 truncate font-mono text-[11px] text-ink-muted">
                      {pr.branch_name} &rarr; {pr.base_branch}
                    </p>
                    <div className="mt-2 flex items-center justify-between text-[11px] text-ink-muted">
                      <span>SHA: {pr.head_commit_sha.slice(0, 7)}</span>
                      <span>Risk: {pr.risk_assessment}</span>
                    </div>
                  </button>
                );
              })}
            </CardContent>
          </Card>

          {/* Right 2 columns: PR Detail & SHA-Bound Approval Gate */}
          <div className="space-y-4 lg:col-span-2">
            {detailQuery.isLoading ? (
              <Skeleton className="h-80" />
            ) : detail ? (
              <>
                <Card>
                  <CardHeader className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <CardTitle className="flex items-center gap-2">
                        <span>#{detail.pr_number}</span>
                        <span>{detail.title}</span>
                      </CardTitle>
                      <p className="mt-1 font-mono text-xs text-ink-muted">
                        {detail.branch_name} &rarr; {detail.base_branch} | Head SHA:{" "}
                        <span className="text-ink">{detail.head_commit_sha}</span>
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={activeValidApproval ? "success" : "warning"}>
                        {activeValidApproval ? "Approved (SHA Verified)" : "Pending SHA Approval"}
                      </Badge>
                      <Badge tone="neutral">mergeable: {detail.mergeable_state}</Badge>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={syncMutation.isPending}
                        onClick={() => syncMutation.mutate(detail.id)}
                      >
                        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                        {syncMutation.isPending ? "Syncing..." : "Sync GitHub Status"}
                      </Button>
                      <a
                        href={detail.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-surface-subtle"
                      >
                        GitHub
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-5 text-xs">
                    {/* Summary KPI Strip */}
                    <div className="grid gap-3 sm:grid-cols-3">
                      <div className="rounded-md border border-border p-3">
                        <p className="font-semibold uppercase tracking-wide text-ink-muted">Changed Files</p>
                        <p className="mt-1 text-lg font-semibold text-ink">{detail.changed_files_summary.length}</p>
                        <p className="text-ink-muted">Risk assessment: {detail.risk_assessment.toUpperCase()}</p>
                      </div>
                      <div className="rounded-md border border-border p-3">
                        <p className="font-semibold uppercase tracking-wide text-ink-muted">Automated Tests</p>
                        <p className="mt-1 text-lg font-semibold text-ink">
                          {detail.test_summary.passed_runs ?? 0} / {detail.test_summary.total_runs ?? 0} passed
                        </p>
                        <p className="text-ink-muted">
                          {detail.test_summary.all_passed ? "All executed suites passed" : "Check test evidence"}
                        </p>
                      </div>
                      <div className="rounded-md border border-border p-3">
                        <p className="font-semibold uppercase tracking-wide text-ink-muted">Visual Regression</p>
                        <p className="mt-1 text-lg font-semibold text-ink">
                          {detail.visual_summary.passed_viewports ?? 0} / {detail.visual_summary.total_viewports ?? 0}{" "}
                          viewports
                        </p>
                        <p className="text-ink-muted">
                          {detail.visual_summary.all_passed ? "Desktop, Tablet & Mobile clear" : "Needs inspection"}
                        </p>
                      </div>
                    </div>

                    {/* PR Description Markdown Preview */}
                    <div className="rounded-md border border-border bg-surface-subtle p-3">
                      <h3 className="mb-1.5 font-semibold uppercase tracking-wide text-ink-muted">
                        Review &amp; Reporting Agent Summary
                      </h3>
                      <pre className="max-h-56 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-ink">
                        {detail.description}
                      </pre>
                    </div>

                    {/* Diff Inspection */}
                    {detail.file_changes.length ? (
                      <div className="space-y-2 rounded-md border border-border p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="font-semibold uppercase tracking-wide text-ink-muted">
                            Frontend Diff Inspection
                          </h3>
                          <div className="flex flex-wrap gap-1.5">
                            {detail.file_changes.map((fc) => {
                              const active = (selectedFileChangeId || detail.file_changes[0].id) === fc.id;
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
                            detail.file_changes.find((f) => f.id === selectedFileChangeId) ?? detail.file_changes[0];
                          return (
                            <CodeDiffViewer
                              filePath={activeFc.file_path}
                              original={activeFc.original_content}
                              modified={activeFc.modified_content}
                            />
                          );
                        })()}
                      </div>
                    ) : null}
                  </CardContent>
                </Card>

                {/* SHA-Bound Human Approval Gate */}
                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                      <ShieldCheck className="h-4 w-4 text-accent" aria-hidden="true" />
                      SHA-Bound Human Approval Gate
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4 text-xs">
                    <div className="rounded-md border border-blue-200 bg-blue-50/70 p-3 text-ink">
                      Every approval binds cryptographically in audit records to head commit{" "}
                      <code className="font-mono font-semibold">{detail.head_commit_sha}</code>. Pushing new commits or
                      running another transformation cycle automatically invalidates prior approvals.
                    </div>

                    {/* Approval History */}
                    <div className="space-y-2">
                      <h3 className="font-semibold uppercase tracking-wide text-ink-muted">
                        Recorded Human Decisions ({detail.approvals.length})
                      </h3>
                      {!detail.approvals.length ? (
                        <p className="text-ink-muted">No human review decisions submitted for this pull request yet.</p>
                      ) : (
                        <div className="divide-y divide-border rounded-md border border-border">
                          {detail.approvals.map((appr) => (
                            <div
                              key={appr.id}
                              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
                            >
                              <div className="space-y-0.5">
                                <div className="flex items-center gap-2">
                                  {appr.decision === "approved" ? (
                                    <CheckCircle2 className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                                  ) : appr.decision === "rejected" ? (
                                    <XCircle className="h-3.5 w-3.5 text-danger" aria-hidden="true" />
                                  ) : (
                                    <ShieldAlert className="h-3.5 w-3.5 text-amber-600" aria-hidden="true" />
                                  )}
                                  <span className="font-semibold capitalize text-ink">
                                    {appr.decision.replace("_", " ")}
                                  </span>
                                  <code className="font-mono text-[11px] text-ink-muted">
                                    SHA: {appr.reviewed_commit_sha.slice(0, 10)}
                                  </code>
                                </div>
                                {appr.comment ? <p className="text-ink-muted">{appr.comment}</p> : null}
                              </div>
                              <Badge tone={appr.is_valid ? "success" : "danger"}>
                                {appr.is_valid ? "Valid for SHA" : "Invalidated (Stale SHA)"}
                              </Badge>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Submit Human Review Form */}
                    <form onSubmit={handleReviewSubmit} className="space-y-3 border-t border-border pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <label htmlFor="review-decision" className="font-semibold text-ink">
                          Submit Human Review Decision
                        </label>
                        {!canApprove ? (
                          <Badge tone="warning">Reviewer role required (Developers cannot self-approve)</Badge>
                        ) : null}
                      </div>
                      <div className="grid gap-3 sm:grid-cols-3">
                        <select
                          id="review-decision"
                          value={decision}
                          onChange={(e) =>
                            setDecision(e.target.value as "approved" | "changes_requested" | "rejected")
                          }
                          disabled={!canApprove || detail.status === "merged"}
                          className="rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        >
                          <option value="approved">Approve commit {detail.head_commit_sha.slice(0, 7)}</option>
                          <option value="changes_requested">Request Changes</option>
                          <option value="rejected">Reject Pull Request</option>
                        </select>
                        <input
                          type="text"
                          value={comment}
                          onChange={(e) => setComment(e.target.value)}
                          placeholder="Review feedback or verification notes..."
                          aria-label="Review comment"
                          disabled={!canApprove || detail.status === "merged"}
                          className="rounded-md border border-border bg-surface px-3 py-2 text-xs sm:col-span-2"
                        />
                      </div>
                      <Button
                        type="submit"
                        disabled={!canApprove || detail.status === "merged" || reviewMutation.isPending}
                      >
                        {reviewMutation.isPending ? "Recording Decision..." : "Submit Human Review"}
                      </Button>
                    </form>

                    {/* Synced GitHub Review Comments */}
                    {syncedComments.length ? (
                      <div className="space-y-2 border-t border-border pt-3">
                        <h3 className="flex items-center gap-1.5 font-semibold uppercase tracking-wide text-ink-muted">
                          <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                          Synced GitHub Review Comments ({syncedComments.length})
                        </h3>
                        <div className="space-y-2">
                          {syncedComments.map((c) => (
                            <div key={c.id} className="rounded border border-border p-2.5">
                              <div className="flex items-center justify-between text-[11px] text-ink-muted">
                                <span className="font-semibold text-ink">{c.author ?? "reviewer"}</span>
                                {c.path ? <code className="font-mono">{c.path}</code> : null}
                              </div>
                              <p className="mt-1 text-ink">{c.body}</p>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
