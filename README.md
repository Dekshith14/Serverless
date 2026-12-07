<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/public/serverless-lockup-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="frontend/public/serverless-lockup-light.svg" />
  <img alt="Serverless Function Execution Platform" src="frontend/public/serverless-lockup-dark.svg" width="240" />
</picture>

<h3>Multi-Runtime Function Execution Platform</h3>

**A Function-as-a-Service (FaaS) control plane and runtime benchmark console.**  
Deploy, isolate, invoke, and benchmark Python & JavaScript functions across **Process Sandboxes**, **Docker (`runc`)**, and **gVisor (`runsc`)**.

<p>
  <img src="https://img.shields.io/badge/Python-3.10-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10" />
  <img src="https://img.shields.io/badge/FastAPI-0.110-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-18-20232A?style=for-the-badge&logo=react&logoColor=61DAFB" alt="React 18" />
  <img src="https://img.shields.io/badge/TypeScript-5.6-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Docker-runc-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker" />
  <img src="https://img.shields.io/badge/gVisor-runsc-4285F4?style=for-the-badge" alt="gVisor" />
  <img src="https://img.shields.io/badge/Pytest-11%20Passing-4cc38a?style=for-the-badge&logo=pytest&logoColor=white" alt="Pytest" />
</p>

<p>
  <a href="#console-preview">Preview</a> &nbsp;·&nbsp;
  <a href="#architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#isolation-tiers">Isolation Tiers</a> &nbsp;·&nbsp;
  <a href="#quick-start">Quick Start</a> &nbsp;·&nbsp;
  <a href="#deployment">Deployment</a> &nbsp;·&nbsp;
  <a href="docs/PROJECT_GUIDE.md">Beginner Guide & Q&A</a>
</p>

</div>

---

## Console Preview

> Built with a dark graphite instrument UI—displaying live P50/P95 latency, cold vs. warm `init` / `exec` millisecond splits, captured `stdout`, and host runtime capabilities.

<table>
  <tr>
    <td width="50%" align="center">
      <strong>System Overview & Runtime Health</strong><br /><br />
      <img src="docs/assets/overview-console.png" alt="System Overview Console" />
    </td>
    <td width="50%" align="center">
      <strong>Live Function Invocation & Timing Split</strong><br /><br />
      <img src="docs/assets/functions-console.png" alt="Functions Invocation Console" />
    </td>
  </tr>
</table>

---

## Why This Project Exists

Running untrusted or user-submitted code on demand creates a fundamental engineering tension between **startup latency** and **kernel isolation**:

- **Shared-process execution (`eval`) is unsafe:** user code can leak host secrets, exhaust memory, or hang the API server.
- **Stronger sandboxes add measurable overhead:** user-space kernels like gVisor shrink the host attack surface by intercepting syscalls, trading off invocation speed.

This platform puts **three pluggable execution tiers** behind a single FastAPI control plane and dark observability console so developers can enforce resource limits, mitigate cold starts with warm pooling, and benchmark the exact latency cost of stronger isolation.

---

## Isolation Tiers

| Runtime | Isolation Boundary | Warm Reuse & Cleanup | Best Suited For |
| :--- | :--- | :--- | :--- |
| **`process`**<br />*Isolated Process Sandbox* | Per-version temp workspace, stripped host env secrets, Base64 payload transport, POSIX `rlimit`, wall-clock timeout | Warm workspace cache with idle TTL tracking | Local dev & managed PaaS hosts (Render / Fly.io) without nested Docker |
| **`docker`**<br />*Docker (`runc`)* | Linux namespaces, cgroup `mem_limit` & `nano_cpus`, `pids_limit=64`, `read_only` rootfs, `no-new-privileges`, `network_disabled` | Thread-safe warm container pool + 30s idle reaper thread (scale-to-zero) | Multi-tenant production functions requiring container isolation + fast warm reuse |
| **`gvisor`**<br />*gVisor (`runsc`)* | User-space kernel syscall interception (**Sentry**), cgroup limits, strict failure (never silently falls back to `runc`) | Ephemeral cold-isolated sandboxes per invocation | Untrusted third-party or AI-generated code needing kernel-level isolation |

---

## Architecture

### System Topology

```mermaid
flowchart LR
    UI["React + TypeScript Console"] --> API["FastAPI Control Plane"]
    HTTP["HTTP /invoke/:route"] --> API

    API --> DB[("PostgreSQL / SQLite")]
    API --> PROM["Prometheus (/metrics/prometheus)"]
    API --> MGR["ExecutionManager"]

    MGR --> PROC["Process Sandbox\nSubprocess + rlimit"]
    MGR --> DOCK["Docker Engine\nWarm Pool + cgroups"]
    MGR --> GV["gVisor Engine\nrunsc Sentry"]
```

### Invocation & Cold / Warm Lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Client / Console
    participant API as FastAPI Control Plane
    participant Pool as Warm Pool / Cache
    participant Sandbox as Runtime Sandbox
    participant Store as DB & Prometheus

    Caller->>API: POST /invoke/:route (JSON payload)
    API->>Pool: Acquire runtime instance (version vN)
    alt Warm instance ready
        Pool-->>API: Reuse container or workspace (is_cold_start = false)
    else Cold start or version bump
        Pool->>Sandbox: Boot & stage sandbox (records init_time_ms)
        Note right of Sandbox: is_cold_start = true
    end
    API->>Sandbox: Run handler with EVENT_DATA_B64 + timeout guard
    Sandbox-->>API: Captured stdout/stderr + __FAAS_RESULT__ JSON
    API->>Pool: Return healthy instance (reaped after idle TTL)
    API->>Store: Persist Execution telemetry & Prometheus histogram
    API-->>Caller: 200 OK { output, telemetry }
```

---

## Engineering Highlights

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Security & Hardening</strong>
      <ul>
        <li><strong>Zero shell interpolation:</strong> Payloads pass via Base64 <code>EVENT_DATA_B64</code>, blocking command injection.</li>
        <li><strong>Non-root & resource caps:</strong> Non-root container users, <code>pids_limit=64</code>, read-only rootfs, CPU/memory cgroups, and optional outbound network disablement.</li>
        <li><strong>Explicit gVisor check:</strong> Refuses to silently downgrade to <code>runc</code> if <code>runsc</code> is absent.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <strong>Observability & Benchmarking</strong>
      <ul>
        <li><strong>Cold vs. warm split:</strong> Every invocation records <code>init_time_ms</code>, <code>exec_duration_ms</code>, and <code>is_cold_start</code>.</li>
        <li><strong>Clean log separation:</strong> <code>__FAAS_RESULT__:</code> marker preserves user <code>print()</code> / <code>console.log()</code> without breaking JSON output.</li>
        <li><strong>Statistical benchmarks:</strong> Computes Min, P50, Mean, P95, Max, Stddev, Cold Start, and Warm Avg across runtimes, plus <code>/metrics/prometheus</code>.</li>
      </ul>
    </td>
  </tr>
</table>

---

## API Usage Example

Invoke any deployed function dynamically at `/invoke/<route>`:

```bash
curl -X POST "http://localhost:8000/invoke/prime-bench" \
  -H "Content-Type: application/json" \
  -d '{"limit": 25000}'
```

Sample response:

```json
{
  "output": {
    "limit": 25000,
    "primes_found": 2762,
    "runtime_hint": "node-v20"
  },
  "telemetry": {
    "execution_id": 7,
    "function_id": 3,
    "version": 1,
    "runtime": "process",
    "is_cold_start": false,
    "init_time_ms": 0.1,
    "exec_duration_ms": 144.3,
    "total_time_ms": 144.45,
    "memory_peak_mb": null,
    "stdout": "Counted 2762 primes up to 25000",
    "stderr": ""
  }
}
```

---

## Quick Start

### Local Development

```bash
# 1. Start the FastAPI backend (http://localhost:8000)
pip install -r requirements.txt
python -m uvicorn backend.app:app --reload --port 8000
```

```bash
# 2. Start the React + Vite console in dev mode (http://localhost:5173)
cd frontend
npm install
npm run dev
```

> **Single-port mode:** Building the frontend (`cd frontend && npm run build`) outputs `frontend/dist`, which FastAPI serves directly at `http://localhost:8000`.

### Automated Tests

```bash
pytest -v
```

Covers FastAPI CRUD, route validation, dynamic `/invoke/:route`, benchmark persistence, Prometheus output, injection resistance, host secret stripping, timeout killing, cold/warm pool reuse, and mocked Docker/gVisor safety guards (`11 passed`).

---

## Deployment

<details>
<summary><strong>Option A: Single-Container Cloud PaaS (Render / Fly.io)</strong></summary>

The root [`Dockerfile`](Dockerfile) compiles the React frontend, installs Python 3.10 + Node.js 20, and serves the entire app on `$PORT`:

- **Render:** Connect your GitHub repo using [`render.yaml`](render.yaml) (auto-provisions PostgreSQL + `/health` checks).
- **Fly.io:** Run `fly launch --no-deploy && fly deploy` using [`fly.toml`](fly.toml).

*Note:* Standard PaaS containers do not expose a Docker socket or `runsc`, so `/system/runtimes` activates the **Isolated Process Sandbox** and marks Docker/gVisor unavailable.

</details>

<details>
<summary><strong>Option B: Full Multi-Runtime Stack (Linux VM + Docker + gVisor)</strong></summary>

```bash
# Optional: install gVisor (runsc) on Ubuntu host
sudo bash gvisor_install.sh

# Start PostgreSQL 16 + FastAPI Backend (Docker socket) + Nginx UI
docker compose -f deployment/docker-compose.yml up --build
```

- **Console UI:** `http://localhost:8080`
- **API Docs (Swagger):** `http://localhost:8000/docs`
- **Prometheus Metrics:** `http://localhost:8000/metrics/prometheus`

</details>

---

## Project Structure

```text
serverless/
├── backend/
│   ├── app.py                  # FastAPI control plane, /invoke/:route, SPA static serving
│   ├── runtime.py              # Shared ExecutionManager & benchmark singleton
│   ├── seed.py                 # Starter functions & baseline telemetry seeding
│   ├── telemetry.py            # Prometheus counters & latency histograms
│   ├── db/database.py          # SQLAlchemy (PostgreSQL / SQLite) + schema migrations
│   ├── models/                 # ORM models & Pydantic v2 validation schemas
│   └── routers/                # /functions and /metrics API routers
├── execution_engine/
│   ├── base.py                 # Base64 payload transport & __FAAS_RESULT__ parser
│   ├── manager.py              # Unified multi-runtime facade & capability probe
│   ├── process_engine.py       # Isolated subprocess sandbox
│   ├── docker_engine.py        # Docker (runc) warm pool + cgroups + idle TTL reaper
│   ├── gvisor_engine.py        # gVisor (runsc) user-space kernel engine
│   ├── performance_comparison.py
│   └── templates/              # Hardened non-root Dockerfiles & Python/JS wrappers
├── frontend/                   # React 18 + TypeScript + Tailwind console
├── deployment/                 # Docker Compose + gVisor setup script
├── docs/
│   ├── PROJECT_GUIDE.md        # Non-technical end-to-end guide & 17 interview Q&As
│   ├── architecture.md         # Component architecture notes
│   └── assets/                 # Console UI screenshots
├── tests/                      # Pytest unit & integration tests
├── Dockerfile                  # Production multi-stage image
├── render.yaml / fly.toml      # PaaS deployment blueprints
└── .github/workflows/ci.yml    # GitHub Actions CI
```

---

## Documentation

- **[Beginner-Friendly End-to-End Guide & Expected Q&A](docs/PROJECT_GUIDE.md)** — Plain-English explanations with analogies, request walkthrough, and 17 interview/reviewer Q&As.
- **[System Architecture Reference](docs/architecture.md)** — Technical breakdown of the control plane, sandboxes, and telemetry.
