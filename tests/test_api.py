from __future__ import annotations


def test_health_and_runtimes(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert "process" in health.json()["available_runtimes"]

    caps = client.get("/system/runtimes")
    assert caps.status_code == 200
    body = caps.json()
    assert body["runtimes"]["process"]["available"] is True
    assert "host" in body


def test_function_crud_invoke_and_metrics(client):
    payload = {
        "name": "adder-fn",
        "route": "adder",
        "language": "python",
        "code": "def main(event):\n    print('adding numbers')\n    return {'sum': event.get('a', 0) + event.get('b', 0)}\n",
        "timeout": 10,
        "memory_limit_mb": 128,
        "cpu_quota": 0.5,
        "network_enabled": False,
        "env_vars": {"STAGE": "test"},
        "virtualization": "process",
    }

    create_res = client.post("/functions/", json=payload)
    assert create_res.status_code == 201
    fn = create_res.json()
    fn_id = fn["id"]
    assert fn["version"] == 1
    assert fn["build_status"] == "ready"

    # Duplicate route or name returns 409
    dup = client.post("/functions/", json=payload)
    assert dup.status_code == 409

    # Execute via /functions/{id}/execute (cold then warm)
    exec1 = client.post(f"/functions/{fn_id}/execute", json={"a": 3, "b": 4})
    assert exec1.status_code == 200
    d1 = exec1.json()
    assert d1["output"] == {"sum": 7}
    assert d1["telemetry"]["is_cold_start"] is True
    assert d1["telemetry"]["stdout"] == "adding numbers"

    exec2 = client.post(f"/functions/{fn_id}/execute", json={"a": 10, "b": 15})
    assert exec2.status_code == 200
    d2 = exec2.json()
    assert d2["output"] == {"sum": 25}
    assert d2["telemetry"]["is_cold_start"] is False

    # Invoke dynamically via /invoke/{route}
    dyn = client.post("/invoke/adder", json={"a": 100, "b": 23})
    assert dyn.status_code == 200
    assert dyn.json()["output"] == {"sum": 123}

    # Update increments version and invalidates warm cache
    updated_payload = {**payload, "code": "def main(event):\n    return {'sum': 999}\n"}
    upd = client.put(f"/functions/{fn_id}", json=updated_payload)
    assert upd.status_code == 200
    assert upd.json()["version"] == 2

    exec3 = client.post(f"/functions/{fn_id}/execute", json={})
    assert exec3.status_code == 200
    assert exec3.json()["output"] == {"sum": 999}
    assert exec3.json()["telemetry"]["is_cold_start"] is True

    # Metrics endpoints reflect real runs
    fn_metrics = client.get(f"/metrics/function/{fn_id}")
    assert fn_metrics.status_code == 200
    assert fn_metrics.json()["total_executions"] == 4
    assert fn_metrics.json()["success_rate"] == 100.0

    sys_metrics = client.get("/metrics/system")
    assert sys_metrics.status_code == 200
    assert sys_metrics.json()["total_executions"] >= 3
    assert len(sys_metrics.json()["timeseries"]) >= 1

    # Prometheus metrics endpoint
    prom = client.get("/metrics/prometheus")
    assert prom.status_code == 200
    assert "faas_invocations_total" in prom.text

    # Delete returns 204 and cascades
    del_res = client.delete(f"/functions/{fn_id}")
    assert del_res.status_code == 204
    assert client.get(f"/functions/{fn_id}").status_code == 404


def test_benchmark_persistence(client):
    create_res = client.post(
        "/functions/",
        json={
            "name": "bench-fn",
            "route": "bench-fn",
            "language": "python",
            "code": "def main(event):\n    return {'x': sum(range(1000))}\n",
            "virtualization": "process",
        },
    )
    assert create_res.status_code == 201
    fn_id = create_res.json()["id"]

    bench = client.post(
        f"/functions/{fn_id}/benchmark",
        json={"payload": {}, "iterations": 4, "runtimes": ["process"]},
    )
    assert bench.status_code == 200
    body = bench.json()
    assert body["iterations"] == 4
    assert body["runtimes"]["process"]["p95_ms"] >= 0

    history = client.get(f"/functions/{fn_id}/benchmarks")
    assert history.status_code == 200
    assert len(history.json()) == 1


def test_validation_rejects_bad_route(client):
    res = client.post(
        "/functions/",
        json={
            "name": "bad-route-fn",
            "route": "bad route/with spaces",
            "language": "python",
            "code": "def main(event): return {}",
        },
    )
    assert res.status_code == 422
