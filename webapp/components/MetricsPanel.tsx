"use client";

import { Fragment, useMemo, useState } from "react";
import { BarChart3, ChevronDown, ChevronRight } from "lucide-react";
import type { LoadedTrajectory } from "@/lib/types";

type Props = {
  trajectories: LoadedTrajectory[];
  referenceLabel: string;
};

type MetricKey =
  | "pos_mean"
  | "pos_rmse"
  | "pos_max"
  | "ori_mean"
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
  { key: "pos_mean", label: "Pos mean", digits: 4, unit: "m" },
  { key: "pos_rmse", label: "Pos RMSE", digits: 4, unit: "m" },
  { key: "pos_max", label: "Pos max", digits: 4, unit: "m" },
  { key: "ori_mean", label: "Ori mean", digits: 3, unit: "°" },
  { key: "ori_rmse", label: "Ori RMSE", digits: 3, unit: "°" },
  { key: "ori_max", label: "Ori max", digits: 3, unit: "°" },
  { key: "coverage", label: "Coverage", digits: 1, unit: "%", higherIsBetter: true },
];

const DETAIL_SECTIONS: Array<{
  title: string;
  metrics: Array<{ key: string; label: string; digits: number; unit: string }>;
}> = [
  {
    title: "Position",
    metrics: [
      { key: "pos_mse", label: "MSE", digits: 4, unit: "m²" },
      { key: "pos_median", label: "Median", digits: 4, unit: "m" },
      { key: "pos_std", label: "Std", digits: 4, unit: "m" },
      { key: "pos_min", label: "Min", digits: 4, unit: "m" },
      { key: "pos_p95", label: "p95", digits: 4, unit: "m" },
      { key: "pos_final", label: "Final", digits: 4, unit: "m" },
    ],
  },
  {
    title: "Orientation",
    metrics: [
      { key: "ori_mse", label: "MSE", digits: 4, unit: "deg²" },
      { key: "ori_median", label: "Median", digits: 3, unit: "°" },
      { key: "ori_std", label: "Std", digits: 3, unit: "°" },
      { key: "ori_min", label: "Min", digits: 3, unit: "°" },
      { key: "ori_p95", label: "p95", digits: 3, unit: "°" },
      { key: "ori_final", label: "Final", digits: 3, unit: "°" },
    ],
  },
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
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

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

  const toggleExpanded = (id: string) => {
    setExpandedIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  return (
    <section className="panel metrics-panel">
      <div className="panel-heading">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-emerald-400" />
          <h2>Aligned metrics</h2>
        </div>
        <span className="panel-kicker">
          vs {referenceLabel} · lower is better · coverage higher is better ·
          expand a row for details
        </span>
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
              {rows.map((trajectory) => {
                const expanded = expandedIds.has(trajectory.id);
                return (
                  <Fragment key={trajectory.id}>
                    <tr>
                      <td>
                        <span className="table-trajectory">
                          <button
                            type="button"
                            className="row-toggle"
                            onClick={() => toggleExpanded(trajectory.id)}
                            aria-expanded={expanded}
                            aria-controls={
                              expanded ? `details-${trajectory.id}` : undefined
                            }
                            aria-label={`${expanded ? "Hide" : "Show"} metric details for ${trajectory.label}`}
                          >
                            {expanded ? (
                              <ChevronDown className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5" />
                            )}
                          </button>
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
                    {expanded ? (
                      <tr
                        className="details-row"
                        id={`details-${trajectory.id}`}
                      >
                        <td colSpan={COLUMNS.length + 1}>
                          <div className="details-body">
                            <div className="details-meta">
                              <span>
                                {trajectory.matched_frames} /{" "}
                                {trajectory.reference_frames} frames matched
                              </span>
                              <span>
                                {trajectory.estimate_frames} estimate frames
                              </span>
                              <span>
                                max |Δt| {formatValue(trajectory.max_dt_ms, 3)} ms
                              </span>
                            </div>
                            <div className="details-panels">
                              {DETAIL_SECTIONS.map((section) => (
                                <section
                                  key={section.title}
                                  className="details-section"
                                >
                                  <h3 className="details-title">
                                    {section.title}
                                  </h3>
                                  <dl className="details-grid">
                                    {section.metrics.map((metric) => {
                                      const value =
                                        trajectory.metrics[metric.key] ??
                                        Number.NaN;
                                      return (
                                        <div
                                          key={metric.key}
                                          className="details-item"
                                        >
                                          <dt>{metric.label}</dt>
                                          <dd>
                                            {Number.isFinite(value)
                                              ? `${formatValue(value, metric.digits)} ${metric.unit}`
                                              : "—"}
                                          </dd>
                                        </div>
                                      );
                                    })}
                                  </dl>
                                </section>
                              ))}
                            </div>
                          </div>
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
