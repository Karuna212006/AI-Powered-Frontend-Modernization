import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { Toaster } from "@/components/ui/Toast";
import { AuthPage } from "@/features/auth/AuthPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { GovernancePage } from "@/features/governance/GovernancePage";
import { ProjectDetailPage } from "@/features/projects/ProjectDetailPage";
import { ProjectsPage } from "@/features/projects/ProjectsPage";
import { ModuleRoadmapPage } from "@/features/upcoming/ModuleRoadmapPage";
import { useAuthStore } from "@/stores/authStore";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
    },
  },
});

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const accessToken = useAuthStore((s) => s.accessToken);
  if (!accessToken) {
    return <Navigate to="/auth" replace />;
  }
  return <>{children}</>;
}

export function AppRoutes() {
  const accessToken = useAuthStore((s) => s.accessToken);

  return (
    <Routes>
      <Route path="/auth" element={accessToken ? <Navigate to="/" replace /> : <AuthPage />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <AppShell />
          </ProtectedRoute>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="projects/:projectId" element={<ProjectDetailPage />} />
        <Route path="governance" element={<GovernancePage />} />
        <Route
          path="repositories"
          element={
            <ModuleRoadmapPage
              title="Repository Management"
              phase="Phase 2"
              summary="Connect GitHub App installations, scan accessible repositories, and manage isolated workspace snapshots."
              requirements={[
                "GitHub App authentication with short-lived installation tokens",
                "Default branch, commit SHA, and branch metadata retrieval",
                "Ephemeral isolated repository cloning",
              ]}
            />
          }
        />
        <Route
          path="components"
          element={
            <ModuleRoadmapPage
              title="Component Explorer"
              phase="Phase 3"
              summary="Inspect AST-discovered React + TypeScript components, props interfaces, hooks, and dependency graphs."
              requirements={[
                "Framework adapter detection (React, TypeScript, Vite)",
                "AST component, props, usage, and test mapping",
                "Interactive dependency graph visualization",
              ]}
            />
          }
        />
        <Route
          path="figma"
          element={
            <ModuleRoadmapPage
              title="Figma Integration"
              phase="Phase 4"
              summary="Connect authorized Figma workspaces, select frames/nodes, and extract design tokens and layout specifications."
              requirements={[
                "Official Figma API + Figma MCP tool integration",
                "Color, typography, spacing, and variable token extraction",
                "Design-to-component mapping confidence checks",
              ]}
            />
          }
        />
        <Route
          path="transformations"
          element={
            <ModuleRoadmapPage
              title="Transformation Workspace"
              phase="Phases 5–7"
              summary="Orchestrate multi-agent AST transformations, sandboxed builds/tests, and visual screenshot comparisons across up to 3 bounded cycles."
              requirements={[
                "Temporal durable workflow + 8 specialized Pydantic agents",
                "gVisor/Docker sandbox + frontend-only Git diff gate",
                "Monaco diff viewer, test reports, and responsive visual comparison",
              ]}
            />
          }
        />
        <Route
          path="pull-requests"
          element={
            <ModuleRoadmapPage
              title="Pull Requests & Human Approval"
              phase="Phase 8"
              summary="Review validated frontend branches, inspect test & visual evidence, and approve or request changes bound to exact commit SHAs."
              requirements={[
                "Automated GitHub PR generation with evidence summary",
                "SHA-bound mandatory human approval gate",
                "Reviewer feedback cycle synchronization",
              ]}
            />
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
        <Toaster />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
