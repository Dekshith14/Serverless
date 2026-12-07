import { useState } from "react";
import type { TimeseriesBucket } from "../types";

export function LatencyChart({ data }: { data: TimeseriesBucket[] }) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (!data || data.length === 0) {
    return (
      <div className="h-[280px] flex items-center justify-center text-[13px] text-ink-muted">
        No execution buckets recorded yet
      </div>
    );
  }

  const width = 720;
  const height = 280;
  const pad = { top: 20, right: 20, bottom: 32, left: 52 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const maxLatency = Math.max(
    10,
    ...data.map((d) => Math.max(d.p95_latency_ms, d.avg_latency_ms))
  );
  const maxTotal = Math.max(1, ...data.map((d) => d.total));

  const xAt = (i: number) =>
    data.length === 1
      ? pad.left + plotW / 2
      : pad.left + (i / (data.length - 1)) * plotW;

  const yLat = (ms: number) =>
    pad.top + plotH - (ms / (maxLatency * 1.15)) * plotH;

  const avgPoints = data.map((d, i) => `${xAt(i)},${yLat(d.avg_latency_ms)}`).join(" ");
  const p95Points = data.map((d, i) => `${xAt(i)},${yLat(d.p95_latency_ms)}`).join(" ");

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => ({
    val: Math.round(maxLatency * 1.15 * t),
    y: pad.top + plotH - t * plotH,
  }));

  const hovered = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative select-none">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-[280px] overflow-visible"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {/* Horizontal hairline grid */}
        {yTicks.map((tick) => (
          <g key={tick.val}>
            <line
              x1={pad.left}
              x2={width - pad.right}
              y1={tick.y}
              y2={tick.y}
              stroke="var(--hairline)"
              strokeWidth={1}
            />
            <text
              x={pad.left - 8}
              y={tick.y + 4}
              textAnchor="end"
              className="fill-ink-muted font-mono text-[11px] tabular-nums"
            >
              {tick.val}
            </text>
          </g>
        ))}

        {/* Background volume bars */}
        {data.map((d, i) => {
          const barW = Math.min(20, Math.max(6, plotW / Math.max(data.length * 2, 12)));
          const barH = (d.total / maxTotal) * (plotH * 0.35);
          return (
            <rect
              key={d.timestamp}
              x={xAt(i) - barW / 2}
              y={pad.top + plotH - barH}
              width={barW}
              height={barH}
              rx={2}
              fill="rgb(var(--color-ink-primary) / 0.1)"
            />
          );
        })}

        {/* P95 secondary series */}
        {data.length > 1 && (
          <polyline
            fill="none"
            stroke="rgb(var(--color-ink-muted))"
            strokeWidth={1.5}
            strokeDasharray="3 3"
            points={p95Points}
          />
        )}

        {/* Mean latency accent series */}
        {data.length > 1 && (
          <polyline
            fill="none"
            stroke="rgb(var(--color-accent))"
            strokeWidth={2}
            points={avgPoints}
          />
        )}

        {/* Data points & interactive columns */}
        {data.map((d, i) => {
          const cx = xAt(i);
          const cy = yLat(d.avg_latency_ms);
          const isHovered = hoverIdx === i;
          return (
            <g key={d.timestamp}>
              {isHovered && (
                <line
                  x1={cx}
                  x2={cx}
                  y1={pad.top}
                  y2={pad.top + plotH}
                  stroke="var(--hairline-hover)"
                  strokeWidth={1}
                />
              )}
              <circle
                cx={cx}
                cy={cy}
                r={isHovered ? 4.5 : 3}
                fill="rgb(var(--color-accent))"
                stroke="rgb(var(--color-card))"
                strokeWidth={1.5}
              />
              {d.cold_starts > 0 && (
                <circle
                  cx={cx}
                  cy={yLat(d.p95_latency_ms)}
                  r={2.5}
                  fill="rgb(var(--color-warning))"
                />
              )}
              <rect
                x={cx - Math.max(16, plotW / Math.max(data.length, 1) / 2)}
                y={pad.top}
                width={Math.max(32, plotW / Math.max(data.length, 1))}
                height={plotH}
                fill="transparent"
                onMouseEnter={() => setHoverIdx(i)}
              />
            </g>
          );
        })}

        {/* X axis labels */}
        {data.map((d, i) => {
          const step = Math.max(1, Math.ceil(data.length / 6));
          if (i % step !== 0 && i !== data.length - 1) return null;
          return (
            <text
              key={d.timestamp}
              x={xAt(i)}
              y={height - 8}
              textAnchor="middle"
              className="fill-ink-muted font-mono text-[11px]"
            >
              {d.label}
            </text>
          );
        })}
      </svg>

      {/* Legend & hover readout */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-4 text-[12px] text-ink-secondary">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-2">
            <span className="w-3 h-0.5 bg-accent" />
            <span>Mean latency (ms)</span>
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="w-3 h-0.5 border-t border-dashed border-ink-muted" />
            <span>P95 latency (ms)</span>
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-[2px] bg-ink-primary/15" />
            <span>Invocations</span>
          </span>
        </div>

        {hovered && (
          <div className="font-mono text-[12px] tabular-nums text-ink-primary bg-raised px-3 py-1 rounded-[6px] hairline">
            {hovered.label} · {hovered.total} runs ({hovered.cold_starts} cold) · avg{" "}
            {hovered.avg_latency_ms} ms · p95 {hovered.p95_latency_ms} ms
          </div>
        )}
      </div>
    </div>
  );
}
