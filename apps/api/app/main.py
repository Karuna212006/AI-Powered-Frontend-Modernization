import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.database import engine
from app.core.logging import configure_logging, request_id_ctx
from app.core.models import Base
from app.core.observability import get_observability
from app.core.redis_client import get_redis_store

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("eftp.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema exists in local sqlite dev environments; Postgres uses Alembic migrations.
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
    logger.info("Control plane API started", extra={"extra_data": {"environment": settings.environment}})
    yield
    logger.info("Control plane API shutting down")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url="/docs",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_and_rate_limit(request: Request, call_next):
        req_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()

        client_ip = request.client.host if request.client else "unknown"
        if request.url.path.startswith(settings.api_v1_prefix):
            allowed, remaining = get_redis_store().check_rate_limit(
                f"ip:{client_ip}", limit=settings.rate_limit_requests_per_minute
            )
            if not allowed:
                request_id_ctx.reset(token)
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": {"code": "rate_limit_exceeded", "message": "Too many requests", "request_id": req_id}
                    },
                )
        else:
            remaining = settings.rate_limit_requests_per_minute

        try:
            with get_observability().start_span(f"{request.method} {request.url.path}", {"request_id": req_id}) as span:
                response = await call_next(request)
                elapsed_seconds = time.perf_counter() - start
                get_observability().observe_http_request(
                    request.method, request.url.path, response.status_code, elapsed_seconds
                )
                response.headers["X-Request-Id"] = req_id
                response.headers["X-Trace-Id"] = span.trace_id
                response.headers["X-RateLimit-Remaining"] = str(remaining)
                duration_ms = round(elapsed_seconds * 1000, 2)
                logger.info(
                    "HTTP request completed",
                    extra={
                        "extra_data": {
                            "method": request.method,
                            "path": request.url.path,
                            "status_code": response.status_code,
                            "duration_ms": duration_ms,
                            "trace_id": span.trace_id,
                        }
                    },
                )
                return response
        finally:
            request_id_ctx.reset(token)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"http_{exc.status_code}",
                    "message": str(exc.detail),
                    "request_id": request_id_ctx.get(),
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": str(exc.errors()),
                    "request_id": request_id_ctx.get(),
                }
            },
        )

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "eftp-api"}

    @app.get("/ready", tags=["system"])
    def ready() -> dict[str, str]:
        db_status = "ok"
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            db_status = "unavailable"

        redis_status = "ok" if get_redis_store().ping() else "degraded_in_memory"
        overall = "ok" if db_status == "ok" else "degraded"
        return {"status": overall, "database": db_status, "redis": redis_status}

    @app.get("/metrics", tags=["observability"], include_in_schema=False)
    def metrics() -> Response:
        return Response(
            content=get_observability().render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
