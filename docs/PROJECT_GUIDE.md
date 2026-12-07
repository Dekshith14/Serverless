# End-to-End Project Guide & Interview Q&A

This guide explains the **Serverless Function Execution Platform** from scratch in plain English—no prior coding or cloud background required—followed by a complete list of expected interview and reviewer questions with clear answers.

---

## Part 1: Plain-English Guide (Zero Coding Background Needed)

### 1. What Problem Does This Project Solve?

Imagine you run an online service where users can submit small pieces of automation logic—like:
- *"Check if an order total adds up correctly"*
- *"Sign a webhook message with a secret key"*
- *"Calculate prime numbers for a math task"*

If you let someone else's code run directly inside your main server without protection, three bad things can happen:
1. **Security breach:** Their code could read your server's passwords, environment secrets, or other users' files.
2. **Crash or freeze:** An infinite loop (`while True:`) or huge memory spike could freeze your entire website for everyone else.
3. **Wasted resources:** Keeping a dedicated computer running 24 hours a day for a task that only takes 0.1 seconds once an hour is expensive.

**Serverless (Function-as-a-Service, or FaaS)** solves this by:
- Letting developers write just a **single function** (a small block of code), instead of managing an entire server.
- Running that function **only when requested**, inside an **isolated sandbox** with strict limits on time, memory, and access.
- Turning it off or putting it on standby when nobody is using it.

Think of this project as a **miniature, observable version of AWS Lambda or Cloudflare Workers** where you can also **test and compare different types of security sandboxes**.

---

### 2. Everyday Analogy: The Three Sandbox Levels

Not all sandboxes are equal. Stronger security usually adds a tiny bit of extra startup time. This platform lets you choose between **three isolation levels** and measure the difference:

| Sandbox Tier | Real-World Analogy | How It Works | Best For |
| :--- | :--- | :--- | :--- |
| **1. Process Sandbox** (`process`) | **A locked desk in a shared office** | Runs the code in a separate operating-system process inside its own temporary folder, with host passwords stripped away and a strict timer. | Fast local testing and cloud PaaS hosts (like Render or Fly.io) that don't allow nested containers. |
| **2. Docker (`runc`)** (`docker`) | **A private studio apartment** | Gives the code its own miniature Linux filesystem, its own memory/CPU cap, read-only walls, and no internet access unless enabled. Shares the building's plumbing (the host OS kernel). | Standard multi-tenant production workloads with fast warm reuse. |
| **3. gVisor (`runsc`)** (`gvisor`) | **A bank vault with a security guard** | Sits between the code and the building's OS kernel. Every single system request the code makes is inspected in user space before reaching the host. | Untrusted third-party or AI-generated code needing maximum isolation. |

---

### 3. Cold Starts vs. Warm Starts (The Coffee Machine Analogy)

Have you noticed how an espresso machine takes 2 minutes to heat up for the **first** cup, but pours the **second** cup in 10 seconds?

Serverless functions behave the exact same way:
- **Cold Start:** The first time a function runs (or after it hasn't been used for a while), the platform has to prepare the workspace or start a fresh container before your code can even begin. That setup time is called **`init_time_ms`**.
- **Warm Start:** To avoid paying that setup cost every time, the platform keeps recently used containers/workspaces ready in a **warm pool**. The next request skips setup (`init_time_ms` is near zero) and runs immediately (**`exec_duration_ms`**).
- **Scale-to-Zero (Idle Reaper):** If a Docker container sits unused in the warm pool for too long (default 5 minutes), a background cleanup worker automatically removes it so memory isn't wasted forever.

Every single run in this app splits and shows **`init`** vs **`exec`** milliseconds so you can see cold starts vs. warm starts with your own eyes.

---

### 4. Step-by-Step: What Happens When You Click "Run Invocation"?

Suppose you deploy a Python function and click **Run invocation** in the web dashboard (or send a web request to `/invoke/validate-order`):

1. **The Web Console (React Frontend)** sends your function ID and JSON input (e.g., `{"items": [...]}`) to the backend API.
2. **The Control Plane (FastAPI Backend)** receives the request, checks that the function exists and is active, and passes the job to a background worker thread so the main server stays responsive for other users.
3. **The Execution Manager** looks up which runtime you asked for (`process`, `docker`, or `gvisor`) and checks whether that runtime is available on the host machine.
4. **Safe Payload Packaging:** Instead of gluing your input directly into a command line (which hackers could abuse), the engine encodes your input into **Base64** (`EVENT_DATA_B64`) and hands it cleanly to the sandbox.
5. **Sandboxed Execution + Stopwatch:**
   - The runner executes your `main(event)` function inside the sandbox.
   - Any `print()` or `console.log()` messages are captured separately from the final JSON answer using a special marker (`__FAAS_RESULT__:`).
   - If the function takes longer than its timeout (e.g., an infinite loop), the engine kills it and records a `timeout` status.
6. **Saving Telemetry & Charts:** The backend saves the result, runtime used, cold/warm status, `init` and `exec` durations, peak memory (when available), and logs into the **Database** (SQLite or PostgreSQL), updates **Prometheus** counters, and sends everything back to your browser.

---

### 5. What Each Screen in the Web Console Does

- **Overview:** The mission control screen. Shows total deployed functions, total invocations, P95 latency (how fast the slowest 5% of requests are), cold-start rate, an hourly latency/volume chart built from real persisted runs, and which runtimes (`process`, `docker`, `gvisor`) are ready on the current host.
- **Functions:** Create, edit, version, and delete Python or JavaScript functions. Includes an interactive **Invoke & console** tab to send JSON payloads, copy a ready-to-run `curl` command, and inspect `stdout`/`stderr` logs alongside the `init` vs `exec` timing bar.
- **Benchmarks:** Runs the same function multiple times in a row across available runtimes and calculates **Cold Start**, **Warm Average**, **Min/Max**, **P50 (median)**, **P95**, and **Standard Deviation** so you can compare isolation tradeoffs scientifically.
- **Executions:** A filterable audit log of every invocation ever run. Clicking any row expands the exact request payload, response payload, captured logs, and timing split.

---

## Part 2: Expected Questions & Answers (Q&A)

### A. Beginner & Product Questions

**Q1. Why not just run user functions inside FastAPI with Python's `exec()`?**
> Because `exec()` runs inside the same process as the API server. User code could read `os.environ` secrets, access the SQLite/PostgreSQL database directly, crash the server with `sys.exit()`, or block all other users with `time.sleep()`. Isolation engines keep untrusted code out of the control plane's memory and environment.

**Q2. What languages does the platform support, and how are functions structured?**
> It supports **Python 3.10** and **Node.js 20 (JavaScript)**, including both synchronous (`def main(event)` / `function main(event)`) and `async` handlers (`async def main(event)` / `async function main(event)`). Every function defines a `main(event)` entrypoint that receives the JSON request payload and returns a JSON-serializable result.

**Q3. What happens if someone tries to use Docker or gVisor on a host where they aren't installed (like Windows without Docker Desktop or a free Render container)?**
> On startup, `ExecutionManager.get_runtime_capabilities()` probes the host. If Docker or gVisor (`runsc`) isn't available, `/system/runtimes` reports them as `unavailable` with a short explanation, the UI disables those options, and users can run everything on the **Isolated Process Sandbox** (`process`). The platform never crashes or lies about what runtime executed the code.

**Q4. Does the dashboard use fake/mock data?**
> No. On a completely empty database, `backend/seed.py` creates 3 realistic starter functions (`order-payload-validator`, `webhook-hmac-signer`, and `prime-compute-bench`) and executes each one twice (once cold, once warm) through the real engine so all charts, P95 metrics, and execution logs reflect genuine measured timings.

---

### B. Architecture & Systems Engineering Questions

**Q5. How does your warm container pooling work, and how do you avoid stale code or memory leaks?**
> In `DockerExecutionEngine` (`execution_engine/docker_engine.py`), containers are kept alive in a `threading.Lock`-protected `container_pool` keyed by `function_id` alongside their `version` and `last_used` timestamp.
> - When a function is updated (`PUT /functions/{id}`), its `version` increments and `invalidate_pool()` removes old-version containers and images so new invocations never run stale code.
> - A background daemon thread (`_reaper_loop`) runs every 30 seconds and removes containers idle longer than `container_max_age` (default 300s), implementing scale-to-zero cleanup.

**Q6. Why did you wrap execution calls in FastAPI's `run_in_threadpool`?**
> Container builds, `subprocess.run`, and Docker SDK calls are synchronous blocking I/O. Calling them directly inside an `async def` FastAPI route would freeze the entire Uvicorn event loop for all concurrent clients. `run_in_threadpool` dispatches blocking execution to Starlette's worker threadpool so `/health`, `/metrics`, and other API requests stay responsive.

**Q7. What is the difference between Docker (`runc`) and gVisor (`runsc`)?**
> Standard Docker containers isolate processes with Linux namespaces and cgroups, but every system call still goes directly to the **shared host Linux kernel**. gVisor introduces a user-space kernel (**Sentry**) that intercepts and handles application syscalls itself before touching the host kernel. That shrinks the kernel attack surface dramatically, at the cost of higher syscall and startup latency—which is exactly what the platform's Benchmark view lets you quantify.

**Q8. Why does `GVisorExecutionEngine` refuse to fall back to standard Docker if `runsc` is missing?**
> Silently falling back from a high-isolation sandbox to `runc` would give operators a false guarantee of security isolation while logging `"gvisor"` in audit records. Instead, `GVisorExecutionEngine` inspects `docker.info()["Runtimes"]` for `runsc`, `runsc-ptrace`, or `runsc-kvm`, and raises `RuntimeUnavailableError` if absent.

**Q9. How do you compute P50 and P95 latency, and why does P95 matter more than average?**
> Averages hide tail spikes caused by cold starts or noisy neighbors. In `backend/routers/metrics.py` and `execution_engine/performance_comparison.py`, latencies are sorted and linearly interpolated at the 50th percentile (median) and 95th percentile (`P95`, meaning 95% of requests completed at or below this time).

**Q10. How is database compatibility handled between local development and cloud production?**
> `backend/db/database.py` reads `DATABASE_URL` from the environment: it connects to **PostgreSQL** (`psycopg2-binary`) in production/Docker Compose and defaults to **SQLite** (`backend/db/serverless.db`) locally. At startup, `ensure_schema_columns()` safely inspects existing tables and adds new columns if an older SQLite database file is present.

---

### C. Security & Reliability Questions

**Q11. How did you fix command injection in function invocations?**
> Passing JSON payloads via string interpolation like `python -c "... json.loads('{event_json}') ..."` allows an attacker to break out of quotes and execute arbitrary shell/Python code. Both the templates and engines encode the payload as Base64 (`EVENT_DATA_B64`), pass it via environment variables (or `stdin`), and decode it safely inside the runner. A unit test (`test_process_engine_blocks_injection_and_strips_host_secrets`) explicitly passes `'; import os; os.system('echo PWNED'); #` to verify it is treated strictly as data.

**Q12. What happens if a user's function uses `print()` or `console.log()`? Doesn't that break JSON parsing?**
> Yes, naively calling `json.loads(stdout)` fails whenever a developer prints debug logs. The wrapper templates print `\n__FAAS_RESULT__:<json>` as the final line. `parse_runner_output()` splits at the last occurrence of `__FAAS_RESULT__:` so all `print()`/`console.log()` lines are preserved in `telemetry.stdout`, while the return object is cleanly parsed as JSON.

**Q13. How are timeouts and resource limits enforced?**
> - **Process Sandbox:** `subprocess.run(..., timeout=timeout)` raises `TimeoutExpired` (mapped to `FunctionTimeoutError` -> HTTP `504`), and on POSIX systems `preexec_fn` applies `RLIMIT_CPU` and `RLIMIT_NOFILE`.
> - **Docker / gVisor:** Containers run with `mem_limit`, `nano_cpus`, `pids_limit=64` (prevents fork bombs), `read_only=True` (with a 32MB `noexec,nosuid` `/tmp`), `security_opt=["no-new-privileges:true"]`, and `network_disabled=True` by default. `DockerExecutionEngine` executes `exec_run` inside a `ThreadPoolExecutor` with `.result(timeout=timeout)` and forcefully removes timed-out containers.

**Q14. How do you prevent user code from reading server secrets in Process Sandbox mode?**
> `_build_sanitized_env()` builds a clean environment dictionary containing only minimal OS path variables plus the function's own configured `env_vars` and `EVENT_DATA_B64`. Host environment variables (like `DATABASE_URL` or API keys) are never inherited by the child process.

---

### D. Deployment, Testing & Future Roadmap Questions

**Q15. How is the application packaged for single-container cloud deployment vs. multi-container VM deployment?**
> - **Single-Container PaaS (`Dockerfile`, `render.yaml`, `fly.toml`):** Stage 1 builds the React app with Node 20; Stage 2 installs Python 3.10 + Node.js 20 + FastAPI, copies `frontend/dist`, and serves both the UI and API on `$PORT` (`8000`).
> - **Full Stack (`deployment/docker-compose.yml`):** Runs PostgreSQL 16, the FastAPI backend with `/var/run/docker.sock` mounted (for real Docker/gVisor containers), and an Nginx frontend container on port `8080`.

**Q16. How are automated tests structured if Docker isn't running in CI or on Windows?**
> `tests/test_engines.py` tests the real `ProcessExecutionEngine` end-to-end (Python, Node.js async, stdout separation, injection resistance, secret stripping, and timeout killing) and uses `unittest.mock.MagicMock` to verify Docker cgroup/security arguments, warm pool reuse, and gVisor's refusal to silently fall back. `tests/test_api.py` runs full FastAPI `TestClient` integration tests against isolated temporary SQLite databases.

**Q17. If you were scaling this for 10,000+ users in production, what would you add next?**
> 1. **JWT / Per-Function API Keys:** Authentication and rate limiting on `/invoke/:route` and control-plane endpoints.
> 2. **Distributed Queue (Redis + Workers):** Decouple image builds and async invocations (`?async=true`) from API nodes so multiple backend replicas can scale horizontally.
> 3. **Custom Package Dependencies & MicroVMs:** Support per-function `requirements.txt`/`package.json` caching and add a Firecracker or WebAssembly (`wasmtime`) runtime tier alongside Docker and gVisor.
