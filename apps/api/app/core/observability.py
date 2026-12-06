import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger("eftp.observability")

LATENCY_BUCKETS: tuple[float, ...] = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


@dataclass(frozen=True)
class SpanContext:
    trace_id: str
    span_id: str
    name: str


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    joined = ",".join(f'{k}="{_escape_label(v)}"' for k, v in labels)
    return f"{{{joined}}}"


class ObservabilityRegistry:
    """In-process Prometheus metrics, OpenTelemetry span tracking, and Langfuse trace hooks."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._http_requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self._duration_buckets: dict[float, int] = {b: 0 for b in LATENCY_BUCKETS}
        self._duration_sum: float = 0.0
        self._duration_count: int = 0
        self._llm_tokens: dict[tuple[str], int] = defaultdict(int)
        self._llm_cost_usd: dict[tuple[str], float] = defaultdict(float)
        self._security_violations: dict[tuple[str], int] = defaultdict(int)
        self._pr_reviews: dict[tuple[str], int] = defaultdict(int)
        self._budget_rejections: int = 0

    def observe_http_request(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        normalized_path = _normalize_path(path)
        key = (method.upper(), normalized_path, str(status_code))
        with self._lock:
            self._http_requests[key] += 1
            self._duration_sum += max(duration_seconds, 0.0)
            self._duration_count += 1
            for bound in LATENCY_BUCKETS:
                if duration_seconds <= bound:
                    self._duration_buckets[bound] += 1

    def record_llm_usage(self, *, model: str, total_tokens: int, cost_usd: float) -> None:
        with self._lock:
            self._llm_tokens[(model,)] += max(total_tokens, 0)
            self._llm_cost_usd[(model,)] += max(cost_usd, 0.0)

    def record_budget_rejection(self) -> None:
        with self._lock:
            self._budget_rejections += 1

    def record_security_violation(self, event_type: str) -> None:
        with self._lock:
            self._security_violations[(event_type,)] += 1

    def record_pr_review(self, decision: str) -> None:
        with self._lock:
            self._pr_reviews[(decision,)] += 1

    def record_langfuse_generation(
        self,
        *,
        trace_id: str,
        model: str,
        organization_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
    ) -> None:
        settings = get_settings()
        if not settings.langfuse_host:
            return
        logger.info(
            "Langfuse LLM generation recorded",
            extra={
                "extra_data": {
                    "langfuse_host": settings.langfuse_host,
                    "trace_id": trace_id,
                    "organization_id": organization_id,
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "cost_usd": cost_usd,
                }
            },
        )

    @contextmanager
    def start_span(self, name: str, attributes: dict[str, Any] | None = None) -> Generator[SpanContext, None, None]:
        ctx = SpanContext(
            trace_id=uuid.uuid4().hex,
            span_id=uuid.uuid4().hex[:16],
            name=name,
        )
        start = time.perf_counter()
        try:
            yield ctx
        finally:
            settings = get_settings()
            duration_ms = round((time.perf_counter() - start) * 1000, 3)
            if settings.otel_exporter_otlp_endpoint:
                logger.debug(
                    "OTel span exported",
                    extra={
                        "extra_data": {
                            "service": settings.otel_service_name,
                            "otlp_endpoint": settings.otel_exporter_otlp_endpoint,
                            "trace_id": ctx.trace_id,
                            "span_id": ctx.span_id,
                            "span_name": name,
                            "duration_ms": duration_ms,
                            "attributes": attributes or {},
                        }
                    },
                )

    def render_prometheus(self) -> str:
        lines: list[str] = [
            "# HELP eftp_http_requests_total Total HTTP requests processed by the control plane API.",
            "# TYPE eftp_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, code), val in sorted(self._http_requests.items()):
                lbl = _format_labels((("method", method), ("path", path), ("status_code", code)))
                lines.append(f"eftp_http_requests_total{lbl} {val}")

            lines.extend(
                [
                    "# HELP eftp_http_request_duration_seconds HTTP request latency histogram.",
                    "# TYPE eftp_http_request_duration_seconds histogram",
                ]
            )
            for bound in LATENCY_BUCKETS:
                lines.append(
                    f'eftp_http_request_duration_seconds_bucket{{le="{bound}"}} {self._duration_buckets[bound]}'
                )
            lines.append(f'eftp_http_request_duration_seconds_bucket{{le="+Inf"}} {self._duration_count}')
            lines.append(f"eftp_http_request_duration_seconds_sum {self._duration_sum:.6f}")
            lines.append(f"eftp_http_request_duration_seconds_count {self._duration_count}")

            lines.extend(
                [
                    "# HELP eftp_llm_tokens_total Total LLM prompt and completion tokens consumed.",
                    "# TYPE eftp_llm_tokens_total counter",
                ]
            )
            for (model,), tok in sorted(self._llm_tokens.items()):
                lines.append(f'eftp_llm_tokens_total{{model="{_escape_label(model)}"}} {tok}')

            lines.extend(
                [
                    "# HELP eftp_llm_cost_usd_total Cumulative estimated LLM spend in USD.",
                    "# TYPE eftp_llm_cost_usd_total counter",
                ]
            )
            for (model,), cost in sorted(self._llm_cost_usd.items()):
                lines.append(f'eftp_llm_cost_usd_total{{model="{_escape_label(model)}"}} {cost:.6f}')

            lines.extend(
                [
                    "# HELP eftp_llm_budget_rejections_total Number of LLM calls rejected by token/cost budget gates.",
                    "# TYPE eftp_llm_budget_rejections_total counter",
                    f"eftp_llm_budget_rejections_total {self._budget_rejections}",
                ]
            )

            lines.extend(
                [
                    "# HELP eftp_security_violations_total Frontend-only policy gate security violations.",
                    "# TYPE eftp_security_violations_total counter",
                ]
            )
            for (ev_type,), count in sorted(self._security_violations.items()):
                lines.append(f'eftp_security_violations_total{{event_type="{_escape_label(ev_type)}"}} {count}')

            lines.extend(
                [
                    "# HELP eftp_pr_reviews_total SHA-bound human pull request review decisions.",
                    "# TYPE eftp_pr_reviews_total counter",
                ]
            )
            for (decision,), count in sorted(self._pr_reviews.items()):
                lines.append(f'eftp_pr_reviews_total{{decision="{_escape_label(decision)}"}} {count}')

        return "\n".join(lines) + "\n"


def _normalize_path(path: str) -> str:
    """Normalize UUID segments in paths to prevent unbounded Prometheus metric cardinality."""
    parts = path.split("/")
    normalized: list[str] = []
    for part in parts:
        if not part:
            continue
        try:
            uuid.UUID(part)
            normalized.append("{id}")
        except ValueError:
            normalized.append(part)
    return "/" + "/".join(normalized)


_registry = ObservabilityRegistry()


def get_observability() -> ObservabilityRegistry:
    return _registry
