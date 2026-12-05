import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, ShieldAlert, ShieldCheck } from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent } from "@/components/ui/Card";
import { ModalDialog } from "@/components/ui/Dialog";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToastStore } from "@/components/ui/Toast";
import type { PaginatedResponse, ProjectRead } from "@/types/api";

export function ProjectsPage() {
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [framework, setFramework] = useState("react-ts-vite");

  const queryClient = useQueryClient();
  const pushToast = useToastStore((s) => s.push);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiRequest<PaginatedResponse<ProjectRead>>("/projects?limit=50&offset=0"),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest<ProjectRead>("/projects", {
        method: "POST",
        body: JSON.stringify({
          name,
          description: description.trim() || null,
          default_framework: framework,
        }),
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      setCreateOpen(false);
      setName("");
      setDescription("");
      pushToast({ title: `Project "${created.name}" created`, tone: "success" });
    },
    onError: (err) => {
      pushToast({
        title: "Unable to create project",
        description: err instanceof ApiError ? err.message : "Unexpected error",
        tone: "error",
      });
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    createMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Projects</h1>
          <p className="text-sm text-ink-muted">
            Only projects you are authorized to access in the active organization are shown.
          </p>
        </div>
        <Button onClick={() => setCreateOpen(true)}>
          <FolderPlus className="h-4 w-4" aria-hidden="true" />
          New Project
        </Button>
      </div>

      {isLoading ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      ) : error ? (
        <ErrorState
          message={error instanceof Error ? error.message : "Failed to load projects"}
          onRetry={() => refetch()}
        />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No authorized projects yet"
          description="Create a project to configure its frontend-only path enforcement policy and team access."
          action={
            <Button onClick={() => setCreateOpen(true)}>
              <FolderPlus className="h-4 w-4" aria-hidden="true" />
              Create first project
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {data.items.map((project) => (
            <Link key={project.id} to={`/projects/${project.id}`} className="group block">
              <Card className="h-full transition-colors group-hover:border-accent">
                <CardContent className="flex h-full flex-col justify-between pt-5">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="text-base font-semibold text-ink group-hover:text-accent">
                        {project.name}
                      </h2>
                      <Badge tone="neutral" className="font-mono">
                        {project.default_framework}
                      </Badge>
                    </div>
                    <p className="mt-1 font-mono text-xs text-ink-muted">{project.slug}</p>
                    <p className="mt-2 line-clamp-2 text-sm text-ink-muted">
                      {project.description || "No description provided."}
                    </p>
                  </div>
                  <div className="mt-4 flex items-center justify-between border-t border-border pt-3 text-xs">
                    <span className="font-mono text-ink-muted">Role: {project.effective_role}</span>
                    {project.policy_confirmed ? (
                      <Badge tone="success">
                        <ShieldCheck className="mr-1 h-3 w-3" aria-hidden="true" />
                        Policy Confirmed
                      </Badge>
                    ) : (
                      <Badge tone="warning">
                        <ShieldAlert className="mr-1 h-3 w-3" aria-hidden="true" />
                        Policy Pending
                      </Badge>
                    )}
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}

      <ModalDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Frontend Transformation Project"
        description="A default frontend-only security policy is initialized automatically."
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="proj-name" className="block text-sm font-medium text-ink">
              Project Name
            </label>
            <input
              id="proj-name"
              type="text"
              required
              minLength={2}
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Customer Portal Web"
              className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="proj-framework" className="block text-sm font-medium text-ink">
              Primary Framework Adapter
            </label>
            <select
              id="proj-framework"
              value={framework}
              onChange={(e) => setFramework(e.target.value)}
              className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
            >
              <option value="react-ts-vite">React + TypeScript + Vite (Initial Support)</option>
            </select>
          </div>

          <div>
            <label htmlFor="proj-desc" className="block text-sm font-medium text-ink">
              Description
            </label>
            <textarea
              id="proj-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Scope and target frontend application details..."
              className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Creating..." : "Create Project"}
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
