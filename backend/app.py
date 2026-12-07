from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
import uvicorn

from backend.db.database import SessionLocal, ensure_schema_columns, engine, get_db
from backend.models.function import Base, Function
from backend.routers import functions, metrics
from backend.routers.functions import run_function_execution
from backend.runtime import execution_manager
from backend.seed import seed_demo_data

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns(engine)
    db = SessionLocal()
    try:
        seed_demo_data(db, execution_manager)
    finally:
        db.close()
    yield
    execution_manager.shutdown()


app = FastAPI(
    title="Serverless Function Execution Platform",
    description="Multi-runtime serverless execution engine supporting Process Sandbox, Docker (runc), and gVisor (runsc).",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(functions.router)
app.include_router(metrics.router)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start_time = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start_time) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
    return response


@app.get("/system/runtimes")
def get_runtime_capabilities():
    return execution_manager.get_runtime_capabilities()


@app.api_route("/invoke/{function_route}", methods=["GET", "POST", "PUT", "DELETE"])
async def route_function(
    function_route: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Invoke a deployed function dynamically by its HTTP route slug."""
    function = db.query(Function).filter(Function.route == function_route).first()
    if not function:
        raise HTTPException(status_code=404, detail=f"Route '/invoke/{function_route}' not found")
    if not function.is_active:
        raise HTTPException(status_code=400, detail=f"Function '{function.name}' is inactive")

    request_data = dict(request.query_params)
    if request.method in ("POST", "PUT"):
        try:
            body = await request.json()
            if isinstance(body, dict):
                request_data.update(body)
            else:
                request_data["body"] = body
        except Exception:
            pass

    runtime_override = request.headers.get("X-Runtime-Override") or request.query_params.get("runtime")
    return await run_in_threadpool(
        run_function_execution, db, function, request_data, runtime_override
    )


@app.get("/health")
def health_check():
    caps = execution_manager.get_runtime_capabilities()
    return {
        "status": "healthy",
        "available_runtimes": [
            rt for rt, info in caps["runtimes"].items() if info["available"]
        ],
    }


@app.get("/api")
def api_root():
    return {
        "name": "Serverless Function Execution Platform",
        "version": "1.0.0",
        "docs": "/docs",
    }


# Serve built React SPA when present (production single-container mode)
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/")
    def read_root():
        return {
            "message": "Serverless Function Execution Platform API",
            "docs": "/docs",
            "health": "/health",
        }


if __name__ == "__main__":
    uvicorn.run("backend.app:app", host="0.0.0.0", port=8000, reload=True)
