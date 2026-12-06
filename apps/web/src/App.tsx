import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { Toaster } from "@/components/ui/Toast";
import { AuthPage } from "@/features/auth/AuthPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { ComponentsPage } from "@/features/components/ComponentsPage";
import { FigmaPage } from "@/features/figma/FigmaPage";
import { GovernancePage } from "@/features/governance/GovernancePage";
import { ProjectDetailPage } from "@/features/projects/ProjectDetailPage";
import { ProjectsPage } from "@/features/projects/ProjectsPage";
import { RepositoriesPage } from "@/features/repositories/RepositoriesPage";
import { TransformationsPage } from "@/features/transformations/TransformationsPage";
import { ModuleRoadmapPage } from "@/features/upcoming/ModuleRoadmapPage";
import { useAuthStore } from "@/stores/authStore";

export const queryClient = new QueryClient({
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
        <Route path="repositories" element={<RepositoriesPage />} />
        <Route path="components" element={<ComponentsPage />} />
        <Route path="figma" element={<FigmaPage />} />
        <Route path="transformations" element={<TransformationsPage />} />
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
