"use client";

import { useMemo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity } from "lucide-react";
import type { LoadedTrajectory } from "@/lib/types";

type Props = {
  trajectories: LoadedTrajectory[];
  referenceLabel: string;
  startMs: number;
  durationMs: number;
  currentTimeMs: number;
  onSeek: (relativeMs: number) => void;
};

type ChartRow = {
  t: number;
  [key: string]: number | null;
};

function buildRows(
  trajectories: LoadedTrajectory[],
  startMs: number,
): ChartRow[] {
  const rows = new Map<number, ChartRow>();
  for (const trajectory of trajectories) {
    const { t_ms, pos_m, ori_deg } = trajectory.errors;
    for (let index = 0; index < t_ms.length; index += 1) {
      const t = Math.round(t_ms[index] - startMs);
      const row = rows.get(t) ?? { t };
      row[`${trajectory.id}_pos`] = pos_m[index];
      row[`${trajectory.id}_ori`] = ori_deg[index];
      rows.set(t, row);
    }
  }
  return Array.from(rows.values()).sort((a, b) => a.t - b.t);
}

function ChartTooltip({
  active,
  payload,
  label,
  unit,
}: {
  active?: boolean;
  payload?: Array<{ name?: string; value?: number; color?: string }>;
  label?: string | number;
  unit: string;
}) {
  if (!active || !payload?.length) {
    return null;
  }
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-time">
        {(Number(label) / 1000).toFixed(2)} s
      </div>
      {payload.map((item) => (
        <div key={item.name} className="chart-tooltip-row">
          <span className="chart-tooltip-dot" style={{ backgroundColor: item.color }} />
          <span>{item.name}</span>
          <strong>
            {typeof item.value === "number" ? item.value.toFixed(4) : "—"} {unit}
          </strong>
        </div>
      ))}
    </div>
  );
}

function ErrorChart({
  trajectories,
  rows,
  dataKeySuffix,
  unit,
  label,
  currentSeconds,
  durationSeconds,
  onSeek,
}: {
  trajectories: LoadedTrajectory[];
  rows: ChartRow[];
  dataKeySuffix: "pos" | "ori";
  unit: string;
  label: string;
  currentSeconds: number;
  durationSeconds: number;
  onSeek: (relativeMs: number) => void;
}) {
  return (
    <div className="chart-block">
      <div className="chart-heading">
        <span>{label}</span>
        <span>{unit}</span>
      </div>
      <ResponsiveContainer width="100%" height={168}>
        <LineChart
          data={rows}
          margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
          onClick={(state: unknown) => {
            const activeLabel = (state as { activeLabel?: string | number } | null)
              ?.activeLabel;
            if (activeLabel !== undefined) {
              onSeek(Number(activeLabel));
            }
          }}
        >
          <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            domain={[0, Math.max(1, durationSeconds * 1000)]}
            tickFormatter={(value: number) => `${(value / 1000).toFixed(1)}s`}
            stroke="#64748b"
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={{ stroke: "#1e293b" }}
          />
          <YAxis
            stroke="#64748b"
            tick={{ fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            tickMargin={6}
            width="auto"
            tickFormatter={(value: number) => value.toFixed(value < 1 ? 3 : 1)}
          />
          <Tooltip
            content={<ChartTooltip unit={unit} />}
            cursor={{ stroke: "#94a3b8", strokeDasharray: "3 3" }}
          />
          <ReferenceLine
            x={Math.min(currentSeconds * 1000, Math.max(1, durationSeconds * 1000))}
            stroke="#e2e8f0"
            strokeDasharray="4 4"
          />
          {trajectories.map((trajectory) => (
            <Line
              key={trajectory.id}
              type="monotone"
              dataKey={`${trajectory.id}_${dataKeySuffix}`}
              name={trajectory.label}
              stroke={trajectory.color}
              strokeWidth={1.8}
              dot={false}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export default function ErrorCharts({
  trajectories,
  referenceLabel,
  startMs,
  durationMs,
  currentTimeMs,
  onSeek,
}: Props) {
  const rows = useMemo(
    () => buildRows(trajectories, startMs),
    [trajectories, startMs],
  );
  const durationSeconds = durationMs / 1000;
  const currentSeconds = currentTimeMs / 1000;

  return (
    <section className="panel charts-panel">
      <div className="panel-heading">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-amber-400" />
          <h2>Error over time</h2>
        </div>
        <span className="panel-kicker">vs {referenceLabel} · click a chart to seek the video</span>
      </div>
      <div className="charts-grid">
        <ErrorChart
          trajectories={trajectories}
          rows={rows}
          dataKeySuffix="pos"
          unit="m"
          label="Position error"
          currentSeconds={currentSeconds}
          durationSeconds={durationSeconds}
          onSeek={onSeek}
        />
        <ErrorChart
          trajectories={trajectories}
          rows={rows}
          dataKeySuffix="ori"
          unit="°"
          label="Orientation error"
          currentSeconds={currentSeconds}
          durationSeconds={durationSeconds}
          onSeek={onSeek}
        />
      </div>
    </section>
  );
}
