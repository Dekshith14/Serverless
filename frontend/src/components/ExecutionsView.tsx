import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { ExecutionRecord, ServerlessFunction } from "../types";
import { RuntimeBadge, StatusDot, TimingSplitBar } from "./RuntimeBadge";

function formatJson(raw: string | null | undefined, fallback: string): string {
  if (!raw) return fallback;
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

export function ExecutionsView({
  functions,
}: {
  functions: ServerlessFunction[];
}) {
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [functionId, setFunctionId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [runtimeFilter, setRuntimeFilter] = useState<string>("");
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getExecutions({
        function_id: functionId ? Number(functionId) : undefined,
        status: statusFilter || undefined,
        runtime: runtimeFilter || undefined,
        limit: 60,
      });
      setExecutions(res.items);
      setTotal(res.total);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [functionId, statusFilter, runtimeFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[28px] leading-[1.15] font-medium tracking-[-0.01em] text-ink-primary">
            Execution audit log
          </h1>
          <p className="mt-1 text-[14px] text-ink-secondary">
            Filterable invocation trace with cold-start split and captured stdout
          </p>
        </div>

        <button
          onClick={load}
          disabled={loading}
          className="btn-secondary h-9 px-3.5 rounded-[8px] text-[13px] inline-flex items-center gap-2"
        >
          <RefreshCw size={15} strokeWidth={1.5} className={loading ? "animate-spin" : ""} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Filters */}
      <div className="bg-card hairline rounded-[12px] p-4 flex flex-wrap items-center gap-3">
        <select
          value={functionId}
          onChange={(e) => setFunctionId(e.target.value)}
          className="input-surface h-9 px-3 rounded-[8px] text-[13px]"
        >
          <option value="">All functions</option>
          {functions.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>

        <select
          value={runtimeFilter}
          onChange={(e) => setRuntimeFilter(e.target.value)}
          className="input-surface h-9 px-3 rounded-[8px] text-[13px]"
        >
          <option value="">All runtimes</option>
          <option value="process">process</option>
          <option value="docker">docker</option>
          <option value="gvisor">gvisor</option>
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-surface h-9 px-3 rounded-[8px] text-[13px]"
        >
          <option value="">All statuses</option>
          <option value="success">success</option>
          <option value="error">error</option>
          <option value="timeout">timeout</option>
        </select>

        <span className="ml-auto font-mono text-[12px] text-ink-muted tabular-nums">
          {total} total records
        </span>
      </div>

      {/* Table */}
      <div className="bg-card hairline rounded-[12px] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="hairline-b text-[12px] text-ink-muted">
                <th className="py-3 px-4 w-8" />
                <th className="py-3 px-4 font-normal">Timestamp</th>
                <th className="py-3 px-4 font-normal">Function</th>
                <th className="py-3 px-4 font-normal">Runtime</th>
                <th className="py-3 px-4 font-normal">Status</th>
                <th className="py-3 px-4 font-normal">Start</th>
                <th className="py-3 px-4 font-normal text-right">Init (ms)</th>
                <th className="py-3 px-6 font-normal text-right">Total (ms)</th>
              </tr>
            </thead>
            <tbody className="text-[13px] divide-y divide-[rgba(237,237,237,0.06)]">
              {executions.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-ink-muted">
                    No matching executions
                  </td>
                </tr>
              ) : (
                executions.map((ex) => {
                  const isOpen = expandedId === ex.id;
                  const ts = new Date(ex.start_time * 1000).toLocaleString();
                  return (
                    <>
                      <tr
                        key={ex.id}
                        onClick={() => setExpandedId(isOpen ? null : ex.id)}
                        className="cursor-pointer hover:bg-raised/50 transition-colors"
                      >
                        <td className="py-3 px-4 text-ink-muted">
                          {isOpen ? (
                            <ChevronDown size={15} strokeWidth={1.5} />
                          ) : (
                            <ChevronRight size={15} strokeWidth={1.5} />
                          )}
                        </td>
                        <td className="py-3 px-4 font-mono text-[12px] text-ink-secondary tabular-nums">
                          {ts}
                        </td>
                        <td className="py-3 px-4 font-medium text-ink-primary">
                          {ex.function_name || `fn-${ex.function_id}`}
                          <span className="ml-2 font-mono text-[11px] text-ink-muted">
                            v{ex.version}
                          </span>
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
                      {isOpen && (
                        <tr key={`${ex.id}-detail`} className="bg-sidebar/70">
                          <td colSpan={8} className="p-5 space-y-4">
                            <TimingSplitBar
                              initMs={ex.init_time_ms}
                              execMs={ex.exec_duration_ms}
                              totalMs={ex.execution_time}
                              isColdStart={ex.is_cold_start}
                            />
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                              <div>
                                <div className="text-[12px] text-ink-muted mb-1.5">
                                  Request payload
                                </div>
                                <pre className="p-3 rounded-[8px] bg-card hairline font-mono text-[12px] text-ink-secondary overflow-x-auto whitespace-pre-wrap break-words max-h-[220px]">
                                  {formatJson(ex.request_payload, "{}")}
                                </pre>
                              </div>
                              <div>
                                <div className="text-[12px] text-ink-muted mb-1.5">
                                  {ex.error_message ? "Error message" : "Response payload"}
                                </div>
                                <pre className="p-3 rounded-[8px] bg-card hairline font-mono text-[12px] text-ink-primary overflow-x-auto whitespace-pre-wrap break-words max-h-[220px]">
                                  {ex.error_message || formatJson(ex.response_payload, "null")}
                                </pre>
                              </div>
                            </div>
                            {(ex.stdout || ex.stderr) && (
                              <div>
                                <div className="text-[12px] text-ink-muted mb-1.5">
                                  Captured logs
                                </div>
                                <pre className="p-3 rounded-[8px] bg-card hairline font-mono text-[12px] text-ink-secondary whitespace-pre-wrap">
                                  {[ex.stdout, ex.stderr].filter(Boolean).join("\n")}
                                </pre>
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
