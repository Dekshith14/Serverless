from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.models.function import BenchmarkRun, Execution, Function
from backend.models.schemas import ExecutionSchema
from backend.runtime import execution_manager
from backend.telemetry import render_prometheus_metrics

router = APIRouter(
    prefix="/metrics",
    tags=["metrics"],
    responses={404: {"description": "Not found"}},
)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 2)
    k = (len(s) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    if f == c:
        return round(s[f], 2)
    return round(s[f] + (s[c] - s[f]) * (k - f), 2)


@router.get("/function/{function_id}")
def get_function_metrics(function_id: int, db: Session = Depends(get_db)):
    fn = db.query(Function).filter(Function.id == function_id).first()
    if fn is None:
        raise HTTPException(status_code=404, detail="Function not found")

    executions = (
        db.query(Execution)
        .filter(Execution.function_id == function_id)
        .order_by(Execution.start_time.desc())
        .all()
    )

    if not executions:
        return {
            "function_name": fn.name,
            "total_executions": 0,
            "avg_execution_time": 0.0,
            "p50_execution_time": 0.0,
            "p95_execution_time": 0.0,
            "cold_start_count": 0,
            "avg_cold_start_ms": 0.0,
            "avg_warm_ms": 0.0,
            "success_rate": 0.0,
            "recent_executions": [],
        }

    total = len(executions)
    success_count = sum(1 for e in executions if e.status == "success")
    times = [e.execution_time for e in executions]
    cold_times = [e.execution_time for e in executions if e.is_cold_start]
    warm_times = [e.execution_time for e in executions if not e.is_cold_start]

    return {
        "function_name": fn.name,
        "total_executions": total,
        "avg_execution_time": round(sum(times) / total, 2),
        "p50_execution_time": _percentile(times, 50),
        "p95_execution_time": _percentile(times, 95),
        "cold_start_count": len(cold_times),
        "avg_cold_start_ms": round(sum(cold_times) / len(cold_times), 2) if cold_times else 0.0,
        "avg_warm_ms": round(sum(warm_times) / len(warm_times), 2) if warm_times else 0.0,
        "success_rate": round((success_count / total) * 100.0, 2),
        "recent_executions": [
            {
                "id": e.id,
                "start_time": e.start_time,
                "execution_time": e.execution_time,
                "init_time_ms": e.init_time_ms,
                "exec_duration_ms": e.exec_duration_ms,
                "is_cold_start": e.is_cold_start,
                "status": e.status,
                "virtualization": e.virtualization,
            }
            for e in executions[:20]
        ],
    }


@router.get("/system")
def get_system_metrics(db: Session = Depends(get_db)):
    total_functions = db.query(Function).count()
    active_functions = db.query(Function).filter(Function.is_active.is_(True)).count()
    executions = db.query(Execution).order_by(Execution.start_time.asc()).all()

    total_executions = len(executions)
    if total_executions == 0:
        return {
            "total_functions": total_functions,
            "active_functions": active_functions,
            "total_executions": 0,
            "success_rate": 0.0,
            "avg_execution_time": 0.0,
            "p50_execution_time": 0.0,
            "p95_execution_time": 0.0,
            "cold_start_rate": 0.0,
            "avg_cold_start_ms": 0.0,
            "avg_warm_ms": 0.0,
            "virtualization_breakdown": {},
            "timeseries": [],
            "recent_benchmarks": [],
        }

    times = [e.execution_time for e in executions]
    success_count = sum(1 for e in executions if e.status == "success")
    cold_times = [e.execution_time for e in executions if e.is_cold_start]
    warm_times = [e.execution_time for e in executions if not e.is_cold_start]

    tech_counts: dict[str, int] = defaultdict(int)
    tech_latencies: dict[str, list[float]] = defaultdict(list)
    hourly_buckets: dict[str, dict] = {}

    for e in executions:
        tech_counts[e.virtualization] += 1
        tech_latencies[e.virtualization].append(e.execution_time)

        dt = datetime.fromtimestamp(e.start_time, tz=timezone.utc)
        bucket_key = dt.strftime("%Y-%m-%d %H:00")
        bucket_label = dt.strftime("%b %d %H:00")
        if bucket_key not in hourly_buckets:
            hourly_buckets[bucket_key] = {
                "timestamp": bucket_key,
                "label": bucket_label,
                "total": 0,
                "success": 0,
                "errors": 0,
                "cold_starts": 0,
                "latencies": [],
            }
        b = hourly_buckets[bucket_key]
        b["total"] += 1
        if e.status == "success":
            b["success"] += 1
        else:
            b["errors"] += 1
        if e.is_cold_start:
            b["cold_starts"] += 1
        b["latencies"].append(e.execution_time)

    timeseries = []
    for key in sorted(hourly_buckets.keys())[-24:]:
        b = hourly_buckets[key]
        lats = b["latencies"]
        timeseries.append(
            {
                "timestamp": b["timestamp"],
                "label": b["label"],
                "total": b["total"],
                "success": b["success"],
                "errors": b["errors"],
                "cold_starts": b["cold_starts"],
                "avg_latency_ms": round(sum(lats) / len(lats), 2),
                "p95_latency_ms": _percentile(lats, 95),
            }
        )

    runtime_stats = {
        rt: {
            "count": tech_counts[rt],
            "avg_ms": round(sum(tech_latencies[rt]) / len(tech_latencies[rt]), 2),
            "p95_ms": _percentile(tech_latencies[rt], 95),
        }
        for rt in tech_counts
    }

    recent_bench_rows = (
        db.query(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()).limit(5).all()
    )
    recent_benchmarks = [
        {
            "id": b.id,
            "function_id": b.function_id,
            "iterations": b.iterations,
            "created_at": b.created_at,
            "results": json.loads(b.results_json),
        }
        for b in recent_bench_rows
    ]

    return {
        "total_functions": total_functions,
        "active_functions": active_functions,
        "total_executions": total_executions,
        "success_rate": round((success_count / total_executions) * 100.0, 2),
        "avg_execution_time": round(sum(times) / total_executions, 2),
        "p50_execution_time": _percentile(times, 50),
        "p95_execution_time": _percentile(times, 95),
        "cold_start_rate": round((len(cold_times) / total_executions) * 100.0, 2),
        "avg_cold_start_ms": round(sum(cold_times) / len(cold_times), 2) if cold_times else 0.0,
        "avg_warm_ms": round(sum(warm_times) / len(warm_times), 2) if warm_times else 0.0,
        "virtualization_breakdown": dict(tech_counts),
        "runtime_stats": runtime_stats,
        "timeseries": timeseries,
        "recent_benchmarks": recent_benchmarks,
    }


@router.get("/executions")
def list_executions(
    function_id: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    runtime: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Execution, Function.name).join(
        Function, Execution.function_id == Function.id
    )
    if function_id is not None:
        query = query.filter(Execution.function_id == function_id)
    if status:
        query = query.filter(Execution.status == status.lower())
    if runtime:
        query = query.filter(
            Execution.virtualization == execution_manager.normalize_runtime(runtime)
        )

    total = query.count()
    rows = query.order_by(Execution.start_time.desc()).offset(offset).limit(limit).all()

    items = []
    for exec_obj, fn_name in rows:
        schema = ExecutionSchema.model_validate(exec_obj)
        schema.function_name = fn_name
        items.append(schema)

    return {"total": total, "items": items}


@router.get("/prometheus")
def prometheus_metrics():
    payload, content_type = render_prometheus_metrics()
    return Response(content=payload, media_type=content_type)
