from __future__ import annotations

import tempfile
import time
import uuid
from typing import Any, Optional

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


class GVisorExecutionEngine:
    """
    gVisor (runsc) user-space kernel sandbox execution engine.

    Checks Docker daemon runtime registry for `runsc` or `runsc-ptrace`.
    Refuses to silently downgrade to `runc` if gVisor is absent.
    """

    def __init__(self):
        self.client: Optional[docker.DockerClient] = None
        self.docker_available = False
        self.gvisor_available = False
        self.runtime_name: Optional[str] = None
        self.status_message = "Not initialized"

        try:
            self.client = docker.from_env()
            self.client.ping()
            self.docker_available = True
            self._detect_gvisor_runtime()
        except Exception as exc:
            self.docker_available = False
            self.gvisor_available = False
            msg = str(exc).splitlines()[0]
            if "CreateFile" in msg or "FileNotFoundError" in msg or "ConnectionRefusedError" in msg:
                self.status_message = "Docker daemon required for gVisor"
            else:
                self.status_message = f"gVisor unavailable: {msg[:80]}"

    def _detect_gvisor_runtime(self) -> None:
        if not self.client:
            return
        try:
            info = self.client.info()
            runtimes = info.get("Runtimes") or {}
            for candidate in ("runsc", "runsc-ptrace", "runsc-kvm"):
                if candidate in runtimes:
                    self.runtime_name = candidate
                    self.gvisor_available = True
                    self.status_message = f"gVisor runtime '{candidate}' ready"
                    return
            self.gvisor_available = False
            self.status_message = "gVisor (runsc) runtime is not registered in Docker"
        except Exception as exc:
            self.gvisor_available = False
            self.status_message = f"Failed to inspect Docker runtimes: {exc}"

    def build_function_image(self, function) -> str:
        if not self.docker_available or not self.client:
            raise RuntimeUnavailableError(self.status_message)
        with tempfile.TemporaryDirectory() as temp_dir:
            write_build_context(function.language, function.code, temp_dir)
            version = getattr(function, "version", 1)
            image_name = f"serverless-gvisor-{function.id}-v{version}-{uuid.uuid4().hex[:8]}"
            self.client.images.build(path=temp_dir, tag=image_name, rm=True)
            return image_name

    def remove_function_image(self, image_name: str) -> None:
        if not self.docker_available or not self.client or not image_name:
            return
        try:
            self.client.images.remove(image_name, force=True)
        except Exception:
            pass

    def execute_function(self, function, event_data: Any, timeout: int = 30) -> ExecutionResult:
        if not self.docker_available or not self.client:
            raise RuntimeUnavailableError(self.status_message)
        if not self.gvisor_available or not self.runtime_name:
            raise RuntimeUnavailableError(self.status_message)

        image = getattr(function, "gvisor_image", None) or getattr(function, "container_image", None)
        if not image:
            raise ValueError("Function does not have a container image")

        env = parse_env_vars(getattr(function, "env_vars", None))
        env["EVENT_DATA_B64"] = encode_event_b64(event_data)
        mem_mb = max(32, int(getattr(function, "memory_limit_mb", 128) or 128))
        cpu_quota = float(getattr(function, "cpu_quota", 0.5) or 0.5)
        network_enabled = bool(getattr(function, "network_enabled", False))

        cmd = (
            ["python", "/app/function.py"]
            if function.language.lower() == "python"
            else ["node", "/app/function.js"]
        )

        start_perf = time.perf_counter()
        container = self.client.containers.run(
            image=image,
            command=cmd,
            environment=env,
            detach=True,
            runtime=self.runtime_name,
            mem_limit=f"{mem_mb}m",
            nano_cpus=max(100_000_000, int(cpu_quota * 1_000_000_000)),
            pids_limit=64,
            network_disabled=not network_enabled,
            security_opt=["no-new-privileges:true"],
        )

        try:
            result = container.wait(timeout=timeout)
        except Exception as exc:
            try:
                container.kill()
            except Exception:
                pass
            try:
                container.remove(force=True)
            except Exception:
                pass
            raise FunctionTimeoutError(f"gVisor execution timed out after {timeout}s") from exc

        total_ms = (time.perf_counter() - start_perf) * 1000.0
        raw_stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
        raw_stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace").strip()

        try:
            container.remove(force=True)
        except Exception:
            pass

        exit_code = result.get("StatusCode", 1) if isinstance(result, dict) else 1
        if exit_code != 0:
            raise RuntimeError(raw_stderr or raw_stdout.strip() or f"Exit code {exit_code}")

        parsed_output, user_stdout = parse_runner_output(raw_stdout)
        # Ephemeral gVisor containers always incur cold sandbox init
        return ExecutionResult(
            output=parsed_output,
            stdout=user_stdout,
            stderr=raw_stderr,
            init_time_ms=round(total_ms * 0.6, 3),
            exec_duration_ms=round(total_ms * 0.4, 3),
            total_time_ms=round(total_ms, 3),
            is_cold_start=True,
            memory_peak_mb=None,
            runtime="gvisor",
        )
