# System Architecture

## 1. Architectural Style: Modular Monolith Control Plane + Isolated Execution Plane

The platform separates **Control Plane** responsibilities (identity, multi-tenancy, policies, API, workflow orchestration state, GitHub App credentials) from **Execution Plane** responsibilities (cloning untrusted repositories, running TypeScript AST tools, running `npm install`/`build`/`test`, capturing Playwright screenshots).

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                           CLIENT LAYER (apps/web)                        │
│   React + TypeScript + Vite + Tailwind + TanStack Query + Zustand       │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ HTTPS / REST (/api/v1) + SSE
┌──────────────────────────────────▼──────────────────────────────────────┐
│                       CONTROL PLANE (apps/api)                          │
│  FastAPI Modular Monolith (Typed Domain Modules & Service Contracts)    │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────────┐  │
│  │ Auth & RBAC  │ │ Orgs & Teams │ │   Projects   │ │ Policy Engine  │  │
│  └──────────────┘ └──────────────┘ └──────────────┘ └────────────────┘  │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────────┐  │
│  │ GitHub App   │ │ Repo Intel   │ │ Req & Figma  │ │ Audit & OTel   │  │
│  └──────────────┘ └──────────────┘ └──────────────┘ └────────────────┘  │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐                     │
│  │ MCP Gateway  │ │ Agent Orch   │ │ PR & Review  │                     │
│  └──────────────┘ └──────────────┘ └──────────────┘                     │
└──────────┬───────────────────────┬──────────────────────┬───────────────┘
           │                       │                      │
           ▼                       ▼                      ▼
    PostgreSQL (State)       Redis (Cache/RL)       Temporal (Workflows)
                                                          │
┌─────────────────────────────────────────────────────────▼───────────────┐
│                   ISOLATED EXECUTION PLANE (Workers)                    │
│  gVisor / Disposable Docker Containers (No Host Socket, No Secrets)     │
│  - AST Parser (TypeScript Compiler API / ts-morph)                      │
│  - Code Transformer (ts-morph / jscodeshift)                            │
│  - Test & Visual Runner (tsc, ESLint, Vitest, Playwright, Storybook)    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Logical Module Boundaries (20 Core Modules)

1. **Authentication & Authorization (`auth`)**: Password hashing, JWT access/refresh tokens, session revocation, server-side RBAC dependencies.
2. **Organization & Team Management (`organizations`, `teams`)**: Tenant root entities, team membership, role assignments.
3. **Project Management (`projects`)**: Project lifecycle, project members, path-enforcement policies, repository links.
4. **GitHub Integration (`integrations.github`)**: GitHub App JWT signing, installation token minting (never leaked to sandboxes), branch/PR operations.
5. **Repository Ingestion (`repositories`)**: Ephemeral workspace cloning, commit SHA pinning, file inventory metadata.
6. **Repository Intelligence (`repo_intel`)**: Framework adapter dispatch, framework/package manager/CSS/test detection.
7. **Component Discovery (`components`)**: AST-derived components, props interfaces, hooks, imports, consumer graphs.
8. **Figma Integration (`integrations.figma`)**: OAuth/API client, frame/node metadata, color/typography/spacing token extraction.
9. **Requirement Processing (`requirements`)**: Natural-language + Figma structuring, ambiguity & conflict detection.
10. **Impact Analysis (`impact`)**: Graph traversal over component dependencies and usages to identify blast radius.
11. **Transformation Planning (`planning`)**: Ordered AST/file modification plans checked against project policies.
12. **AI Agent Runtime (`agents`)**: 8 specialized Pydantic-typed agents coordinated via LiteLLM model gateway.
13. **MCP Gateway (`mcp`)**: Policy-checked, schema-validated tool router for GitHub, Repo Analysis, Figma, Transformation, Testing, and Review MCP modules.
14. **Code Transformation (`transformation`)**: AST-first edits (`ts-morph`, `jscodeshift`) inside isolated workspaces.
15. **Sandbox Management (`sandbox`)**: Disposable container lifecycle with CPU/memory/PID/network limits and gVisor runtime.
16. **Testing Engine (`testing`)**: TypeScript check, ESLint, production build, Vitest/RTL, Playwright, Storybook, Axe accessibility.
17. **Visual Comparison (`visual`)**: Multi-viewport screenshot capture, pixel diff, layout metrics, Figma comparison.
18. **Pull Request Management (`pull_requests`)**: Dedicated branch commits, PR creation, status/conflict synchronization.
19. **Human Approval (`approvals`)**: SHA-bound human review, approval, and rejection state machine.
20. **Audit & Observability (`audit`, `observability`)**: Immutable audit trail, security violation records, OpenTelemetry, Prometheus, Langfuse.

---

## 3. Framework Adapter Architecture

To avoid coupling core workflows to React/Vite, repository analysis and validation interact exclusively with a typed `FrameworkAdapter` contract:

- **`FrameworkAdapter` (Interface)**:
  - `detect(repo_root) -> FrameworkDetectionResult`
  - `discover_components(repo_root) -> list[DiscoveredComponent]`
  - `build_dependency_graph(components) -> DependencyGraph`
  - `run_validation_commands(sandbox, profile) -> ValidationCommands`
- **Initial Implementation**: `ReactTypeScriptViteAdapter` (Phase 3)
- **Future Extensions**: `NextJsAdapter`, `VueAdapter`, `AngularAdapter`

---

## 4. Module Dependency Rules

- `api/v1/*` routes call `modules/*/service.py` — never raw database queries in route handlers.
- Domain modules communicate via typed Pydantic schemas or service interfaces; cross-tenant access requires explicit `(organization_id, user_id)` verification.
- Sandboxes and AI agents never receive GitHub App private keys, installation tokens, or production DB credentials.
