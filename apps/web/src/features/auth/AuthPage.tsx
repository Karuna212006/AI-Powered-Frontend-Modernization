import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Activity, AlertCircle } from "lucide-react";
import { apiRequest, ApiError } from "@/api/client";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { useAuthStore } from "@/stores/authStore";
import type { AuthTokenResponse } from "@/types/api";

export function AuthPage() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);

  const authMutation = useMutation({
    mutationFn: async () => {
      if (mode === "login") {
        return apiRequest<AuthTokenResponse>("/auth/login", {
          method: "POST",
          skipAuth: true,
          body: JSON.stringify({ email, password }),
        });
      }
      return apiRequest<AuthTokenResponse>("/auth/register", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({
          email,
          password,
          full_name: fullName,
          organization_name: organizationName,
        }),
      });
    },
    onSuccess: (data) => {
      setErrorMsg(null);
      setSession(data);
      navigate("/", { replace: true });
    },
    onError: (err) => {
      setErrorMsg(err instanceof ApiError ? err.message : "Authentication failed");
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    authMutation.mutate();
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-12">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-white">
            <Activity className="h-5 w-5" aria-hidden="true" />
          </div>
          <h1 className="mt-3 text-xl font-semibold tracking-tight text-ink">
            Enterprise Frontend Transformation Platform
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            Governed AI-assisted frontend modernization with human-in-the-loop review
          </p>
        </div>

        <Card>
          <CardHeader className="flex items-center justify-between">
            <CardTitle>{mode === "login" ? "Sign in to your workspace" : "Create workspace account"}</CardTitle>
            <div className="flex rounded-md border border-border bg-surface-subtle p-0.5 text-xs">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setErrorMsg(null);
                }}
                className={`rounded px-2.5 py-1 font-medium ${
                  mode === "login" ? "bg-surface text-ink shadow-sm" : "text-ink-muted"
                }`}
              >
                Sign in
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setErrorMsg(null);
                }}
                className={`rounded px-2.5 py-1 font-medium ${
                  mode === "register" ? "bg-surface text-ink shadow-sm" : "text-ink-muted"
                }`}
              >
                Register
              </button>
            </div>
          </CardHeader>

          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {errorMsg ? (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{errorMsg}</span>
                </div>
              ) : null}

              {mode === "register" ? (
                <>
                  <div>
                    <label htmlFor="auth-full-name" className="block text-sm font-medium text-ink">
                      Full Name
                    </label>
                    <input
                      id="auth-full-name"
                      type="text"
                      required
                      minLength={2}
                      autoComplete="name"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Ada Lovelace"
                      className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
                    />
                  </div>
                  <div>
                    <label htmlFor="auth-org-name" className="block text-sm font-medium text-ink">
                      Organization Name
                    </label>
                    <span id="auth-org-hint" className="block text-xs text-ink-muted">
                      Creates your initial isolated tenant as Organization Owner.
                    </span>
                    <input
                      id="auth-org-name"
                      type="text"
                      required
                      minLength={2}
                      aria-describedby="auth-org-hint"
                      value={organizationName}
                      onChange={(e) => setOrganizationName(e.target.value)}
                      placeholder="Acme Engineering"
                      className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
                    />
                  </div>
                </>
              ) : null}

              <div>
                <label htmlFor="auth-email" className="block text-sm font-medium text-ink">
                  Work Email
                </label>
                <span id="auth-email-hint" className="block text-xs text-ink-muted">
                  Format: name@company.com
                </span>
                <input
                  id="auth-email"
                  type="email"
                  required
                  autoComplete="email"
                  aria-describedby="auth-email-hint"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="engineer@company.com"
                  className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="auth-password" className="block text-sm font-medium text-ink">
                  Password
                </label>
                <span id="auth-password-hint" className="block text-xs text-ink-muted">
                  Minimum 8 characters.
                </span>
                <input
                  id="auth-password"
                  type="password"
                  required
                  minLength={8}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  aria-describedby="auth-password-hint"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
                />
              </div>

              <Button type="submit" className="w-full" disabled={authMutation.isPending}>
                {authMutation.isPending
                  ? "Authenticating..."
                  : mode === "login"
                    ? "Sign in"
                    : "Create account & organization"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
