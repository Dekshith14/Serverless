from __future__ import annotations

import platform
from typing import Any, Dict, List, Optional

from execution_engine.base import ExecutionResult, RuntimeUnavailableError
from execution_engine.docker_engine import DockerExecutionEngine
from execution_engine.gvisor_engine import GVisorExecutionEngine
from execution_engine.process_engine import ProcessExecutionEngine


class ExecutionManager:
    """
    Unified facade across all supported execution engines:
    - `process`: Isolated local subprocess sandbox (always available for Python, plus Node.js when installed)
    - `docker`: OCI container execution with warm pooling and cgroup limits
    - `gvisor`: User-space kernel isolation via runsc
    """

    def __init__(self):
        self.process_engine = ProcessExecutionEngine()
        self.docker_engine = DockerExecutionEngine()
        self.gvisor_engine = GVisorExecutionEngine()

    @staticmethod
    def normalize_runtime(runtime: Optional[str]) -> str:
        val = (runtime or "process").strip().lower()
        if val in ("gvisor", "runsc"):
            return "gvisor"
        if val in ("docker", "runc"):
            return "docker"
        if val in ("process", "sandbox", "local"):
            return "process"
        return val

    def get_runtime_capabilities(self) -> Dict[str, Any]:
        return {
            "host": {
                "os": platform.system(),
                "arch": platform.machine(),
                "python_version": platform.python_version(),
                "node_available": self.process_engine.node_bin is not None,
            },
            "runtimes": {
                "process": {
                    "id": "process",
                    "label": "Isolated Process Sandbox",
                    "available": True,
                    "isolation": "OS process + sanitized env + rlimit/timeout",
                    "supports_warm_pool": True,
                    "status": "Ready (Python" + (" + Node.js)" if self.process_engine.node_bin else " only)"),
                    "stats": self.process_engine.get_pool_stats(),
                },
                "docker": {
                    "id": "docker",
                    "label": "Docker (runc)",
                    "available": self.docker_engine.available,
                    "isolation": "Linux namespaces + cgroups + read-only rootfs + no-new-privileges",
                    "supports_warm_pool": True,
                    "status": self.docker_engine.status_message,
                    "stats": self.docker_engine.get_pool_stats(),
                },
                "gvisor": {
                    "id": "gvisor",
                    "label": "gVisor (runsc)",
                    "available": self.gvisor_engine.gvisor_available,
                    "isolation": "User-space kernel syscall interception (Sentry)",
                    "supports_warm_pool": False,
                    "status": self.gvisor_engine.status_message,
                    "runtime_name": self.gvisor_engine.runtime_name,
                },
            },
        }

    def available_runtime_ids(self) -> List[str]:
        caps = self.get_runtime_capabilities()["runtimes"]
        return [rt for rt, info in caps.items() if info["available"]]

    def prepare_function(self, function) -> Dict[str, Any]:
        """Build / validate artifacts for the function's configured runtime."""
        rt = self.normalize_runtime(getattr(function, "virtualization", "process"))
        result: Dict[str, Any] = {
            "container_image": getattr(function, "container_image", None),
            "gvisor_image": getattr(function, "gvisor_image", None),
            "build_status": "ready",
            "build_log": "",
        }

        if rt == "docker":
            if not self.docker_engine.available:
                raise RuntimeUnavailableError(self.docker_engine.status_message)
            img = self.docker_engine.build_function_image(function)
            result["container_image"] = img
            result["build_log"] = f"Built Docker image {img}"
            function.container_image = img
            self.docker_engine._warm_function_containers(function, count=1)
        elif rt == "gvisor":
            if not self.gvisor_engine.gvisor_available:
                raise RuntimeUnavailableError(self.gvisor_engine.status_message)
            img = self.gvisor_engine.build_function_image(function)
            result["gvisor_image"] = img
            result["build_log"] = f"Built gVisor image {img}"
        else:
            entry_path = self.process_engine.build_function_workspace(function)
            result["build_log"] = f"Validated and staged sandbox workspace at {entry_path}"

        return result

    def execute(
        self,
        function,
        event_data: Any,
        runtime_override: Optional[str] = None,
        timeout_override: Optional[int] = None,
    ) -> ExecutionResult:
        rt = self.normalize_runtime(runtime_override or getattr(function, "virtualization", "process"))
        timeout = int(timeout_override or getattr(function, "timeout", 30) or 30)

        if rt == "docker":
            if not getattr(function, "container_image", None):
                function.container_image = self.docker_engine.build_function_image(function)
            return self.docker_engine.execute_function(function, event_data, timeout=timeout)
        if rt == "gvisor":
            if not getattr(function, "gvisor_image", None) and not getattr(function, "container_image", None):
                function.gvisor_image = self.gvisor_engine.build_function_image(function)
            return self.gvisor_engine.execute_function(function, event_data, timeout=timeout)
        if rt == "process":
            return self.process_engine.execute_function(function, event_data, timeout=timeout)

        raise ValueError(f"Unsupported runtime: {rt}")

    def cleanup_function(self, function) -> None:
        self.process_engine.cleanup_function(function.id)
        self.docker_engine.invalidate_pool(function.id)
        if getattr(function, "container_image", None):
            self.docker_engine.remove_function_image(function.container_image)
        if getattr(function, "gvisor_image", None):
            self.gvisor_engine.remove_function_image(function.gvisor_image)

    def shutdown(self) -> None:
        self.process_engine.shutdown()
        self.docker_engine.shutdown()
