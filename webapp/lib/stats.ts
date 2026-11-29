import {
  STATS_COLUMNS,
  statsValue,
  type MetricKey,
  type StatsMetricColumn,
} from "./metrics";
import type { StatsData, StatsTrajectory } from "./types";

export type Implementation = {
  key: string;
  label: string;
  algorithm: string;
  variant: string;
  color: string;
  trajectories: Map<string, StatsTrajectory>;
};

export type ImplementationMetric = {
  implementation: Implementation;
  /** Mean over the common sequence set (or all available on fallback). */
  mean: number;
  /** Mean over every sequence where this implementation has a value. */
  allMean: number;
  count: number;
  availableCount: number;
  missingSequenceIds: string[];
  wins: number;
  appearances: number;
  isWinner: boolean;
};

export type MetricOverall = {
  metric: StatsMetricColumn;
  rows: ImplementationMetric[];
  commonSequenceIds: string[];
  usedFallback: boolean;
};

export type SequenceWinners = Map<string, Map<MetricKey, Set<string>>>;

export type MetricLead = {
  sole: number;
  tied: number;
};

export type StatsModel = {
  implementations: Implementation[];
  overall: MetricOverall[];
  sequenceWinners: SequenceWinners;
  wins: Map<string, Map<MetricKey, number>>;
  appearances: Map<string, Map<MetricKey, number>>;
  metricLeads: Map<string, MetricLead>;
  /** Sequence x metric wins summed across all metrics. */
  metricWinTotals: Map<string, number>;
  referenceLabels: string[];
  sequenceIds: string[];
  sequenceCount: number;
  metricCount: number;
};

export function implementationKey(trajectory: StatsTrajectory): string {
  return `${trajectory.algorithm}\u0000${trajectory.variant}`;
}

function finite(values: number[]): number[] {
  return values.filter((value) => Number.isFinite(value));
}

function mean(values: number[]): number {
  return values.length
    ? values.reduce((sum, value) => sum + value, 0) / values.length
    : Number.NaN;
}

function sameValue(a: number, b: number): boolean {
  return Math.abs(a - b) < 1e-9;
}

function metricFor(
  trajectory: StatsTrajectory,
  column: StatsMetricColumn,
): number {
  return statsValue(trajectory, column);
}

export function buildImplementations(
  stats: StatsData,
  labelHints?: ReadonlyMap<string, string>,
): Implementation[] {
  const implementations = new Map<string, Implementation>();
  for (const sequence of stats.sequences) {
    for (const trajectory of sequence.trajectories) {
      const key = implementationKey(trajectory);
      let implementation = implementations.get(key);
      if (!implementation) {
        implementation = {
          key,
          label: trajectory.algorithm,
          algorithm: trajectory.algorithm,
          variant: trajectory.variant,
          color: trajectory.color,
          trajectories: new Map(),
        };
        implementations.set(key, implementation);
      }
      implementation.trajectories.set(sequence.id, trajectory);
    }
  }

  // Keep short names ("Basalt") when an algorithm has one variant, but
  // disambiguate ("Basalt · IMU frame") when several variants are present.
  const algorithmCounts = new Map<string, number>();
  for (const implementation of implementations.values()) {
    algorithmCounts.set(
      implementation.algorithm,
      (algorithmCounts.get(implementation.algorithm) ?? 0) + 1,
    );
  }
  for (const implementation of implementations.values()) {
    if ((algorithmCounts.get(implementation.algorithm) ?? 0) > 1) {
      implementation.label = implementation.variant
        ? `${implementation.algorithm} · ${implementation.variant}`
        : implementation.algorithm;
    }
  }

  // Keep labels stable when only a subset of implementations is compared:
  // hiding one Fusion variant must not rename the other from
  // "Fusion · weighted" back to "Fusion".
  if (labelHints) {
    for (const implementation of implementations.values()) {
      const hint = labelHints.get(implementation.key);
      if (hint) {
        implementation.label = hint;
      }
    }
  }

  return Array.from(implementations.values());
}

export function computeStatsModel(
  stats: StatsData,
  labelHints?: ReadonlyMap<string, string>,
): StatsModel {
  const implementations = buildImplementations(stats, labelHints);
  const sequenceIds = stats.sequences.map((sequence) => sequence.id);
  const sequenceWinners: SequenceWinners = new Map();
  const wins = new Map<string, Map<MetricKey, number>>();
  const appearances = new Map<string, Map<MetricKey, number>>();
  const metricWinTotals = new Map<string, number>();

  for (const implementation of implementations) {
    const winMap = new Map<MetricKey, number>();
    const appearanceMap = new Map<MetricKey, number>();
    for (const column of STATS_COLUMNS) {
      winMap.set(column.key, 0);
      appearanceMap.set(column.key, 0);
    }
    wins.set(implementation.key, winMap);
    appearances.set(implementation.key, appearanceMap);
    metricWinTotals.set(implementation.key, 0);
  }

  for (const sequence of stats.sequences) {
    const winnersByMetric = new Map<MetricKey, Set<string>>();
    for (const column of STATS_COLUMNS) {
      const values = sequence.trajectories
        .map((trajectory) => ({
          trajectory,
          value: metricFor(trajectory, column),
        }))
        .filter((entry) => Number.isFinite(entry.value));
      const winners = new Set<string>();
      if (values.length > 0) {
        const best = column.higherIsBetter
          ? Math.max(...values.map((entry) => entry.value))
          : Math.min(...values.map((entry) => entry.value));
        for (const entry of values) {
          const key = implementationKey(entry.trajectory);
          const appearanceMap = appearances.get(key);
          if (appearanceMap) {
            appearanceMap.set(
              column.key,
              (appearanceMap.get(column.key) ?? 0) + 1,
            );
          }
          if (sameValue(entry.value, best)) {
            winners.add(key);
            const winMap = wins.get(key);
            if (winMap) {
              winMap.set(column.key, (winMap.get(column.key) ?? 0) + 1);
            }
            metricWinTotals.set(
              key,
              (metricWinTotals.get(key) ?? 0) + 1,
            );
          }
        }
      }
      winnersByMetric.set(column.key, winners);
    }
    sequenceWinners.set(sequence.id, winnersByMetric);
  }

  const overall: MetricOverall[] = [];
  const metricLeads = new Map<string, MetricLead>();
  for (const implementation of implementations) {
    metricLeads.set(implementation.key, { sole: 0, tied: 0 });
  }

  for (const column of STATS_COLUMNS) {
    const participants = implementations.filter((implementation) =>
      Array.from(implementation.trajectories.values()).some((trajectory) =>
        Number.isFinite(metricFor(trajectory, column)),
      ),
    );
    const commonSequenceIds = sequenceIds.filter((sequenceId) =>
      participants.every((implementation) => {
        const trajectory = implementation.trajectories.get(sequenceId);
        return trajectory
          ? Number.isFinite(metricFor(trajectory, column))
          : false;
      }),
    );
    const usedFallback = commonSequenceIds.length === 0;
    const rows: ImplementationMetric[] = participants.map((implementation) => {
      const allValues = finite(
        Array.from(implementation.trajectories.values()).map((trajectory) =>
          metricFor(trajectory, column),
        ),
      );
      const commonValues = finite(
        commonSequenceIds
          .map((sequenceId) => implementation.trajectories.get(sequenceId))
          .filter((trajectory): trajectory is StatsTrajectory =>
            Boolean(trajectory),
          )
          .map((trajectory) => metricFor(trajectory, column)),
      );
      const valuesForMean = usedFallback ? allValues : commonValues;
      return {
        implementation,
        mean: mean(valuesForMean),
        allMean: mean(allValues),
        count: valuesForMean.length,
        availableCount: allValues.length,
        missingSequenceIds: sequenceIds.filter((sequenceId) => {
          const trajectory = implementation.trajectories.get(sequenceId);
          return trajectory
            ? !Number.isFinite(metricFor(trajectory, column))
            : true;
        }),
        wins: wins.get(implementation.key)?.get(column.key) ?? 0,
        appearances:
          appearances.get(implementation.key)?.get(column.key) ?? 0,
        isWinner: false,
      };
    });

    const means = rows.map((row) => row.mean).filter(Number.isFinite);
    if (means.length > 0) {
      const bestMean = column.higherIsBetter
        ? Math.max(...means)
        : Math.min(...means);
      const winnerRows = rows.filter(
        (row) => Number.isFinite(row.mean) && sameValue(row.mean, bestMean),
      );
      for (const row of rows) {
        row.isWinner = winnerRows.includes(row);
      }
      for (const winner of winnerRows) {
        const lead = metricLeads.get(winner.implementation.key);
        if (lead) {
          if (winnerRows.length === 1) {
            lead.sole += 1;
          } else {
            lead.tied += 1;
          }
        }
      }
    }

    rows.sort((a, b) =>
      column.higherIsBetter ? b.mean - a.mean : a.mean - b.mean,
    );
    overall.push({
      metric: column,
      rows,
      commonSequenceIds,
      usedFallback,
    });
  }

  return {
    implementations,
    overall,
    sequenceWinners,
    wins,
    appearances,
    metricLeads,
    metricWinTotals,
    referenceLabels: Array.from(
      new Set(stats.sequences.map((sequence) => sequence.reference.label)),
    ),
    sequenceIds,
    sequenceCount: stats.sequences.length,
    metricCount: STATS_COLUMNS.length,
  };
}

export function metricLeadScore(
  model: StatsModel,
  implementation: Implementation,
): number {
  const lead = model.metricLeads.get(implementation.key);
  return lead ? lead.sole + lead.tied : 0;
}

export function totalMetricWins(
  model: StatsModel,
  implementation: Implementation,
): number {
  return model.metricWinTotals.get(implementation.key) ?? 0;
}

export function rankedImplementations(model: StatsModel): Implementation[] {
  return [...model.implementations].sort((a, b) => {
    const leadDifference =
      metricLeadScore(model, b) - metricLeadScore(model, a);
    if (leadDifference !== 0) {
      return leadDifference;
    }
    const winDifference =
      totalMetricWins(model, b) - totalMetricWins(model, a);
    if (winDifference !== 0) {
      return winDifference;
    }
    return a.label.localeCompare(b.label);
  });
}

export function leadSentence(model: StatsModel): string {
  const ranked = rankedImplementations(model);
  if (ranked.length === 0) {
    return "No implementation data available.";
  }
  const topScore = metricLeadScore(model, ranked[0]);
  if (topScore === 0) {
    return "No overall metric leader yet.";
  }
  const leaders = ranked.filter(
    (implementation) => metricLeadScore(model, implementation) === topScore,
  );
  if (leaders.length > 2) {
    return `${leaders.length} implementations are tied at the top of ${topScore} of ${model.metricCount} metrics.`;
  }
  if (leaders.length > 1) {
    return `${leaders
      .map((implementation) => implementation.label)
      .join(" and ")} are tied at the top of ${topScore} of ${
      model.metricCount
    } metrics.`;
  }
  const lead = model.metricLeads.get(ranked[0].key);
  const tieText =
    lead && lead.tied > 0
      ? ` (${lead.tied} tie${lead.tied === 1 ? "" : "s"})`
      : "";
  return `${ranked[0].label} is top in ${topScore} of ${model.metricCount} metrics${tieText}.`;
}

export function overallRow(
  model: StatsModel,
  key: MetricKey,
  implementationKeyValue: string,
): ImplementationMetric | undefined {
  return model.overall
    .find((entry) => entry.metric.key === key)
    ?.rows.find((row) => row.implementation.key === implementationKeyValue);
}

export function formatSequenceList(ids: string[]): string {
  if (ids.length === 0) {
    return "—";
  }
  if (ids.length <= 3) {
    return ids.join(", ");
  }
  return `${ids[0]} … ${ids[ids.length - 1]} (${ids.length})`;
}

export function formatDelta(
  row: ImplementationMetric,
  entry: MetricOverall,
): string {
  if (!Number.isFinite(row.mean)) {
    return "—";
  }
  if (row.isWinner) {
    return "best";
  }
  const winners = entry.rows.filter((candidate) => candidate.isWinner);
  if (winners.length === 0) {
    return "—";
  }
  const best = winners[0].mean;
  if (!Number.isFinite(best)) {
    return "—";
  }
  if (entry.metric.higherIsBetter) {
    const difference = row.mean - best;
    return `${difference >= 0 ? "+" : ""}${difference.toFixed(
      entry.metric.digits,
    )} ${entry.metric.unit === "%" ? "pp" : entry.metric.unit}`;
  }
  if (best === 0) {
    return row.mean === 0 ? "best" : "—";
  }
  const percent = (row.mean / best - 1) * 100;
  if (percent > 0 && percent < 0.1) {
    return "<0.1%";
  }
  return `+${percent.toFixed(1)}%`;
}
