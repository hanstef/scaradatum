import type { TrajectoryMetrics } from "./types";

export type MetricKey =
  | "pos_mean"
  | "pos_rmse"
  | "pos_max"
  | "ori_mean"
  | "ori_rmse"
  | "ori_max"
  | "coverage";

export type MetricGroup = "Position" | "Orientation" | "Coverage";

export type MetricColumn = {
  key: MetricKey;
  label: string;
  digits: number;
  unit: string;
  higherIsBetter?: boolean;
  group: MetricGroup;
};

export type StatsMetricColumn = MetricColumn & {
  /** Multiplier applied for display on the stats page (e.g. m -> mm). */
  scale: number;
};

/** Primary comparison columns shown in the viewer and stats leaderboards. */
export const COLUMNS: MetricColumn[] = [
  {
    key: "pos_mean",
    label: "Pos mean",
    digits: 4,
    unit: "m",
    group: "Position",
  },
  {
    key: "pos_rmse",
    label: "Pos RMSE",
    digits: 4,
    unit: "m",
    group: "Position",
  },
  {
    key: "pos_max",
    label: "Pos max",
    digits: 4,
    unit: "m",
    group: "Position",
  },
  {
    key: "ori_mean",
    label: "Ori mean",
    digits: 3,
    unit: "°",
    group: "Orientation",
  },
  {
    key: "ori_rmse",
    label: "Ori RMSE",
    digits: 3,
    unit: "°",
    group: "Orientation",
  },
  {
    key: "ori_max",
    label: "Ori max",
    digits: 3,
    unit: "°",
    group: "Orientation",
  },
  {
    key: "coverage",
    label: "Coverage",
    digits: 1,
    unit: "%",
    higherIsBetter: true,
    group: "Coverage",
  },
];

/**
 * Stats-page variants of the viewer columns: positions in millimetres with
 * two decimals, orientation in degrees with three decimals.
 */
export const STATS_COLUMNS: StatsMetricColumn[] = COLUMNS.map((column) => ({
  ...column,
  digits: column.unit === "%" ? 1 : column.unit === "°" ? 3 : 2,
  unit: column.unit === "m" ? "mm" : column.unit,
  scale: column.unit === "m" ? 1000 : 1,
}));

export const DETAIL_SECTIONS: Array<{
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

export type MetricInput = {
  metrics: TrajectoryMetrics;
  coverage: number;
};

export function metricValue(input: MetricInput, key: MetricKey): number {
  if (key === "coverage") {
    return input.coverage * 100;
  }
  return input.metrics[key] ?? Number.NaN;
}

/** Metric value in the stats page's display units (mm / degrees / %). */
export function statsValue(
  input: MetricInput,
  column: StatsMetricColumn,
): number {
  return metricValue(input, column.key) * column.scale;
}

export function formatValue(value: number, digits: number): string {
  return value !== 0 && Math.abs(value) < 10 ** -digits
    ? value.toExponential(2)
    : value.toFixed(digits);
}

export function formatMetric(
  value: number,
  column: Pick<MetricColumn, "digits" | "unit">,
): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return `${formatValue(value, column.digits)}${
    column.unit === "%" ? "%" : ` ${column.unit}`
  }`;
}
