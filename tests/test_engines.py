from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

from execution_engine.base import (
    FunctionTimeoutError,
    RuntimeUnavailableError,
    encode_event_b64,
    parse_runner_output,
)
from execution_engine.docker_engine import DockerExecutionEngine
from execution_engine.gvisor_engine import GVisorExecutionEngine
from execution_engine.process_engine import ProcessExecutionEngine


def _make_fn(**overrides):
    defaults = {
        "id": 999,
        "name": "test-fn",
        "route": "test-fn",
        "language": "python",
        "code": "def main(event):\n    return {'ok': True, 'event': event}\n",
        "timeout": 5,
        "memory_limit_mb": 128,
        "cpu_quota": 0.5,
        "network_enabled": False,
        "env_vars": "{}",
        "virtualization": "process",
        "version": 1,
        "container_image": "img:v1",
        "gvisor_image": "gvisor:v1",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_parse_runner_output_separates_stdout():
    raw = 'hello debug\nline 2\n__FAAS_RESULT__:{"status": "ok"}\n'
    output, stdout = parse_runner_output(raw)
    assert output == {"status": "ok"}
    assert stdout == "hello debug\nline 2"


def test_process_engine_python_cold_warm_and_stdout(tmp_path):
    engine = ProcessExecutionEngine(idle_ttl_seconds=60)
    engine.base_dir = tmp_path
    fn = _make_fn(
        id=101,
        code='def main(event):\n    print("trace line")\n    return {"echo": event["msg"]}\n',
    )

    res1 = engine.execute_function(fn, {"msg": "first"})
    assert res1.is_cold_start is True
    assert res1.output == {"echo": "first"}
    assert res1.stdout == "trace line"

    res2 = engine.execute_function(fn, {"msg": "second"})
    assert res2.is_cold_start is False
    assert res2.output == {"echo": "second"}
    engine.cleanup_function(101)


def test_process_engine_blocks_injection_and_strips_host_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("HOST_SUPER_SECRET", "top-secret-value")
    engine = ProcessExecutionEngine()
    engine.base_dir = tmp_path
    fn = _make_fn(
        id=102,
        env_vars='{"APP_ENV": "sandbox"}',
        code=(
            "import os\n"
            "def main(event):\n"
            "    return {\n"
            "        'payload': event['tricky'],\n"
            "        'leaked': os.environ.get('HOST_SUPER_SECRET'),\n"
            "        'app_env': os.environ.get('APP_ENV'),\n"
            "    }\n"
        ),
    )
    tricky = "'; import os; os.system('echo PWNED'); #"
    res = engine.execute_function(fn, {"tricky": tricky})
    assert res.output["payload"] == tricky
    assert res.output["leaked"] is None
    assert res.output["app_env"] == "sandbox"
    engine.cleanup_function(102)


def test_process_engine_enforces_timeout(tmp_path):
    engine = ProcessExecutionEngine()
    engine.base_dir = tmp_path
    fn = _make_fn(
        id=103,
        timeout=1,
        code="import time\ndef main(event):\n    time.sleep(5)\n    return {'done': True}\n",
    )
    with pytest.raises(FunctionTimeoutError):
        engine.execute_function(fn, {}, timeout=1)
    engine.cleanup_function(103)


def test_process_engine_javascript_async(tmp_path):
    engine = ProcessExecutionEngine()
    if not engine.is_available("javascript"):
        pytest.skip("Node.js not installed")
    engine.base_dir = tmp_path
    fn = _make_fn(
        id=104,
        language="javascript",
        code=(
            "async function main(event) {\n"
            "  console.log('js stdout');\n"
            "  return { doubled: (event.n || 0) * 2 };\n"
            "}\n"
        ),
    )
    res = engine.execute_function(fn, {"n": 21})
    assert res.output == {"doubled": 42}
    assert res.stdout == "js stdout"
    engine.cleanup_function(104)


def test_docker_engine_applies_security_limits_and_pools():
    engine = DockerExecutionEngine.__new__(DockerExecutionEngine)
    engine.pool_size = 2
    engine.container_max_age = 300
    import threading
    import concurrent.futures

    engine._pool_lock = threading.Lock()
    engine.container_pool = {}
    engine._executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    engine._stop_event = threading.Event()
    engine.available = True
    engine.status_message = "mocked"

    mock_container = MagicMock()
    mock_container.id = "abcdef1234567890"
    mock_container.status = "running"
    mock_container.exec_run.return_value = SimpleNamespace(
        exit_code=0,
        output=(b'hi\n__FAAS_RESULT__:{"ok": true}\n', b""),
    )
    mock_container.stats.return_value = {"memory_stats": {"max_usage": 16 * 1024 * 1024}}

    mock_client = MagicMock()
    mock_client.containers.run.return_value = mock_container
    mock_client.containers.get.return_value = mock_container
    engine.client = mock_client

    fn = _make_fn(id=201, virtualization="docker", memory_limit_mb=256, cpu_quota=1.0)
    res1 = engine.execute_function(fn, {"x": 1}, timeout=10)
    assert res1.is_cold_start is True
    assert res1.output == {"ok": True}
    assert res1.stdout == "hi"
    assert res1.memory_peak_mb == 16.0

    # Verify security & cgroup kwargs
    run_kwargs = mock_client.containers.run.call_args.kwargs
    assert run_kwargs["mem_limit"] == "256m"
    assert run_kwargs["nano_cpus"] == 1_000_000_000
    assert run_kwargs["pids_limit"] == 64
    assert run_kwargs["network_disabled"] is True
    assert run_kwargs["read_only"] is True
    assert "no-new-privileges:true" in run_kwargs["security_opt"]

    # Second run reuses warm pool
    res2 = engine.execute_function(fn, {"x": 2}, timeout=10)
    assert res2.is_cold_start is False
    assert res2.output == {"ok": True}
    engine._executor.shutdown(wait=False)


def test_gvisor_engine_refuses_silent_fallback():
    engine = GVisorExecutionEngine.__new__(GVisorExecutionEngine)
    engine.client = MagicMock()
    engine.docker_available = True
    engine.gvisor_available = False
    engine.runtime_name = None
    engine.status_message = "gVisor (runsc) runtime is not registered in Docker"

    fn = _make_fn(id=301, virtualization="gvisor")
    with pytest.raises(RuntimeUnavailableError):
        engine.execute_function(fn, {})
