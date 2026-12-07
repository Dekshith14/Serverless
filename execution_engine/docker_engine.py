from __future__ import annotations

import concurrent.futures
import tempfile
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

import docker

from execution_engine.base import (
    ExecutionResult,
    FunctionTimeoutError,
    RuntimeUnavailableError,
    encode_event_b64,
    parse_env_vars,
    parse_runner_output,
    write_build_context,
)


class DockerExecutionEngine:
    """
    Docker-based execution engine with:
    - Thread-safe warm container pool
    - Background idle TTL reaper (scale-to-zero)
    - Resource limits (memory, CPU, PIDs, network isolation, no-new-privileges)
    - Real execution timeout enforcement
    - Injection-safe base64 payload passing
    """

    def __init__(self, pool_size: int = 2, idle_ttl_seconds: int = 300):
        self.pool_size = pool_size
        self.container_max_age = idle_ttl_seconds
        self._pool_lock = threading.Lock()
        self.container_pool: Dict[int, List[Dict[str, Any]]] = {}
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=8)
        self._stop_event = threading.Event()
        self.client: Optional[docker.DockerClient] = None
        self.available = False
        self.status_message = "Not initialized"

        try:
            self.client = docker.from_env()
            self.client.ping()
            self.available = True
            self.status_message = "Connected to Docker daemon"
            self._reaper_thread = threading.Thread(
                target=self._reaper_loop, name="docker-pool-reaper", daemon=True
            )
            self._reaper_thread.start()
        except Exception as exc:
            self.available = False
            msg = str(exc).splitlines()[0]
            if "CreateFile" in msg or "FileNotFoundError" in msg or "ConnectionRefusedError" in msg:
                self.status_message = "Docker daemon not running"
            else:
                self.status_message = f"Docker unavailable: {msg[:80]}"

    def _require_available(self) -> docker.DockerClient:
        if not self.available or self.client is None:
            raise RuntimeUnavailableError(self.status_message)
        return self.client

    def _reaper_loop(self) -> None:
        while not self._stop_event.wait(30):
            try:
                self.reap_idle_containers()
            except Exception:
                pass

    def reap_idle_containers(self) -> int:
        if not self.available or self.client is None:
            return 0
        now = time.time()
        to_remove: List[str] = []

        with self._pool_lock:
            for fn_id, items in list(self.container_pool.items()):
                fresh = []
                for item in items:
                    if (now - item["last_used"]) > self.container_max_age:
                        to_remove.append(item["id"])
                    else:
                        fresh.append(item)
                if fresh:
                    self.container_pool[fn_id] = fresh
                else:
                    self.container_pool.pop(fn_id, None)

        removed = 0
        for cid in to_remove:
            try:
                container = self.client.containers.get(cid)
                container.remove(force=True)
                removed += 1
            except Exception:
                pass
        return removed

    def build_function_image(self, function) -> str:
        client = self._require_available()
        with tempfile.TemporaryDirectory() as temp_dir:
            write_build_context(function.language, function.code, temp_dir)
            version = getattr(function, "version", 1)
            image_name = f"serverless-fn-{function.id}-v{version}-{uuid.uuid4().hex[:8]}"
            image, build_logs = client.images.build(path=temp_dir, tag=image_name, rm=True)
            return image_name

    def remove_function_image(self, image_name: str) -> None:
        if not self.available or self.client is None or not image_name:
            return
        try:
            self.client.images.remove(image_name, force=True)
        except Exception:
            pass

    def invalidate_pool(self, function_id: int) -> None:
        if not self.available or self.client is None:
            return
        with self._pool_lock:
            items = self.container_pool.pop(function_id, [])
        for item in items:
            try:
                self.client.containers.get(item["id"]).remove(force=True)
            except Exception:
                pass

    def _container_kwargs(self, function) -> Dict[str, Any]:
        mem_mb = max(32, int(getattr(function, "memory_limit_mb", 128) or 128))
        cpu_quota = float(getattr(function, "cpu_quota", 0.5) or 0.5)
        network_enabled = bool(getattr(function, "network_enabled", False))
        return {
            "mem_limit": f"{mem_mb}m",
            "nano_cpus": max(100_000_000, int(cpu_quota * 1_000_000_000)),
            "pids_limit": 64,
            "network_disabled": not network_enabled,
            "security_opt": ["no-new-privileges:true"],
            "read_only": True,
            "tmpfs": {"/tmp": "rw,noexec,nosuid,size=32m"},
        }

    def _create_warm_container(self, function) -> Any:
        client = self._require_available()
        kwargs = self._container_kwargs(function)
        return client.containers.run(
            image=function.container_image,
            detach=True,
            command=["tail", "-f", "/dev/null"],
            **kwargs,
        )

    def _warm_function_containers(self, function, count: int = 1) -> None:
        if not self.available or not getattr(function, "container_image", None):
            return
        target = min(count, self.pool_size)
        with self._pool_lock:
            existing = len(self.container_pool.get(function.id, []))
        needed = max(0, target - existing)
        for _ in range(needed):
            try:
                container = self._create_warm_container(function)
                with self._pool_lock:
                    self.container_pool.setdefault(function.id, []).append(
                        {"id": container.id, "last_used": time.time(), "version": getattr(function, "version", 1)}
                    )
            except Exception:
                break

    def _acquire_container(self, function):
        client = self._require_available()
        version = getattr(function, "version", 1)
        pooled_info = None

        with self._pool_lock:
            pool = self.container_pool.get(function.id, [])
            while pool:
                candidate = pool.pop(0)
                if candidate.get("version") == version:
                    pooled_info = candidate
                    break
                # Stale version: destroy outside lock
                try:
                    client.containers.get(candidate["id"]).remove(force=True)
                except Exception:
                    pass

        if pooled_info:
            try:
                container = client.containers.get(pooled_info["id"])
                container.reload()
                if container.status == "running":
                    return container, False
                container.remove(force=True)
            except Exception:
                pass

        # Cold start: create & start a fresh container
        container = self._create_warm_container(function)
        return container, True

    def _release_container(self, container, function) -> None:
        try:
            container.reload()
            if container.status != "running":
                container.remove(force=True)
                return
            with self._pool_lock:
                pool = self.container_pool.setdefault(function.id, [])
                if len(pool) < self.pool_size:
                    pool.append(
                        {
                            "id": container.id,
                            "last_used": time.time(),
                            "version": getattr(function, "version", 1),
                        }
                    )
                    return
            container.remove(force=True)
        except Exception:
            try:
                container.remove(force=True)
            except Exception:
                pass

    def _read_memory_peak_mb(self, container) -> Optional[float]:
        try:
            stats = container.stats(stream=False)
            mem_bytes = stats.get("memory_stats", {}).get("max_usage") or stats.get("memory_stats", {}).get("usage")
            if mem_bytes:
                return round(mem_bytes / (1024 * 1024), 2)
        except Exception:
            pass
        return None

    def execute_function(self, function, event_data: Any, timeout: int = 30) -> ExecutionResult:
        self._require_available()
        if not getattr(function, "container_image", None):
            raise ValueError("Function does not have a Docker container image")

        init_start = time.perf_counter()
        container, is_cold_start = self._acquire_container(function)
        init_time_ms = (time.perf_counter() - init_start) * 1000.0

        env = parse_env_vars(getattr(function, "env_vars", None))
        env["EVENT_DATA_B64"] = encode_event_b64(event_data)
        cmd = (
            ["python", "/app/function.py"]
            if function.language.lower() == "python"
            else ["node", "/app/function.js"]
        )

        exec_start = time.perf_counter()
        future = self._executor.submit(
            container.exec_run,
            cmd=cmd,
            environment=env,
            demux=True,
        )
        try:
            exec_result = future.result(timeout=timeout)
        except concurrent.futures.TimeoutError as exc:
            try:
                container.remove(force=True)
            except Exception:
                pass
            raise FunctionTimeoutError(f"Function timed out after {timeout}s") from exc
        except Exception as exc:
            try:
                container.remove(force=True)
            except Exception:
                pass
            raise RuntimeError(f"Container execution error: {exc}") from exc

        exec_duration_ms = (time.perf_counter() - exec_start) * 1000.0
        stdout_bytes, stderr_bytes = exec_result.output if isinstance(exec_result.output, tuple) else (exec_result.output, b"")
        raw_stdout = (stdout_bytes or b"").decode("utf-8", errors="replace")
        raw_stderr = (stderr_bytes or b"").decode("utf-8", errors="replace").strip()

        if exec_result.exit_code != 0:
            try:
                container.remove(force=True)
            except Exception:
                pass
            raise RuntimeError(raw_stderr or raw_stdout.strip() or f"Exit code {exec_result.exit_code}")

        memory_peak_mb = self._read_memory_peak_mb(container)
        self._release_container(container, function)

        parsed_output, user_stdout = parse_runner_output(raw_stdout)
        return ExecutionResult(
            output=parsed_output,
            stdout=user_stdout,
            stderr=raw_stderr,
            init_time_ms=round(init_time_ms, 3),
            exec_duration_ms=round(exec_duration_ms, 3),
            total_time_ms=round(init_time_ms + exec_duration_ms, 3),
            is_cold_start=is_cold_start,
            memory_peak_mb=memory_peak_mb,
            runtime="docker",
        )

    def get_pool_stats(self) -> Dict[str, Any]:
        with self._pool_lock:
            return {
                "available": self.available,
                "warm_containers": sum(len(v) for v in self.container_pool.values()),
                "functions": {fn_id: len(items) for fn_id, items in self.container_pool.items()},
            }

    def shutdown(self) -> None:
        self._stop_event.set()
        if self.available and self.client is not None:
            with self._pool_lock:
                all_items = [item for items in self.container_pool.values() for item in items]
                self.container_pool.clear()
            for item in all_items:
                try:
                    self.client.containers.get(item["id"]).remove(force=True)
                except Exception:
                    pass
        self._executor.shutdown(wait=False)
