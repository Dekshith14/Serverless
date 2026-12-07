from __future__ import annotations

import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from execution_engine.base import (
    ExecutionResult,
    FunctionTimeoutError,
    RuntimeUnavailableError,
    encode_event_b64,
    parse_env_vars,
    parse_runner_output,
    render_function_source,
)


class ProcessExecutionEngine:
    """
    Isolated local subprocess sandbox engine.

    Executes functions inside per-function temporary workspaces with:
    - Sanitized environment variables (host secrets stripped)
    - Base64-encoded payload transport (no shell interpolation)
    - Strict wall-clock timeout enforcement
    - POSIX resource limits (RLIMIT_CPU / RLIMIT_NOFILE) when available
    - Warm workspace cache with idle TTL tracking for cold/warm metrics
    """

    def __init__(self, idle_ttl_seconds: int = 300):
        self.base_dir = Path(tempfile.gettempdir()) / "serverless_process_sandboxes"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.idle_ttl_seconds = idle_ttl_seconds
        self._lock = threading.Lock()
        self._warm_cache: Dict[int, Dict[str, Any]] = {}
        self.python_bin = sys.executable
        self.node_bin = shutil.which("node")

    def is_available(self, language: Optional[str] = None) -> bool:
        if language == "javascript":
            return self.node_bin is not None
        return True

    def build_function_workspace(self, function) -> str:
        """Write rendered function wrapper to an isolated workspace and syntax-check it."""
        func_dir = self.base_dir / f"fn_{function.id}_v{getattr(function, 'version', 1)}"
        func_dir.mkdir(parents=True, exist_ok=True)

        filename, source = render_function_source(function.language, function.code)
        target_path = func_dir / filename
        target_path.write_text(source, encoding="utf-8")

        if function.language.lower() == "python":
            py_compile.compile(str(target_path), doraise=True)
        elif function.language.lower() == "javascript":
            if not self.node_bin:
                raise RuntimeUnavailableError("Node.js binary is not installed on this host")
            check = subprocess.run(
                [self.node_bin, "--check", str(target_path)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if check.returncode != 0:
                raise SyntaxError(check.stderr.strip() or "JavaScript syntax error")

        return str(target_path)

    def cleanup_function(self, function_id: int) -> None:
        with self._lock:
            self._warm_cache.pop(function_id, None)
        for path in self.base_dir.glob(f"fn_{function_id}_v*"):
            shutil.rmtree(path, ignore_errors=True)

    def _build_sanitized_env(self, function, event_b64: str) -> Dict[str, str]:
        env: Dict[str, str] = {
            "EVENT_DATA_B64": event_b64,
            "PYTHONUNBUFFERED": "1",
            "NODE_ENV": "production",
        }
        # Minimal PATH / Windows system root so python/node run reliably without leaking secrets
        for safe_key in ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TMP", "TEMP"):
            if safe_key in os.environ:
                env[safe_key] = os.environ[safe_key]

        user_env = parse_env_vars(getattr(function, "env_vars", None))
        # Prevent overriding internal transport variable
        user_env.pop("EVENT_DATA_B64", None)
        env.update(user_env)
        return env

    def _posix_preexec(self, timeout: int):
        if os.name != "posix":
            return None

        def _apply_limits():
            try:
                import resource

                resource.setrlimit(resource.RLIMIT_CPU, (timeout + 1, timeout + 1))
                resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
            except Exception:
                pass

        return _apply_limits

    def execute_function(self, function, event_data: Any, timeout: int = 30) -> ExecutionResult:
        lang = function.language.lower()
        if not self.is_available(lang):
            raise RuntimeUnavailableError(f"Runtime for language '{lang}' is unavailable")

        version = getattr(function, "version", 1)
        init_start = time.perf_counter()
        is_cold_start = False

        with self._lock:
            cached = self._warm_cache.get(function.id)
            now = time.time()
            if (
                not cached
                or cached["version"] != version
                or (now - cached["last_used"]) > self.idle_ttl_seconds
                or not Path(cached["entry_path"]).exists()
            ):
                is_cold_start = True

        if is_cold_start:
            entry_path = self.build_function_workspace(function)
        else:
            entry_path = cached["entry_path"]  # type: ignore[index]

        init_time_ms = (time.perf_counter() - init_start) * 1000.0

        cmd = [self.python_bin, entry_path] if lang == "python" else [self.node_bin, entry_path]  # type: ignore[list-item]
        event_b64 = encode_event_b64(event_data)
        env = self._build_sanitized_env(function, event_b64)
        work_dir = str(Path(entry_path).parent)

        exec_start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd,
                cwd=work_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                preexec_fn=self._posix_preexec(timeout),
            )
        except subprocess.TimeoutExpired as exc:
            raise FunctionTimeoutError(f"Function timed out after {timeout}s") from exc

        exec_duration_ms = (time.perf_counter() - exec_start) * 1000.0

        with self._lock:
            self._warm_cache[function.id] = {
                "version": version,
                "entry_path": entry_path,
                "last_used": time.time(),
            }

        if proc.returncode != 0:
            err_detail = proc.stderr.strip() or proc.stdout.strip() or f"Exit code {proc.returncode}"
            raise RuntimeError(err_detail)

        parsed_output, user_stdout = parse_runner_output(proc.stdout)
        return ExecutionResult(
            output=parsed_output,
            stdout=user_stdout,
            stderr=proc.stderr.strip(),
            init_time_ms=round(init_time_ms, 3),
            exec_duration_ms=round(exec_duration_ms, 3),
            total_time_ms=round(init_time_ms + exec_duration_ms, 3),
            is_cold_start=is_cold_start,
            memory_peak_mb=None,
            runtime="process",
        )

    def get_pool_stats(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            active = {
                fn_id: {
                    "version": info["version"],
                    "idle_seconds": round(now - info["last_used"], 1),
                }
                for fn_id, info in self._warm_cache.items()
            }
            return {"warm_workspaces": len(active), "functions": active}

    def shutdown(self) -> None:
        with self._lock:
            self._warm_cache.clear()
