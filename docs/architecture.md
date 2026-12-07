# System Architecture

## Components

### 1. Control Plane (`backend/`)
- `backend/app.py`: FastAPI entrypoint with lifespan schema initialization, demo seeding on empty DB, `/invoke/{function_route}` dynamic HTTP router, `/system/runtimes` host capability detection, and static SPA serving when `frontend/dist` exists.
- `backend/models/function.py`: SQLAlchemy models for `Function` (versioned configuration, resource quotas, runtime selection), `Execution` (cold/warm flag, init vs. exec timing, stdout/stderr, payload traces), and `BenchmarkRun` (persisted comparison reports).
- `backend/routers/functions.py`: CRUD, versioning, container/workspace invalidation on update, threadpooled invocation, and benchmark execution.
- `backend/routers/metrics.py`: Aggregated system metrics (real hourly buckets, P50/P95 latencies, cold-start rate), filterable execution audit log, and Prometheus exposition (`/metrics/prometheus`).

### 2. Multi-Runtime Execution Engine (`execution_engine/`)
- `execution_engine/base.py`: Shared template rendering, `EVENT_DATA_B64` encoding, and structured `__FAAS_RESULT__:` output parsing so user `print()`/`console.log()` statements are captured cleanly without corrupting JSON return payloads.
- `execution_engine/process_engine.py`: Isolated local subprocess sandbox with sanitized environment variables, syntax pre-compilation, POSIX `rlimit` guards, wall-clock timeouts, and warm workspace TTL tracking.
- `execution_engine/docker_engine.py`: Docker (`runc`) engine with a `threading.Lock`-protected warm container pool, background idle TTL reaper, `ThreadPoolExecutor` timeout enforcement, and cgroup/security flags (`mem_limit`, `nano_cpus`, `pids_limit`, `read_only`, `no-new-privileges`, `network_disabled`).
- `execution_engine/gvisor_engine.py`: Verifies `runsc` / `runsc-ptrace` presence in Docker's runtime registry and executes functions in isolated user-space kernel sandboxes without silent fallback.
- `execution_engine/manager.py`: Unified facade routing invocations and reporting live host capabilities.
- `execution_engine/performance_comparison.py`: Runs multi-iteration benchmarks across available runtimes and computes cold-start, warm average, mean, P50, P95, and standard deviation.

### 3. Console Frontend (`frontend/`)
- React + TypeScript + Tailwind CSS console built with Vite.
- Four views: **Overview** (KPIs, hourly latency/volume SVG chart, runtime isolation capabilities), **Functions** (master-detail editor, invocation console, curl generator, build history), **Benchmarks** (statistical runtime comparisons), and **Executions** (filterable invocation audit log).
