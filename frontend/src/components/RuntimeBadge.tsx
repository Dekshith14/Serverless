import type { RuntimeId } from "../types";

const RUNTIME_META: Record<RuntimeId, { label: string; dotClass: string }> = {
  process: { label: "process", dotClass: "bg-accent" },
  docker: { label: "docker", dotClass: "bg-positive" },
  gvisor: { label: "gvisor", dotClass: "bg-warning" },
};

export function RuntimeBadge({ runtime }: { runtime: string }) {
  const key = (runtime?.toLowerCase() as RuntimeId) || "process";
  const meta = RUNTIME_META[key] || { label: runtime, dotClass: "bg-ink-muted" };

  return (
    <span className="inline-flex items-center gap-2 px-2 py-0.5 rounded-[4px] bg-raised hairline font-mono text-[12px] leading-4 text-ink-secondary">
      <span className={`w-1.5 h-1.5 rounded-full ${meta.dotClass}`} />
      <span>{meta.label}</span>
    </span>
  );
}

export function StatusDot({ status }: { status: string }) {
  const color =
    status === "success" || status === "ready"
      ? "bg-positive"
      : status === "timeout"
        ? "bg-warning"
        : "bg-negative";
  const textColor =
    status === "success" || status === "ready"
      ? "text-ink-primary"
      : status === "timeout"
        ? "text-warning"
        : "text-negative";

  return (
    <span className={`inline-flex items-center gap-2 text-[13px] ${textColor}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${color}`} />
      <span>{status}</span>
    </span>
  );
}

export function TimingSplitBar({
  initMs,
  execMs,
  totalMs,
  isColdStart,
}: {
  initMs: number;
  execMs: number;
  totalMs: number;
  isColdStart: boolean;
}) {
  const denom = Math.max(totalMs, initMs + execMs, 0.01);
  const initPct = Math.min(100, Math.max(0, (initMs / denom) * 100));
  const execPct = Math.min(100 - initPct, Math.max(0, (execMs / denom) * 100));

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between font-mono text-[12px] tabular-nums text-ink-secondary">
        <span>
          init <span className="text-ink-primary">{initMs.toFixed(1)} ms</span>
          <span className="mx-2 text-ink-muted">/</span>
          exec <span className="text-ink-primary">{execMs.toFixed(1)} ms</span>
        </span>
        <span className="text-ink-muted">
          {isColdStart ? "cold start" : "warm"}
        </span>
      </div>
      <div className="h-1.5 w-full rounded-[2px] bg-raised overflow-hidden flex">
        <div
          className="h-full bg-warning/80"
          style={{ width: `${initPct}%` }}
          title={`Init: ${initMs.toFixed(2)} ms`}
        />
        <div
          className="h-full bg-accent"
          style={{ width: `${execPct}%` }}
          title={`Exec: ${execMs.toFixed(2)} ms`}
        />
      </div>
    </div>
  );
}
