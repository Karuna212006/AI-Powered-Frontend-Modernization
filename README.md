# AI-Powered Enterprise Frontend Transformation Platform

An enterprise-grade platform that automates frontend component modifications in existing software applications using specialized AI agents, Model Context Protocol (MCP) servers, AST-based repository intelligence, durable Temporal workflows, sandboxed execution, automated testing, visual regression validation, and human-in-the-loop GitHub pull requests.

> **Current Build Phase:** Phase 0 (Planning & Documentation) & Phase 1 (Platform Foundation)
> **Live Progress Tracker:** See [PROJECT_CHECKLIST.md](./PROJECT_CHECKLIST.md) for module-by-module implementation status, test evidence, and architectural decisions.

---

## 1. Platform Workflow & Lifecycle

```
Developer Request (Natural Language + Optional Figma Frame/Node)
  │
  ▼
[1] Request Validation & Policy Check (Multi-tenant RBAC + Allowed Paths)
  │
  ▼
[2] Repository Ingestion & Intelligence (GitHub App Clone + AST Component Graph)
  │
  ▼
[3] Requirement Understanding & Impact Analysis (Spec + Figma Tokens + Affected Graph)
  │
  ▼
[4] Transformation Planning (Structured Plan Validated Against Project Policies)
  │
  ▼
[5] Bounded Transformation Loop (Up to 3 Configurable Cycles)
  │   ├─ Isolated Sandbox (gVisor/Docker, No Secrets, Read-Only Outside Frontend Paths)
  │   ├─ Code Transformation Agent (ts-morph / jscodeshift AST + Design System Reuse)
  │   ├─ Frontend-Only Security Gate (Diff + Tree + Lockfile + Symlink Verification)
  │   ├─ Automated Testing (tsc, ESLint, Build, Vitest/RTL, Playwright, Axe A11y)
  │   └─ Visual Validation (Desktop / Tablet / Mobile Screenshots + Pixel/Layout Diff)
  │
  ▼
[6] GitHub Pull Request Creation (Diff, Test Report, Visual Evidence, Commit SHA)
  │
  ▼
[7] Mandatory Human Review & Approval (Bound to Exact Patch / Commit SHA)
```

### Bounded Transformation Cycles
- **Cycle 1:** Initial AST-aware component modification or creation against target specifications.
- **Cycle 2:** Automated refinement driven by type/lint/test failures, visual diffs, or reviewer feedback.
- **Cycle 3:** Final corrections and validation. If unresolved safely within budget/cycles, the workflow halts and requests developer intervention.

---

## 2. Core Architecture

The platform uses a **modular monolith control plane** (`apps/api`) paired with **independently deployable workers** for AST analysis, sandboxed execution, testing, and Temporal workflows, plus a **React + TypeScript enterprise web console** (`apps/web`).

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Web Console** | React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Zustand | Enterprise multi-tenant UI, Project & Governance console, Component Explorer, Diff & Visual Review |
| **Control Plane API** | Python, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic | REST API (`/api/v1/`), Auth & RBAC, Multi-tenant isolation, SSE progress, Policy engine |
| **Database & Cache** | PostgreSQL (UUID PKs, JSONB, RLS), Redis | Normalized relational state, session/rate-limit cache, tenant isolation |
| **Object Storage** | S3-compatible / MinIO | Patches, build logs, Playwright/Storybook artifacts, visual screenshots |
| **AST & Code Engine** | TypeScript Compiler API, `ts-morph`, `jscodeshift` | Framework adapter detection, component/props/dependency graph, safe structural transforms |
| **Agents & MCP** | LiteLLM gateway, Controlled Agent Orchestrator, Isolated MCP Modules | Specialized bounded agents (Analysis, Req, Impact, Plan, Transform, Test, Visual, Review) |
| **Workflows** | Temporal | Durable long-running transformation state machine with budgets & retries |
| **Isolation & Ops** | Docker, gVisor (`runsc`), Prometheus, Grafana, OpenTelemetry, Langfuse | Untrusted repo execution isolation, metrics, tracing, LLM observability |

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed module boundaries, dependency rules, and framework adapter design.

---

## 3. Repository Structure

```text
.
├── apps/
│   ├── api/                  # FastAPI control plane (modular monolith)
│   │   ├── app/
│   │   │   ├── core/         # Config, security, DB, Redis, logging, middleware
│   │   │   ├── modules/      # Bounded domain modules (auth, orgs, teams, projects, audit...)
│   │   │   └── api/v1/       # Versioned REST router
│   │   ├── alembic/          # PostgreSQL database migrations
│   │   └── tests/            # Pytest unit & integration tests
│   └── web/                  # React + TypeScript + Vite enterprise SaaS UI
│       ├── src/
│       │   ├── api/          # Typed API client & TanStack Query hooks
│       │   ├── components/   # Design system UI primitives & layout shell
│       │   ├── features/     # Auth, Dashboard, Projects, Governance, Workspaces
│       │   └── stores/       # Zustand client auth/org context state
│       └── tests/            # Vitest + React Testing Library tests
├── packages/                 # Shared tooling (AST analyzer / MCP servers in Phase 3-5)
├── docs/                     # Extended technical documentation
├── docker-compose.yml        # Local PostgreSQL, Redis, MinIO, API & Web stack
├── .env.example              # Environment variable template (never commit .env)
├── README.md                 # Platform overview & workflow monitor
├── ARCHITECTURE.md           # System architecture & module boundaries
├── DATABASE_SCHEMA.md        # Normalized PostgreSQL schema specification
├── SECURITY.md               # Multi-tenant isolation, GitHub App & frontend-only enforcement
├── DEVELOPMENT_GUIDE.md      # Local setup, testing & contribution workflow
└── PROJECT_CHECKLIST.md      # Live phase-by-phase implementation & verification tracker
```

---

## 4. Multi-Tenant Hierarchy & Roles

```text
Organization
  ├── Teams
  ├── Users
  ├── Projects
  │   ├── Connected Repositories (Phase 2)
  │   ├── Component Inventory (Phase 3)
  │   ├── Transformation Requests (Phase 4–6)
  │   ├── Execution History & Approvals (Phase 7–8)
  │   └── Project Policies (Allowed/Restricted Paths)
  └── Audit Logs & Security Events
```

**Supported RBAC Roles:**
- `organization_owner` — Full organization billing, membership, policies, and project administration
- `organization_admin` — Manage teams, users, projects, and governance settings
- `project_admin` — Configure repository connections, path policies, and project members
- `developer` — Request transformations, inspect diffs/tests, collaborate on changes
- `reviewer` — Inspect diffs/screenshots/evidence, approve or request modifications on PRs
- `viewer` — Read-only access to authorized project dashboards and reports

---

## 5. Quick Start (Local Development)

### Prerequisites
- **Node.js** 20+ (tested on v24.19.0) & **npm** 10+
- **Python** 3.12+ (tested on Python 3.14.7) & **uv**
- **Docker** & **Docker Compose** (for PostgreSQL, Redis, MinIO)

### Option A: Full Stack with Docker Compose
```bash
cp .env.example .env
docker compose up --build
```
- Web UI: `http://localhost:5173`
- API Docs (OpenAPI): `http://localhost:8000/docs`
- MinIO Console: `http://localhost:9001`

### Option B: Local Native Development (API + Web)
1. **Backend (`apps/api`):**
   ```bash
   cd apps/api
   uv venv
   uv pip install -e ".[dev]"
   # Run migrations (with PostgreSQL running) or use local dev sqlite fallback
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```
2. **Frontend (`apps/web`):**
   ```bash
   cd apps/web
   npm install
   npm run dev
   ```

---

## 6. Verification & Testing Commands

```bash
# Backend unit & integration tests
cd apps/api && pytest

# Backend lint & typecheck
cd apps/api && ruff check . && mypy app

# Frontend typecheck, lint, tests & production build
cd apps/web && npm run typecheck && npm run lint && npm test && npm run build
```

---

## 7. Roadmap Summary

- **Phase 0:** Workspace inspection, architecture, schema, security, and checklist documentation *(Completed)*
- **Phase 1:** Monorepo, FastAPI + PostgreSQL/Alembic + Redis, Auth/JWT, Orgs/Teams/Projects/RBAC, React SaaS Shell, Docker Compose *(Completed)*
- **Phase 2:** GitHub App integration, repo listing, secure cloning, branches, isolated workspaces *(Completed)*
- **Phase 3:** Repository intelligence engine (AST React/TS discovery, props, dependency graph, component explorer) *(Next)*
- **Phase 3:** Repository intelligence engine (AST React/TS discovery, props, dependency graph, component explorer)
- **Phase 4:** Requirement understanding engine, Figma OAuth/MCP extraction, design tokens, impact analysis
- **Phase 5:** Controlled MCP gateway, LiteLLM gateway, 8 specialized Pydantic agents, Temporal workflows
- **Phase 6:** Sandboxed code transformation (gVisor/Docker, `ts-morph`/`jscodeshift`), frontend-only policy enforcement
- **Phase 7:** Testing & visual validation engine (`tsc`, ESLint, Vitest, Playwright, Storybook, Axe, pixel/layout diff)
- **Phase 8:** GitHub PR creation, SHA-bound human approval workflow, review feedback cycles
- **Phase 9:** Enterprise hardening (Postgres RLS, Prometheus/Grafana/OpenTelemetry/Langfuse, load tests, runbooks)
