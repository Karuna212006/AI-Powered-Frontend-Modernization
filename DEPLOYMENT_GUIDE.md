# Deployment Guide

## 1. Environments & Configuration
- Copy `.env.example` to `.env` and supply production secrets via your secret manager (never commit `.env` or private keys).
- Required production overrides:
  - `ENVIRONMENT=production`
  - `JWT_SECRET_KEY` (at least 32+ random bytes)
  - `DATABASE_URL=postgresql+psycopg://<user>:<pass>@<host>:5432/<db>`
  - `REDIS_URL=redis://<host>:6379/0`
  - `ALLOW_PUBLIC_REGISTRATION=false` (recommended for private enterprise deployments)

## 2. Containerized Stack (`docker-compose.yml`)
```bash
docker compose up -d --build
```
The `api` service runs `alembic upgrade head` automatically before starting `uvicorn app.main:app --host 0.0.0.0 --port 8000`.

## 3. Health & Readiness Checks
- **Liveness:** `GET /health` → `{"status": "ok", "service": "eftp-api"}`
- **Readiness:** `GET /ready` → reports live `database` (`ok` / `unavailable`) and `redis` (`ok` / `degraded_in_memory`) state.

## 4. Production Hardening & Observability (Phase 9)
- Dedicated monitoring profile (`docker compose --profile monitoring up -d --build`) launches Prometheus (`:9090`, configured via `observability/prometheus.yml`) and Grafana (`:3000`, dashboard template in `observability/grafana-dashboard.json`).
- Migration `20261206_0008` applies PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY`) across all 22 tenant-scoped tables via `app.current_organization_id`.
- Configure `OTEL_EXPORTER_OTLP_ENDPOINT`, `LANGFUSE_HOST`/`LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`, `MONTHLY_TOKEN_BUDGET_PER_ORG`, and `MONTHLY_COST_BUDGET_USD_PER_ORG` in production. See [OPERATIONS_RUNBOOK.md](./OPERATIONS_RUNBOOK.md).
