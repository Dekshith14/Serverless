import { ArrowUpRight } from "lucide-react";
import type {
  ExecutionRecord,
  RuntimeCapabilitiesResponse,
  SystemMetrics,
} from "../types";
import { LatencyChart } from "./LatencyChart";
import { RuntimeBadge, StatusDot } from "./RuntimeBadge";

interface OverviewViewProps {
  metrics: SystemMetrics | null;
  capabilities: RuntimeCapabilitiesResponse | null;
  recentExecutions: ExecutionRecord[];
  onNavigate: (tab: "functions" | "benchmarks" | "executions") => void;
}

export function OverviewView({
  metrics,
  capabilities,
  recentExecutions,
  onNavigate,
}: OverviewViewProps) {
  const totalFunctions = metrics?.total_functions ?? 0;
  const activeFunctions = metrics?.active_functions ?? 0;
  const totalExecs = metrics?.total_executions ?? 0;
  const successRate = metrics?.success_rate ?? 0;
  const p95 = metrics?.p95_execution_time ?? 0;
  const p50 = metrics?.p50_execution_time ?? 0;
  const coldRate = metrics?.cold_start_rate ?? 0;
  const avgCold = metrics?.avg_cold_start_ms ?? 0;
  const avgWarm = metrics?.avg_warm_ms ?? 0;

  const runtimes = capabilities ? Object.values(capabilities.runtimes) : [];
  const readyRuntimeCount = runtimes.filter((r) => r.available).length;

  return (
    <div className="space-y-6">
      {/* Page header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[28px] leading-[1.15] font-medium tracking-[-0.01em] text-ink-primary">
            System overview
          </h1>
          <p className="mt-1 text-[14px] text-ink-secondary">
            Live execution telemetry, cold-start overhead, and runtime availability
          </p>
        </div>
        <button
          onClick={() => onNavigate("functions")}
          className="btn-primary h-9 px-4 rounded-[8px] text-[14px] font-medium inline-flex items-center gap-2 whitespace-nowrap shrink-0"
        >
          <span>Open functions</span>
          <ArrowUpRight size={16} strokeWidth={1.5} />
        </button>
      </div>

      {/* 4 compact stat cards: numbers, labels, comparison context only */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-card hairline rounded-[12px] p-5">
          <div className="text-[13px] text-ink-secondary">Deployed functions</div>
          <div className="mt-2 text-[28px] leading-none font-medium tabular-nums text-ink-primary">
            {totalFunctions}
          </div>
          <div className="mt-2 font-mono text-[12px] text-ink-muted tabular-nums">
            {activeFunctions} active across {readyRuntimeCount}{" "}
            {readyRuntimeCount === 1 ? "runtime" : "runtimes"}
          </div>
        </div>

        <div className="bg-card hairline rounded-[12px] p-5">
          <div className="text-[13px] text-ink-secondary">Total invocations</div>
          <div className="mt-2 text-[28px] leading-none font-medium tabular-nums text-ink-primary">
            {totalExecs.toLocaleString()}
          </div>
          <div className="mt-2 font-mono text-[12px] text-positive tabular-nums">
            {successRate.toFixed(1)}% success rate
          </div>
        </div>

        <div className="bg-card hairline rounded-[12px] p-5">
          <div className="text-[13px] text-ink-secondary">P95 latency</div>
          <div className="mt-2 text-[28px] leading-none font-medium tabular-nums text-accent">
            {p95.toFixed(1)} <span className="text-[16px] text-ink-secondary">ms</span>
          </div>
          <div className="mt-2 font-mono text-[12px] text-ink-muted tabular-nums">
            P50 median {p50.toFixed(1)} ms
          </div>
        </div>

        <div className="bg-card hairline rounded-[12px] p-5">
          <div className="text-[13px] text-ink-secondary">Cold start rate</div>
          <div className="mt-2 text-[28px] leading-none font-medium tabular-nums text-ink-primary">
            {coldRate.toFixed(1)}%
          </div>
          <div className="mt-2 font-mono text-[12px] text-ink-muted tabular-nums">
            {avgCold.toFixed(1)} ms cold vs {avgWarm.toFixed(1)} ms warm
          </div>
        </div>
      </div>

      {/* Main asymmetric grid: 2/3 chart + 1/3 runtime capabilities */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-card hairline rounded-[12px] p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-[16px] font-medium text-ink-primary">
                Latency and invocation volume
              </h2>
              <p className="text-[13px] text-ink-secondary">
                Hourly execution buckets computed from persisted runs
              </p>
            </div>
            <span className="font-mono text-[12px] text-ink-muted">UTC</span>
          </div>
          <LatencyChart data={metrics?.timeseries ?? []} />
        </div>

        <div className="bg-card hairline rounded-[12px] p-6 flex flex-col justify-between">
          <div>
            <h2 className="text-[16px] font-medium text-ink-primary">
              Runtime isolation tiers
            </h2>
            <p className="text-[13px] text-ink-secondary mt-0.5">
              Host capabilities and invocation share
            </p>

            <div className="mt-4 space-y-3">
              {runtimes.map((rt) => {
                const count = metrics?.virtualization_breakdown?.[rt.id] ?? 0;
                const rtAvg = metrics?.runtime_stats?.[rt.id]?.avg_ms;
                return (
                  <div
                    key={rt.id}
                    className="p-3 rounded-[8px] bg-raised/60 hairline space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <RuntimeBadge runtime={rt.id} />
                        <span className="text-[13px] font-medium text-ink-primary truncate">
                          {rt.label}
                        </span>
                      </div>
                      <span
                        className={`font-mono text-[12px] shrink-0 ${
                          rt.available ? "text-positive" : "text-ink-muted"
                        }`}
                      >
                        {rt.available ? "ready" : "unavailable"}
                      </span>
                    </div>
                    <p className="text-[12px] text-ink-muted leading-4">
                      {rt.isolation}
                    </p>
                    <div className="flex items-center justify-between gap-3 font-mono text-[12px] text-ink-secondary tabular-nums pt-1 hairline-t">
                      <span className="shrink-0">{count} invocations</span>
                      <span className="truncate text-right" title={rt.status}>
                        {rtAvg !== undefined ? `avg ${rtAvg} ms` : rt.status}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {capabilities && (
            <div className="mt-4 pt-3 hairline-t flex items-center justify-between font-mono text-[12px] text-ink-muted">
              <span>
                {capabilities.host.os} ({capabilities.host.arch})
              </span>
              <span>Python {capabilities.host.python_version}</span>
            </div>
          )}
        </div>
      </div>

      {/* Recent invocations table */}
      <div className="bg-card hairline rounded-[12px] overflow-hidden">
        <div className="px-6 py-4 hairline-b flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[16px] font-medium text-ink-primary">
              Recent invocations
            </h2>
            <p className="text-[13px] text-ink-secondary">
              Latest function runs with cold-start and runtime metadata
            </p>
          </div>
          <button
            onClick={() => onNavigate("executions")}
            className="btn-secondary h-8 px-3 rounded-[8px] text-[13px] whitespace-nowrap shrink-0"
          >
            View audit log
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="hairline-b text-[12px] text-ink-muted font-normal">
                <th className="py-3 px-6 font-normal">Function</th>
                <th className="py-3 px-4 font-normal">Runtime</th>
                <th className="py-3 px-4 font-normal">Status</th>
                <th className="py-3 px-4 font-normal">Start type</th>
                <th className="py-3 px-4 font-normal text-right">Init (ms)</th>
                <th className="py-3 px-6 font-normal text-right">Total (ms)</th>
              </tr>
            </thead>
            <tbody className="text-[13px] divide-y divide-[rgba(237,237,237,0.06)]">
              {recentExecutions.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-ink-muted">
                    No executions recorded yet
                  </td>
                </tr>
              ) : (
                recentExecutions.slice(0, 8).map((ex) => (
                  <tr key={ex.id} className="hover:bg-raised/40 transition-colors">
                    <td className="py-3 px-6 font-medium text-ink-primary">
                      {ex.function_name || `fn-${ex.function_id}`}
                    </td>
                    <td className="py-3 px-4">
                      <RuntimeBadge runtime={ex.virtualization} />
                    </td>
                    <td className="py-3 px-4">
                      <StatusDot status={ex.status} />
                    </td>
                    <td className="py-3 px-4 font-mono text-[12px] text-ink-secondary">
                      {ex.is_cold_start ? "cold" : "warm"}
                    </td>
                    <td className="py-3 px-4 text-right font-mono tabular-nums text-ink-secondary">
                      {ex.init_time_ms.toFixed(1)}
                    </td>
                    <td className="py-3 px-6 text-right font-mono tabular-nums text-ink-primary">
                      {ex.execution_time.toFixed(1)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
