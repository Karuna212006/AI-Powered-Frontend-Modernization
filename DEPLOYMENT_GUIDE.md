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

## 4. Planned Production Hardening (Phases 5–9)
- Dedicated Temporal worker deployment and gVisor (`runsc`) sandbox container runtime.
- PostgreSQL Row-Level Security (RLS) enforcement across tenant tables.
- Prometheus scrape targets, Grafana dashboards, OpenTelemetry collector, and Langfuse tracing.
