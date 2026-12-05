# Development Guide

## 1. Prerequisites
- Python 3.12+ and `uv`
- Node.js 20+ and `npm`
- Docker & Docker Compose (for PostgreSQL, Redis, MinIO, and sandbox execution)

## 2. Environment Configuration
1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Update secrets (`JWT_SECRET_KEY`, database passwords) for local development. Never commit `.env`.

## 3. Running with Docker Compose
```bash
docker compose up --build
```
Services started:
- `postgres` (`5432`)
- `redis` (`6379`)
- `minio` (`9000` API, `9001` Console)
- `api` (`8000`)
- `web` (`5173`)

## 4. Running Locally Without Full Compose
### Backend (`apps/api`)
```bash
cd apps/api
uv venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
*Note:* If PostgreSQL is unavailable locally during early development, set `DATABASE_URL=sqlite+aiosqlite:///./dev.db` (or sync sqlite for tests) in `apps/api/.env` while keeping PostgreSQL as the production/Alembic target.

### Frontend (`apps/web`)
```bash
cd apps/web
npm install
npm run dev
```

## 5. Quality Gates (Run Before Every Commit / Phase Gate)
```bash
# Backend
cd apps/api
pytest
ruff check .
mypy app

# Frontend
cd apps/web
npm run typecheck
npm run lint
npm test
npm run build
```
