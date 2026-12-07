import { useEffect, useState } from "react";
import { Gauge } from "lucide-react";
import { api } from "../api";
import type {
  BenchmarkReport,
  RuntimeCapabilitiesResponse,
  ServerlessFunction,
} from "../types";
import { RuntimeBadge } from "./RuntimeBadge";

export function BenchmarksView({
  functions,
  capabilities,
}: {
  functions: ServerlessFunction[];
  capabilities: RuntimeCapabilitiesResponse | null;
}) {
  const [selectedId, setSelectedId] = useState<number>(functions[0]?.id ?? 0);
  const [iterations, setIterations] = useState<number>(6);
  const [payloadText, setPayloadText] = useState<string>('{\n  "limit": 20000\n}');
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<BenchmarkReport | null>(null);

  useEffect(() => {
    if (!selectedId && functions.length > 0) {
      setSelectedId(functions[0].id);
    }
  }, [functions, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api
      .getFunction(selectedId)
      .then((fn) => {
        if (fn.benchmarks && fn.benchmarks.length > 0) {
          setReport(fn.benchmarks[0].results);
        } else {
          setReport(null);
        }
      })
      .catch(() => {});
  }, [selectedId]);

  const availableRuntimes = capabilities
    ? Object.values(capabilities.runtimes).filter((r) => r.available)
    : [];

  const handleRun = async () => {
    if (!selectedId) return;
    setRunning(true);
    setError(null);

    let parsed: unknown = {};
    try {
      parsed = payloadText.trim() ? JSON.parse(payloadText) : {};
    } catch {
      setError("Payload is not valid JSON");
      setRunning(false);
      return;
    }

    try {
      const res = await api.runBenchmark(selectedId, parsed, iterations);
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark failed");
    } finally {
      setRunning(false);
    }
  };

  const runtimeEntries = report ? Object.values(report.runtimes) : [];
  const maxBarMs = Math.max(
    1,
    ...runtimeEntries.map((r) => Math.max(r.p95_ms, r.cold_start_ms ?? 0, r.mean_ms))
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[28px] leading-[1.15] font-medium tracking-[-0.01em] text-ink-primary">
          Runtime benchmarks
        </h1>
        <p className="mt-1 text-[14px] text-ink-secondary">
          Compare cold-start initialization and steady-state latency across active isolation tiers
        </p>
      </div>

      {/* Controls */}
      <div className="bg-card hairline rounded-[12px] p-6 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-[12px] text-ink-secondary mb-1.5">
              Target function
            </label>
            <select
              value={selectedId}
              onChange={(e) => setSelectedId(Number(e.target.value))}
              className="input-surface w-full h-9 px-3 rounded-[8px] text-[13px]"
            >
              {functions.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} ({f.language})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[12px] text-ink-secondary mb-1.5">
              Iterations per runtime
            </label>
            <input
              type="number"
              min={2}
              max={30}
              value={iterations}
              onChange={(e) => setIterations(Number(e.target.value))}
              className="input-surface w-full h-9 px-3 rounded-[8px] font-mono text-[13px] tabular-nums"
            />
          </div>

          <div className="flex items-end">
            <button
              onClick={handleRun}
              disabled={running || !selectedId}
              className="btn-primary w-full h-9 px-4 rounded-[8px] text-[14px] font-medium inline-flex items-center justify-center gap-2"
            >
              <Gauge size={16} strokeWidth={1.5} />
              <span>{running ? "Benchmarking..." : "Run benchmark"}</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-start">
          <div className="md:col-span-2">
            <label className="block text-[12px] text-ink-secondary mb-1.5">
              Benchmark payload (JSON)
            </label>
            <textarea
              rows={3}
              value={payloadText}
              onChange={(e) => setPayloadText(e.target.value)}
              spellCheck={false}
              className="input-surface w-full p-3 rounded-[8px] font-mono text-[12px]"
            />
          </div>
          <div>
            <div className="text-[12px] text-ink-secondary mb-1.5">
              Active runtimes on host
            </div>
            <div className="p-3 rounded-[8px] bg-sidebar hairline space-y-2">
              {availableRuntimes.map((rt) => (
                <div
                  key={rt.id}
                  className="flex items-center justify-between text-[12px]"
                >
                  <RuntimeBadge runtime={rt.id} />
                  <span className="text-ink-muted">{rt.label}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-[8px] bg-negative/10 hairline text-[13px] text-negative">
            {error}
          </div>
        )}
      </div>

      {/* Results */}
      {report && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Bar comparison visual */}
          <div className="lg:col-span-2 bg-card hairline rounded-[12px] p-6 space-y-5">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-[16px] font-medium text-ink-primary">
                  Cold start vs steady-state P95 ({report.function_name})
                </h2>
                <p className="text-[13px] text-ink-secondary">
                  {report.iterations} iterations per runtime · baseline:{" "}
                  {report.baseline_runtime}
                </p>
              </div>
            </div>

            <div className="space-y-5">
              {runtimeEntries.map((entry) => {
                const coldPct = ((entry.cold_start_ms ?? entry.mean_ms) / maxBarMs) * 100;
                const warmPct = ((entry.warm_avg_ms ?? entry.mean_ms) / maxBarMs) * 100;
                const p95Pct = (entry.p95_ms / maxBarMs) * 100;

                return (
                  <div key={entry.runtime} className="space-y-2">
                    <div className="flex items-center justify-between">
                      <RuntimeBadge runtime={entry.runtime} />
                      <span className="font-mono text-[12px] text-ink-secondary tabular-nums">
                        mean {entry.mean_ms.toFixed(2)} ms · p95{" "}
                        {entry.p95_ms.toFixed(2)} ms
                      </span>
                    </div>

                    <div className="space-y-1.5">
                      <div className="flex items-center gap-3">
                        <span className="w-20 font-mono text-[11px] text-ink-muted">
                          Cold start
                        </span>
                        <div className="flex-1 h-2 bg-raised rounded-[2px] overflow-hidden">
                          <div
                            className="h-full bg-warning/80"
                            style={{ width: `${Math.max(2, coldPct)}%` }}
                          />
                        </div>
                        <span className="w-20 text-right font-mono text-[12px] tabular-nums text-ink-primary">
                          {entry.cold_start_ms !== null
                            ? `${entry.cold_start_ms.toFixed(1)} ms`
                            : "—"}
                        </span>
                      </div>

                      <div className="flex items-center gap-3">
                        <span className="w-20 font-mono text-[11px] text-ink-muted">
                          Warm avg
                        </span>
                        <div className="flex-1 h-2 bg-raised rounded-[2px] overflow-hidden">
                          <div
                            className="h-full bg-accent"
                            style={{ width: `${Math.max(2, warmPct)}%` }}
                          />
                        </div>
                        <span className="w-20 text-right font-mono text-[12px] tabular-nums text-ink-primary">
                          {entry.warm_avg_ms !== null
                            ? `${entry.warm_avg_ms.toFixed(1)} ms`
                            : `${entry.mean_ms.toFixed(1)} ms`}
                        </span>
                      </div>

                      <div className="flex items-center gap-3">
                        <span className="w-20 font-mono text-[11px] text-ink-muted">
                          P95
                        </span>
                        <div className="flex-1 h-2 bg-raised rounded-[2px] overflow-hidden">
                          <div
                            className="h-full bg-ink-secondary/60"
                            style={{ width: `${Math.max(2, p95Pct)}%` }}
                          />
                        </div>
                        <span className="w-20 text-right font-mono text-[12px] tabular-nums text-ink-secondary">
                          {entry.p95_ms.toFixed(1)} ms
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Per-iteration sample table */}
          <div className="bg-card hairline rounded-[12px] p-6">
            <h2 className="text-[16px] font-medium text-ink-primary">
              Distribution summary
            </h2>
            <p className="text-[13px] text-ink-secondary mt-0.5 mb-4">
              Statistical spread across runs
            </p>

            <div className="space-y-4">
              {runtimeEntries.map((entry) => {
                const overhead = report.overhead_vs_baseline_pct?.[entry.runtime] ?? 0;
                return (
                  <div
                    key={entry.runtime}
                    className="p-3.5 rounded-[8px] bg-raised/60 hairline space-y-2"
                  >
                    <div className="flex items-center justify-between">
                      <RuntimeBadge runtime={entry.runtime} />
                      <span className="font-mono text-[12px] text-ink-muted tabular-nums">
                        {overhead === 0
                          ? "baseline"
                          : `${overhead > 0 ? "+" : ""}${overhead}% vs base`}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-y-1.5 font-mono text-[12px] tabular-nums pt-1">
                      <span className="text-ink-muted">Min / Max</span>
                      <span className="text-right text-ink-primary">
                        {entry.min_ms.toFixed(1)} / {entry.max_ms.toFixed(1)} ms
                      </span>
                      <span className="text-ink-muted">P50 / P95</span>
                      <span className="text-right text-ink-primary">
                        {entry.p50_ms.toFixed(1)} / {entry.p95_ms.toFixed(1)} ms
                      </span>
                      <span className="text-ink-muted">Stddev</span>
                      <span className="text-right text-ink-secondary">
                        ±{entry.stddev_ms.toFixed(2)} ms
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
