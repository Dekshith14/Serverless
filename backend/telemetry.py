from __future__ import annotations

from prometheus_client import Counter, Histogram, CollectorRegistry, generate_latest, CONTENT_TYPE_LATEST

REGISTRY = CollectorRegistry()

INVOCATIONS_TOTAL = Counter(
    "faas_invocations_total",
    "Total serverless function invocations",
    ["function_name", "runtime", "status"],
    registry=REGISTRY,
)

COLD_STARTS_TOTAL = Counter(
    "faas_cold_starts_total",
    "Total cold start invocations",
    ["function_name", "runtime"],
    registry=REGISTRY,
)

EXECUTION_DURATION_MS = Histogram(
    "faas_execution_duration_ms",
    "Function total execution latency in milliseconds",
    ["function_name", "runtime"],
    buckets=(5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 15000),
    registry=REGISTRY,
)


def record_invocation_metric(
    function_name: str,
    runtime: str,
    status: str,
    duration_ms: float,
    is_cold_start: bool,
) -> None:
    INVOCATIONS_TOTAL.labels(
        function_name=function_name, runtime=runtime, status=status
    ).inc()
    EXECUTION_DURATION_MS.labels(
        function_name=function_name, runtime=runtime
    ).observe(max(0.0, duration_ms))
    if is_cold_start:
        COLD_STARTS_TOTAL.labels(function_name=function_name, runtime=runtime).inc()


def render_prometheus_metrics() -> tuple[bytes, str]:
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
