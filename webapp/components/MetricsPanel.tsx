"use client";

import { useMemo, useState } from "react";
import { BarChart3 } from "lucide-react";
import type { LoadedTrajectory } from "@/lib/types";

type Props = {
  trajectories: LoadedTrajectory[];
  referenceLabel: string;
};

type MetricKey =
  | "pos_mse"
  | "pos_rmse"
  | "pos_max"
  | "ori_mse"
  | "ori_rmse"
  | "ori_max"
  | "coverage";

const COLUMNS: Array<{
  key: MetricKey;
  label: string;
  digits: number;
  unit: string;
  higherIsBetter?: boolean;
}> = [
  { key: "pos_mse", label: "Pos MSE", digits: 4, unit: "m²" },
  { key: "pos_rmse", label: "Pos RMSE", digits: 4, unit: "m" },
  { key: "pos_max", label: "Pos max", digits: 4, unit: "m" },
  { key: "ori_mse", label: "Ori MSE", digits: 4, unit: "deg²" },
  { key: "ori_rmse", label: "Ori RMSE", digits: 3, unit: "°" },
  { key: "ori_max", label: "Ori max", digits: 3, unit: "°" },
  { key: "coverage", label: "Coverage", digits: 1, unit: "%", higherIsBetter: true },
];

function metricValue(trajectory: LoadedTrajectory, key: MetricKey): number {
  if (key === "coverage") {
    return trajectory.coverage * 100;
  }
  return trajectory.metrics[key] ?? Number.NaN;
}

function formatValue(value: number, digits: number): string {
  return value !== 0 && Math.abs(value) < 10 ** -digits
    ? value.toExponential(2)
    : value.toFixed(digits);
}

export default function MetricsPanel({ trajectories, referenceLabel }: Props) {
  const [sortKey, setSortKey] = useState<MetricKey>("pos_rmse");

  const rows = useMemo(() => {
    return [...trajectories].sort((a, b) => {
      const av = metricValue(a, sortKey);
      const bv = metricValue(b, sortKey);
      return sortKey === "coverage" ? bv - av : av - bv;
    });
  }, [trajectories, sortKey]);

  const best = useMemo(() => {
    const result: Partial<Record<MetricKey, number>> = {};
    for (const column of COLUMNS) {
      const values = trajectories
        .map((trajectory) => metricValue(trajectory, column.key))
        .filter((value) => Number.isFinite(value));
      if (values.length === 0) {
        continue;
      }
      result[column.key] = column.higherIsBetter
        ? Math.max(...values)
        : Math.min(...values);
    }
    return result;
  }, [trajectories]);

  return (
    <section className="panel metrics-panel">
      <div className="panel-heading">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-emerald-400" />
          <h2>Aligned metrics</h2>
        </div>
        <span className="panel-kicker">vs {referenceLabel} · lower is better · coverage higher is better</span>
      </div>

      {rows.length === 0 ? (
        <p className="empty-state">Select at least one trajectory to compare.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Trajectory</th>
                {COLUMNS.map((column) => (
                  <th key={column.key}>
                    <button
                      type="button"
                      className={sortKey === column.key ? "is-sorted" : ""}
                      onClick={() => setSortKey(column.key)}
                    >
                      {column.label}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((trajectory) => (
                <tr key={trajectory.id}>
                  <td>
                    <span className="table-trajectory">
                      <span
                        className="table-swatch"
                        style={{ backgroundColor: trajectory.color }}
                      />
                      <span>
                        <span className="table-label">{trajectory.label}</span>
                        <span className="table-sub">
                          {trajectory.algorithm}
                          {trajectory.variant ? ` · ${trajectory.variant}` : ""}
                        </span>
                      </span>
                    </span>
                  </td>
                  {COLUMNS.map((column) => {
                    const value = metricValue(trajectory, column.key);
                    const isBest =
                      Number.isFinite(value) &&
                      Math.abs(value - (best[column.key] ?? Number.NaN)) < 1e-9;
                    return (
                      <td
                        key={column.key}
                        className={isBest ? "is-best" : undefined}
                      >
                        {Number.isFinite(value)
                          ? `${formatValue(value, column.digits)}${column.unit === "%" ? "%" : ` ${column.unit}`}`
                          : "—"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
