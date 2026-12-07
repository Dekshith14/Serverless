from __future__ import annotations

import statistics
from typing import Any, Dict, List, Optional

from execution_engine.manager import ExecutionManager


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return round(sorted_vals[f], 3)
    val = sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)
    return round(val, 3)


class PerformanceComparison:
    """
    Benchmarks a function across available runtimes (`process`, `docker`, `gvisor`)
    and computes cold start vs. warm P50/P95/mean/stddev telemetry.
    """

    def __init__(self, manager: Optional[ExecutionManager] = None):
        self.manager = manager or ExecutionManager()

    def run_benchmark(
        self,
        function,
        event_data: Any,
        iterations: int = 5,
        runtimes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        iterations = max(2, min(int(iterations), 50))
        available = self.manager.available_runtime_ids()
        if runtimes:
            selected = [self.manager.normalize_runtime(r) for r in runtimes if self.manager.normalize_runtime(r) in available]
        else:
            selected = available

        if not selected:
            raise RuntimeError("No execution runtimes available for benchmarking")

        runtime_results: Dict[str, Any] = {}
        for rt in selected:
            # Force cold start on first iteration by clearing cached pool/workspace
            if rt == "process":
                self.manager.process_engine.cleanup_function(function.id)
            elif rt == "docker":
                self.manager.docker_engine.invalidate_pool(function.id)
                if not getattr(function, "container_image", None):
                    function.container_image = self.manager.docker_engine.build_function_image(function)
            elif rt == "gvisor":
                if not getattr(function, "gvisor_image", None) and not getattr(function, "container_image", None):
                    function.gvisor_image = self.manager.gvisor_engine.build_function_image(function)

            samples: List[Dict[str, Any]] = []
            for idx in range(iterations):
                res = self.manager.execute(function, event_data, runtime_override=rt)
                samples.append(
                    {
                        "iteration": idx + 1,
                        "total_ms": res.total_time_ms,
                        "init_ms": res.init_time_ms,
                        "exec_ms": res.exec_duration_ms,
                        "is_cold_start": res.is_cold_start,
                    }
                )

            totals = [s["total_ms"] for s in samples]
            sorted_totals = sorted(totals)
            cold_samples = [s["total_ms"] for s in samples if s["is_cold_start"]]
            warm_samples = [s["total_ms"] for s in samples if not s["is_cold_start"]]

            runtime_results[rt] = {
                "runtime": rt,
                "iterations": iterations,
                "samples": samples,
                "times_ms": totals,
                "min_ms": round(min(totals), 3),
                "max_ms": round(max(totals), 3),
                "mean_ms": round(statistics.mean(totals), 3),
                "p50_ms": _percentile(sorted_totals, 50),
                "p95_ms": _percentile(sorted_totals, 95),
                "stddev_ms": round(statistics.stdev(totals), 3) if len(totals) > 1 else 0.0,
                "cold_start_ms": round(statistics.mean(cold_samples), 3) if cold_samples else None,
                "warm_avg_ms": round(statistics.mean(warm_samples), 3) if warm_samples else None,
            }

        baseline_rt = "process" if "process" in runtime_results else next(iter(runtime_results))
        baseline_mean = runtime_results[baseline_rt]["mean_ms"] or 1.0
        overhead_vs_baseline = {
            rt: round(((data["mean_ms"] / baseline_mean) - 1.0) * 100.0, 2)
            for rt, data in runtime_results.items()
        }

        return {
            "function_id": function.id,
            "function_name": function.name,
            "language": function.language,
            "iterations": iterations,
            "runtimes": runtime_results,
            "baseline_runtime": baseline_rt,
            "overhead_vs_baseline_pct": overhead_vs_baseline,
        }
