# Enterprise Operations Runbook

## 1. Service Health & Readiness
- **Liveness:** `GET /health` returns `{"status": "ok", "service": "eftp-api"}`.
- **Readiness:** `GET /ready` verifies PostgreSQL (`SELECT 1`) and Redis (`PING`).
- **Metrics Scrape:** `GET /metrics` exposes Prometheus exposition text (`eftp_http_requests_total`, `eftp_http_request_duration_seconds`, `eftp_llm_tokens_total`, `eftp_llm_cost_usd_total`, `eftp_llm_budget_rejections_total`, `eftp_security_violations_total`, `eftp_pr_reviews_total`).
- **Trace Correlation:** Every HTTP response returns `X-Request-Id` and `X-Trace-Id`. Structured logs index both fields.

## 2. Monitoring Stack Startup
```bash
docker compose --profile monitoring up -d --build
```
- Prometheus: `http://localhost:9090` (configured by `observability/prometheus.yml`)
- Grafana: `http://localhost:3000` (import `observability/grafana-dashboard.json`)

## 3. PostgreSQL Row-Level Security (RLS) Verification
Migration `20261206_0008` enables and forces Row-Level Security (`FORCE ROW LEVEL SECURITY`) on all 22 tenant-scoped tables using `app.current_organization_id`.
- Always use an unprivileged application PostgreSQL role (not `SUPERUSER` or `BYPASSRLS`) in production so RLS cannot be bypassed.
- Verify policies after migration:
  ```sql
  SELECT schemaname, tablename, policyname
  FROM pg_policies
  WHERE schemaname = 'public'
  ORDER BY tablename;
  ```

## 4. Incident Response Playbooks
### A. Frontend-Only Security Gate Violation (`security.policy_violation`)
1. Open **Governance -> Security Violations** (`/governance`) or check `eftp_security_violations_total`.
2. Verify that `SandboxRunner` automatically reverted the sandbox workspace branch and rejected the PR/commit.
3. Inspect the offending change request and `violated_path`. Confirm project `allowed_paths` / `restricted_paths` remain intact.

### B. LLM Monthly Token or Cost Budget Exhaustion (`BudgetExceededError`)
1. Inspect `/api/v1/analytics/budget` or Dashboard budget meters.
2. Adjust `MONTHLY_TOKEN_BUDGET_PER_ORG` or `MONTHLY_COST_BUDGET_USD_PER_ORG` via controlled environment config if approved, or wait for the next UTC billing cycle reset.

### C. Credential & Key Rotation
- **JWT Signing Key:** Rotate `JWT_SECRET_KEY` (all active access/refresh sessions will require re-authentication).
- **GitHub App Private Key / Webhook Secret:** Update `GITHUB_APP_PRIVATE_KEY_PATH` / `GITHUB_WEBHOOK_SECRET` and restart `api` pods; existing installation tokens expire naturally within 1 hour.
- **Figma Encrypted Tokens:** Stored using Fernet derived from `JWT_SECRET_KEY`; plan dual-key re-encryption before rotating `JWT_SECRET_KEY` without re-linking Figma connections.

## 5. Concurrent Load Smoke Check
```bash
python scripts/load_smoke.py --base-url http://127.0.0.1:8000 --requests 100 --concurrency 8
```
