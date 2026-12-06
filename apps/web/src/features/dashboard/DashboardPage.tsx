import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Clock } from "lucide-react";
import { apiRequest } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { ErrorState, Skeleton } from "@/components/ui/States";
import type { BudgetAndHardeningStatus, DashboardSummary } from "@/types/api";

export function DashboardPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => apiRequest<DashboardSummary>("/analytics/dashboard"),
  });

  const budgetQuery = useQuery({
    queryKey: ["budget-status"],
    queryFn: () => apiRequest<BudgetAndHardeningStatus>("/analytics/budget"),
  });

  if (isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-64" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <Skeleton key={idx} className="h-24" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <ErrorState
        message={error instanceof Error ? error.message : "Failed to load dashboard summary"}
        onRetry={() => refetch()}
      />
    );
  }

  const metricCards = [
    { label: "Projects", value: String(data.projects_count), meta: `${data.policies_confirmed_count} policy-confirmed` },
    { label: "Teams & Members", value: `${data.teams_count} / ${data.members_count}`, meta: "Org-scoped RBAC" },
    { label: "Audit Events", value: String(data.audit_events_count), meta: "Recorded in PostgreSQL" },
    { label: "Connected Repositories", value: String(data.connected_repositories_count), meta: "Phase 2 module" },
    { label: "Indexed Components", value: String(data.indexed_components_count), meta: "Phase 3 module" },
    { label: "Active Transformations", value: String(data.active_transformations_count), meta: "Phase 5–6 module" },
    { label: "Pending Approvals", value: String(data.pending_approvals_count), meta: "Phase 8 module" },
    {
      label: "Test Success Rate",
      value: data.test_success_rate !== null ? `${data.test_success_rate}%` : "N/A",
      meta: data.model_cost_usd !== null ? `$${data.model_cost_usd.toFixed(2)} model spend` : "No runs recorded",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Organization Overview</h1>
          <p className="text-sm text-ink-muted">
            Live metrics queried from your isolated organization workspace.
          </p>
        </div>
        <div className="flex gap-2">
          <Link to="/projects">
            <Button size="sm">
              Manage Projects
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </Link>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {metricCards.map((card) => (
          <Card key={card.label}>
            <CardContent className="pt-4">
              <p className="text-xs font-medium text-ink-muted">{card.label}</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-ink">{card.value}</p>
              <p className="mt-1 text-xs text-ink-muted">{card.meta}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Platform Module Readiness</CardTitle>
        </CardHeader>
        <CardContent className="divide-y divide-border p-0">
          {data.module_statuses.map((mod) => (
            <div key={mod.module} className="flex flex-col justify-between gap-2 px-5 py-3.5 sm:flex-row sm:items-center">
              <div className="flex items-start gap-3">
                {mod.available ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
                ) : (
                  <Clock className="mt-0.5 h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />
                )}
                <div>
                  <p className="text-sm font-medium text-ink">{mod.module}</p>
                  <p className="text-xs text-ink-muted">{mod.detail}</p>
                </div>
              </div>
              <Badge tone={mod.available ? "success" : "neutral"} className="self-start font-mono sm:self-center">
                {mod.phase}: {mod.available ? "Operational" : "Pending"}
              </Badge>
            </div>
          ))}
        </CardContent>
      </Card>

      {budgetQuery.data ? (
        <Card>
          <CardHeader>
            <CardTitle>Enterprise Hardening &amp; Budget Controls</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5 rounded-md border border-border p-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-ink-muted">Monthly LLM Token Budget</span>
                  <span className="font-mono font-semibold text-ink">
                    {budgetQuery.data.monthly_tokens_used.toLocaleString()} /{" "}
                    {budgetQuery.data.monthly_token_budget.toLocaleString()} ({budgetQuery.data.token_utilization_pct}
                    %)
                  </span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-surface-subtle">
                  <div
                    className="h-full bg-accent"
                    style={{ width: `${Math.min(budgetQuery.data.token_utilization_pct, 100)}%` }}
                  />
                </div>
              </div>

              <div className="space-y-1.5 rounded-md border border-border p-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-ink-muted">Monthly Cost Guardrail (USD)</span>
                  <span className="font-mono font-semibold text-ink">
                    ${budgetQuery.data.monthly_cost_usd_used.toFixed(4)} / $
                    {budgetQuery.data.monthly_cost_budget_usd.toFixed(2)} ({budgetQuery.data.cost_utilization_pct}%)
                  </span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-surface-subtle">
                  <div
                    className="h-full bg-success"
                    style={{ width: `${Math.min(budgetQuery.data.cost_utilization_pct, 100)}%` }}
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <Badge tone="accent" className="font-mono">
                RLS Policies Defined: {budgetQuery.data.rls_policies_count} (
                {budgetQuery.data.rls_dialect_active ? "PostgreSQL Enforced" : "App-Scoped Fallback"})
              </Badge>
              <Badge tone="success" className="font-mono">
                Prometheus {budgetQuery.data.prometheus_metrics_path}
              </Badge>
              <Badge tone={budgetQuery.data.otel_configured ? "success" : "neutral"} className="font-mono">
                OTel: {budgetQuery.data.otel_configured ? "Exporting" : "Trace Headers Active"}
              </Badge>
              <Badge tone={budgetQuery.data.langfuse_configured ? "success" : "neutral"} className="font-mono">
                Langfuse: {budgetQuery.data.langfuse_configured ? "Connected" : "Ready"}
              </Badge>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
