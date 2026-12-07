from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.models.function import BenchmarkRun, Execution, Function
from backend.models.schemas import (
    BenchmarkRequest,
    BenchmarkRunSchema,
    ExecutionSchema,
    FunctionCreate,
    FunctionSchema,
    FunctionUpdate,
    FunctionWithExecutions,
)
from backend.runtime import execution_manager, performance_comparison
from backend.telemetry import record_invocation_metric
from execution_engine.base import FunctionTimeoutError, RuntimeUnavailableError

router = APIRouter(
    prefix="/functions",
    tags=["functions"],
    responses={404: {"description": "Not found"}},
)


def _truncate_json(value: Any, max_len: int = 4000) -> str:
    try:
        raw = json.dumps(value, default=str)
    except Exception:
        raw = str(value)
    return raw if len(raw) <= max_len else raw[:max_len] + "...(truncated)"


def _serialize_function(fn: Function, db: Session) -> FunctionSchema:
    execs = db.query(Execution).filter(Execution.function_id == fn.id).all()
    count = len(execs)
    avg_ms = round(sum(e.execution_time for e in execs) / count, 2) if count else 0.0
    successes = sum(1 for e in execs if e.status == "success")
    success_rate = round((successes / count) * 100.0, 1) if count else 0.0

    schema = FunctionSchema.model_validate(fn)
    schema.execution_count = count
    schema.avg_latency_ms = avg_ms
    schema.success_rate = success_rate
    return schema


def _serialize_execution(e: Execution, fn_name: Optional[str] = None) -> ExecutionSchema:
    item = ExecutionSchema.model_validate(e)
    item.function_name = fn_name
    return item


def run_function_execution(
    db: Session,
    db_function: Function,
    request_data: Dict[str, Any],
    runtime_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute a function, persist full telemetry, and return output + telemetry."""
    rt = execution_manager.normalize_runtime(runtime_override or db_function.virtualization)
    start_time = time.time()
    req_json = _truncate_json(request_data)

    try:
        res = execution_manager.execute(db_function, request_data, runtime_override=rt)
        end_time = time.time()

        execution = Execution(
            function_id=db_function.id,
            version=db_function.version,
            start_time=start_time,
            end_time=end_time,
            execution_time=res.total_time_ms,
            init_time_ms=res.init_time_ms,
            exec_duration_ms=res.exec_duration_ms,
            is_cold_start=res.is_cold_start,
            status="success",
            stdout=res.stdout,
            stderr=res.stderr,
            memory_peak_mb=res.memory_peak_mb,
            virtualization=res.runtime,
            request_payload=req_json,
            response_payload=_truncate_json(res.output),
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)

        record_invocation_metric(
            function_name=db_function.name,
            runtime=res.runtime,
            status="success",
            duration_ms=res.total_time_ms,
            is_cold_start=res.is_cold_start,
        )

        return {
            "output": res.output,
            "telemetry": {
                "execution_id": execution.id,
                "function_id": db_function.id,
                "version": db_function.version,
                "runtime": res.runtime,
                "is_cold_start": res.is_cold_start,
                "init_time_ms": res.init_time_ms,
                "exec_duration_ms": res.exec_duration_ms,
                "total_time_ms": res.total_time_ms,
                "memory_peak_mb": res.memory_peak_mb,
                "stdout": res.stdout,
                "stderr": res.stderr,
            },
        }

    except FunctionTimeoutError as exc:
        end_time = time.time()
        elapsed_ms = round((end_time - start_time) * 1000.0, 3)
        execution = Execution(
            function_id=db_function.id,
            version=db_function.version,
            start_time=start_time,
            end_time=end_time,
            execution_time=elapsed_ms,
            init_time_ms=0.0,
            exec_duration_ms=elapsed_ms,
            is_cold_start=False,
            status="timeout",
            error_message=str(exc),
            virtualization=rt,
            request_payload=req_json,
        )
        db.add(execution)
        db.commit()
        record_invocation_metric(db_function.name, rt, "timeout", elapsed_ms, False)
        raise HTTPException(status_code=504, detail=str(exc))

    except RuntimeUnavailableError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    except Exception as exc:
        end_time = time.time()
        elapsed_ms = round((end_time - start_time) * 1000.0, 3)
        execution = Execution(
            function_id=db_function.id,
            version=db_function.version,
            start_time=start_time,
            end_time=end_time,
            execution_time=elapsed_ms,
            init_time_ms=0.0,
            exec_duration_ms=elapsed_ms,
            is_cold_start=False,
            status="error",
            error_message=str(exc),
            virtualization=rt,
            request_payload=req_json,
        )
        db.add(execution)
        db.commit()
        record_invocation_metric(db_function.name, rt, "error", elapsed_ms, False)
        raise HTTPException(status_code=500, detail=f"Function execution failed: {str(exc)}")


@router.post("/", response_model=FunctionSchema, status_code=status.HTTP_201_CREATED)
async def create_function(function: FunctionCreate, db: Session = Depends(get_db)):
    now = time.time()
    db_function = Function(
        name=function.name.strip(),
        route=function.route,
        language=function.language,
        code=function.code,
        timeout=function.timeout,
        memory_limit_mb=function.memory_limit_mb,
        cpu_quota=function.cpu_quota,
        network_enabled=function.network_enabled,
        env_vars=json.dumps(function.env_vars),
        virtualization=function.virtualization,
        version=1,
        is_active=True,
        build_status="ready",
        created_at=now,
        updated_at=now,
    )

    try:
        db.add(db_function)
        db.commit()
        db.refresh(db_function)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A function with this name or route already exists",
        )

    try:
        prep = await run_in_threadpool(execution_manager.prepare_function, db_function)
        db_function.container_image = prep["container_image"]
        db_function.gvisor_image = prep["gvisor_image"]
        db_function.build_status = prep["build_status"]
        db_function.build_log = prep["build_log"]
        db_function.is_active = True
    except RuntimeUnavailableError as exc:
        db_function.is_active = False
        db_function.build_status = "failed"
        db_function.build_log = str(exc)
    except Exception as exc:
        db_function.is_active = False
        db_function.build_status = "failed"
        db_function.build_log = str(exc)

    db.commit()
    db.refresh(db_function)
    return _serialize_function(db_function, db)


@router.get("/", response_model=List[FunctionSchema])
def get_functions(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    functions = db.query(Function).order_by(Function.created_at.desc()).offset(skip).limit(limit).all()
    return [_serialize_function(f, db) for f in functions]


@router.get("/{function_id}", response_model=FunctionWithExecutions)
def get_function(function_id: int, db: Session = Depends(get_db)):
    fn = db.query(Function).filter(Function.id == function_id).first()
    if fn is None:
        raise HTTPException(status_code=404, detail="Function not found")

    base = _serialize_function(fn, db)
    recent_execs = (
        db.query(Execution)
        .filter(Execution.function_id == function_id)
        .order_by(Execution.start_time.desc())
        .limit(50)
        .all()
    )
    benchmarks = (
        db.query(BenchmarkRun)
        .filter(BenchmarkRun.function_id == function_id)
        .order_by(BenchmarkRun.created_at.desc())
        .limit(10)
        .all()
    )

    return FunctionWithExecutions(
        **base.model_dump(),
        executions=[_serialize_execution(e, fn.name) for e in recent_execs],
        benchmarks=[
            BenchmarkRunSchema(
                id=b.id,
                function_id=b.function_id,
                iterations=b.iterations,
                results=json.loads(b.results_json),
                created_at=b.created_at,
            )
            for b in benchmarks
        ],
    )


@router.put("/{function_id}", response_model=FunctionSchema)
async def update_function(
    function_id: int, function: FunctionUpdate, db: Session = Depends(get_db)
):
    db_function = db.query(Function).filter(Function.id == function_id).first()
    if db_function is None:
        raise HTTPException(status_code=404, detail="Function not found")

    old_docker_image = db_function.container_image
    old_gvisor_image = db_function.gvisor_image

    db_function.name = function.name.strip()
    db_function.route = function.route
    db_function.language = function.language
    db_function.code = function.code
    db_function.timeout = function.timeout
    db_function.memory_limit_mb = function.memory_limit_mb
    db_function.cpu_quota = function.cpu_quota
    db_function.network_enabled = function.network_enabled
    db_function.env_vars = json.dumps(function.env_vars)
    db_function.virtualization = function.virtualization
    db_function.version += 1
    db_function.updated_at = time.time()
    if function.is_active is not None:
        db_function.is_active = function.is_active

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Another function with this name or route already exists",
        )

    await run_in_threadpool(execution_manager.docker_engine.invalidate_pool, db_function.id)
    await run_in_threadpool(execution_manager.process_engine.cleanup_function, db_function.id)

    try:
        prep = await run_in_threadpool(execution_manager.prepare_function, db_function)
        db_function.container_image = prep["container_image"]
        db_function.gvisor_image = prep["gvisor_image"]
        db_function.build_status = prep["build_status"]
        db_function.build_log = prep["build_log"]
        if function.is_active is None:
            db_function.is_active = True

        if old_docker_image and old_docker_image != db_function.container_image:
            await run_in_threadpool(
                execution_manager.docker_engine.remove_function_image, old_docker_image
            )
        if old_gvisor_image and old_gvisor_image != db_function.gvisor_image:
            await run_in_threadpool(
                execution_manager.gvisor_engine.remove_function_image, old_gvisor_image
            )
    except Exception as exc:
        db_function.is_active = False
        db_function.build_status = "failed"
        db_function.build_log = str(exc)

    db.commit()
    db.refresh(db_function)
    return _serialize_function(db_function, db)


@router.delete("/{function_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_function(function_id: int, db: Session = Depends(get_db)):
    db_function = db.query(Function).filter(Function.id == function_id).first()
    if db_function is None:
        raise HTTPException(status_code=404, detail="Function not found")

    await run_in_threadpool(execution_manager.cleanup_function, db_function)
    db.delete(db_function)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{function_id}/execute", status_code=status.HTTP_200_OK)
async def execute_function_endpoint(
    function_id: int,
    request_data: Optional[Dict[str, Any]] = None,
    runtime: Optional[str] = Query(default=None, description="Optional runtime override"),
    db: Session = Depends(get_db),
):
    db_function = db.query(Function).filter(Function.id == function_id).first()
    if db_function is None:
        raise HTTPException(status_code=404, detail="Function not found")
    if not db_function.is_active:
        raise HTTPException(status_code=400, detail="Function is not active")

    payload = request_data if request_data is not None else {}
    return await run_in_threadpool(run_function_execution, db, db_function, payload, runtime)


@router.post("/{function_id}/benchmark", status_code=status.HTTP_200_OK)
async def benchmark_function(
    function_id: int,
    body: Optional[BenchmarkRequest] = None,
    iterations: Optional[int] = Query(default=None, ge=2, le=50),
    db: Session = Depends(get_db),
):
    db_function = db.query(Function).filter(Function.id == function_id).first()
    if db_function is None:
        raise HTTPException(status_code=404, detail="Function not found")
    if not db_function.is_active:
        raise HTTPException(status_code=400, detail="Function is not active")

    req = body or BenchmarkRequest()
    iters = iterations or req.iterations

    try:
        results = await run_in_threadpool(
            performance_comparison.run_benchmark,
            db_function,
            req.payload,
            iters,
            req.runtimes,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Benchmark failed: {str(exc)}")

    run = BenchmarkRun(
        function_id=db_function.id,
        iterations=iters,
        results_json=json.dumps(results),
        created_at=time.time(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return {
        "id": run.id,
        "created_at": run.created_at,
        **results,
    }


@router.get("/{function_id}/benchmarks", response_model=List[BenchmarkRunSchema])
def list_function_benchmarks(function_id: int, db: Session = Depends(get_db)):
    fn = db.query(Function).filter(Function.id == function_id).first()
    if fn is None:
        raise HTTPException(status_code=404, detail="Function not found")

    runs = (
        db.query(BenchmarkRun)
        .filter(BenchmarkRun.function_id == function_id)
        .order_by(BenchmarkRun.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        BenchmarkRunSchema(
            id=r.id,
            function_id=r.function_id,
            iterations=r.iterations,
            results=json.loads(r.results_json),
            created_at=r.created_at,
        )
        for r in runs
    ]
