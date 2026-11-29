"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import {
  BarChart3,
  Info,
  ListOrdered,
  MonitorPlay,
  Trophy,
} from "lucide-react";
import { ErrorCard, LoadingCard } from "./DataStateCards";
import ImplementationSelector from "./ImplementationSelector";
import { isAbortError, loadStats } from "@/lib/data";
import { STATS_COLUMNS, formatMetric, statsValue } from "@/lib/metrics";
import {
  buildImplementations,
  computeStatsModel,
  formatDelta,
  formatSequenceList,
  implementationKey,
  leadSentence,
  overallRow,
  rankedImplementations,
  totalMetricWins,
  type Implementation,
  type MetricOverall,
  type StatsModel,
} from "@/lib/stats";
import type { StatsData, StatsSequence } from "@/lib/types";

function implementationCountLabel(count: number, total: number): string {
  const noun = count === 1 ? "implementation" : "implementations";
  return count === total ? `${count} ${noun}` : `${count} of ${total} ${noun}`;
}

export default function StatsView() {
  const [data, setData] = useState<StatsData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [sequenceFilter, setSequenceFilter] = useState("all");
  // Empty means every implementation is included. Storing the hidden keys
  // instead of the selected ones makes new config entries visible by default.
  const [hiddenKeys, setHiddenKeys] = useState<Set<string>>(new Set());

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    loadStats(controller.signal)
      .then((next) => {
        if (cancelled) {
          return;
        }
        setData(next);
        setSequenceFilter((current) =>
          current === "all" ||
          next.sequences.some((sequence) => sequence.id === current)
            ? current
            : "all",
        );
        setLoadError(null);
      })
      .catch((error: unknown) => {
        if (cancelled || isAbortError(error)) {
          return;
        }
        setLoadError(error instanceof Error ? error.message : String(error));
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [reloadToken]);

  const allImplementations = useMemo(
    () => (data ? buildImplementations(data) : []),
    [data],
  );

  // Labels are derived from the full set and reused for filtered models so a
  // hidden variant does not rename its remaining sibling.
  const implementationLabels = useMemo(
    () => new Map(allImplementations.map((implementation) => [
      implementation.key,
      implementation.label,
    ])),
    [allImplementations],
  );

  const selectedKeys = useMemo(() => {
    return new Set(
      allImplementations
        .filter((implementation) => !hiddenKeys.has(implementation.key))
        .map((implementation) => implementation.key),
    );
  }, [allImplementations, hiddenKeys]);

  const visibleData = useMemo<StatsData | null>(() => {
    if (!data) {
      return null;
    }

    const idToKey = new Map<string, string>();
    for (const sequence of data.sequences) {
      for (const trajectory of sequence.trajectories) {
        idToKey.set(trajectory.id, implementationKey(trajectory));
      }
    }

    return {
      ...data,
      sequences: data.sequences.map((sequence) => ({
        ...sequence,
        trajectories: sequence.trajectories.filter((trajectory) =>
          selectedKeys.has(implementationKey(trajectory)),
        ),
        skipped: sequence.skipped?.filter((entry) => {
          const key = idToKey.get(entry.id);
          return key === undefined || selectedKeys.has(key);
        }),
      })),
    };
  }, [data, selectedKeys]);

  const model = useMemo(
    () =>
      visibleData
        ? computeStatsModel(visibleData, implementationLabels)
        : null,
    [visibleData, implementationLabels],
  );

  const retry = useCallback(() => {
    setData(null);
    setLoadError(null);
    setReloadToken((token) => token + 1);
  }, []);

  const toggleImplementation = useCallback((key: string) => {
    setHiddenKeys((previous) => {
      const next = new Set(previous);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }, []);

  const selectAllImplementations = useCallback(() => {
    setHiddenKeys(new Set());
  }, []);

  const selectNoImplementations = useCallback(() => {
    setHiddenKeys(
      new Set(allImplementations.map((implementation) => implementation.key)),
    );
  }, [allImplementations]);

  const filteredSequences = useMemo(() => {
    if (!visibleData) {
      return [];
    }
    if (sequenceFilter === "all") {
      return visibleData.sequences;
    }
    return visibleData.sequences.filter(
      (sequence) => sequence.id === sequenceFilter,
    );
  }, [visibleData, sequenceFilter]);

  const referenceSummary = useMemo(() => {
    if (!model) {
      return "";
    }
    return model.referenceLabels.length === 1
      ? `vs ${model.referenceLabels[0]}`
      : "vs sequence-specific references";
  }, [model]);

  if (loadError) {
    return (
      <div className="demo-shell">
        <StatsHeader />
        <ErrorCard
          title="Stats data not available"
          message={loadError}
          onRetry={retry}
          commands={["npm run export:stats"]}
          hint="Run the stats exporter from the repository root, then reload this page. npm run export:data also regenerates the stats file."
        />
      </div>
    );
  }

  if (!data || !model) {
    return (
      <div className="demo-shell">
        <StatsHeader />
        <LoadingCard
          title="Loading implementation stats"
          description="Reading the generated cross-sequence metrics JSON."
        />
      </div>
    );
  }

  if (model.implementations.length === 0) {
    return (
      <div className="demo-shell">
        <StatsHeader
          sequenceCount={data.sequences.length}
          implementationCount={0}
          implementationTotal={allImplementations.length}
          referenceSummary={referenceSummary}
        />
        <main className="stats-main">
          {allImplementations.length > 0 ? (
            <ImplementationSelector
              implementations={allImplementations}
              selectedKeys={selectedKeys}
              sequenceCount={data.sequences.length}
              onToggle={toggleImplementation}
              onSelectAll={selectAllImplementations}
              onSelectNone={selectNoImplementations}
            />
          ) : null}
          <section className="panel">
            <p className="empty-state">
              {allImplementations.length === 0
                ? "No implementations found in stats.json. Run the stats exporter and reload."
                : "No implementations selected. Use All or enable at least one method in the comparison set."}
            </p>
          </section>
          <MethodologyPanel referenceLabels={model.referenceLabels} />
        </main>
      </div>
    );
  }

  const ranked = rankedImplementations(model);

  return (
    <div className="demo-shell">
      <StatsHeader
        sequenceCount={data.sequences.length}
        implementationCount={model.implementations.length}
        implementationTotal={allImplementations.length}
        referenceSummary={referenceSummary}
      />
      <main className="stats-main">
        <ImplementationSelector
          implementations={allImplementations}
          selectedKeys={selectedKeys}
          sequenceCount={data.sequences.length}
          onToggle={toggleImplementation}
          onSelectAll={selectAllImplementations}
          onSelectNone={selectNoImplementations}
        />
        <section className="panel stats-hero">
          <div className="panel-heading">
            <div className="flex items-center gap-2">
              <Trophy className="h-4 w-4 text-emerald-400" />
              <h2>Head-to-head</h2>
            </div>
            <span className="panel-kicker">
              {data.title ?? "Implementation stats"}
            </span>
          </div>
          <p className="stats-lead">{leadSentence(model)}</p>
          <div className="stats-lead-meta">
            <span>{model.sequenceCount} sequences</span>
            <span>
              {implementationCountLabel(
                model.implementations.length,
                allImplementations.length,
              )}
            </span>
            <span>{model.metricCount} metrics</span>
            <span>{referenceSummary}</span>
            <span>lower is better except coverage</span>
          </div>
          {model.implementations.length === 1 ? (
            <p className="stats-warning">
              Only one implementation is selected, so it leads every metric.
              Enable another method to compare.
            </p>
          ) : null}
          <div className="stats-summary-grid">
            {ranked.map((implementation) => (
              <SummaryCard
                key={implementation.key}
                model={model}
                implementation={implementation}
              />
            ))}
          </div>
        </section>

        <section className="panel">
          <div className="panel-heading">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-sky-400" />
              <h2>Overall best per metric</h2>
            </div>
            <span className="panel-kicker">
              mean over common sequences · counts shown
            </span>
          </div>
          <div className="stats-metric-grid">
            {model.overall.map((entry) => (
              <MetricCard
                key={entry.metric.key}
                entry={entry}
                sequenceCount={model.sequenceCount}
              />
            ))}
          </div>
        </section>

        <section className="panel">
          <div className="panel-heading">
            <div className="flex items-center gap-2">
              <Trophy className="h-4 w-4 text-amber-400" />
              <h2>Metric wins by sequence</h2>
            </div>
            <span className="panel-kicker">
              wins / sequences with a value · ties count for all
            </span>
          </div>
          <WinsMatrix model={model} implementations={ranked} />
        </section>

        <section className="panel">
          <div className="panel-heading">
            <div className="flex items-center gap-2">
              <ListOrdered className="h-4 w-4 text-violet-400" />
              <h2>Per-sequence results</h2>
            </div>
            <span className="panel-kicker">
              best per metric highlighted · each sequence vs its own reference
            </span>
          </div>
          <div className="stats-filter-row">
            <label htmlFor="stats-sequence-filter">Sequence</label>
            <select
              id="stats-sequence-filter"
              className="sequence-select"
              value={sequenceFilter}
              onChange={(event) => setSequenceFilter(event.target.value)}
            >
              <option value="all">
                All sequences ({data.sequences.length})
              </option>
              {data.sequences.map((sequence) => (
                <option key={sequence.id} value={sequence.id}>
                  {sequence.title}
                </option>
              ))}
            </select>
          </div>
          <SequenceTable sequences={filteredSequences} model={model} />
        </section>

        <MethodologyPanel referenceLabels={model.referenceLabels} />
      </main>
    </div>
  );
}

function StatsHeader({
  sequenceCount,
  implementationCount,
  implementationTotal,
  referenceSummary,
}: {
  sequenceCount?: number;
  implementationCount?: number;
  implementationTotal?: number;
  referenceSummary?: string;
}) {
  return (
    <header className="demo-header">
      <Link href="/" className="brand brand-link">
        <div className="brand-mark">S</div>
        <div>
          <h1>ScaraDatum</h1>
          <p>Implementation stats</p>
        </div>
      </Link>
      <div className="header-actions">
        {sequenceCount !== undefined ? (
          <span className="sequence-badge">{sequenceCount} sequences</span>
        ) : null}
        {implementationCount !== undefined ? (
          <span className="sequence-badge">
            {implementationCountLabel(
              implementationCount,
              implementationTotal ?? implementationCount,
            )}
          </span>
        ) : null}
        {referenceSummary ? (
          <span className="local-badge">{referenceSummary}</span>
        ) : null}
        <Link href="/" className="presentation-button">
          <MonitorPlay className="h-4 w-4" />
          Viewer
        </Link>
      </div>
    </header>
  );
}

function SummaryCard({
  model,
  implementation,
}: {
  model: StatsModel;
  implementation: Implementation;
}) {
  const lead = model.metricLeads.get(implementation.key) ?? {
    sole: 0,
    tied: 0,
  };
  const posRmse = overallRow(model, "pos_rmse", implementation.key);
  const posMetric = STATS_COLUMNS.find((column) => column.key === "pos_rmse");
  const posEntry = model.overall.find((entry) => entry.metric.key === "pos_rmse");
  const posUsedFallback = posEntry?.usedFallback ?? false;
  const missingSequences = model.sequenceIds.filter(
    (sequenceId) => !implementation.trajectories.has(sequenceId),
  );
  const meanSuffix =
    posRmse && posMetric
      ? posUsedFallback
        ? ` · ${posRmse.count}/${model.sequenceCount}`
        : posRmse.count < model.sequenceCount
          ? ` · ${posRmse.count} common`
          : ""
      : "";
  const meanTitle =
    posRmse && posMetric
      ? posUsedFallback
        ? `No common sequence set; mean over ${posRmse.count} available sequences${
            posRmse.missingSequenceIds.length > 0
              ? `; missing ${formatSequenceList(posRmse.missingSequenceIds)}`
              : ""
          }`
        : `Mean over ${posRmse.count} common sequence${
            posRmse.count === 1 ? "" : "s"
          }${
            posRmse.missingSequenceIds.length > 0
              ? `; missing ${formatSequenceList(posRmse.missingSequenceIds)}`
              : ""
          }`
      : undefined;

  return (
    <article
      className="stats-summary-card"
      style={{ borderTopColor: implementation.color }}
    >
      <div className="stats-summary-head">
        <span
          className="table-swatch"
          style={{ backgroundColor: implementation.color }}
        />
        <h3 title={implementation.label}>{implementation.label}</h3>
      </div>
      <div className="stats-summary-big">
        <strong>{lead.sole + lead.tied}</strong>
        <span>of {model.metricCount} metrics</span>
      </div>
      <dl className="stats-summary-list">
        <div>
          <dt>Outright leads</dt>
          <dd>{lead.sole}</dd>
        </div>
        <div>
          <dt>Metric ties</dt>
          <dd>{lead.tied}</dd>
        </div>
        <div>
          <dt title="Sequence × metric wins summed across all metrics; ties count for every tied implementation">
            Metric wins
          </dt>
          <dd>{totalMetricWins(model, implementation)}</dd>
        </div>
        <div>
          <dt title="Arithmetic mean over the sequences every implementation has for this metric; shown as 'N common' when some sequences are excluded.">
            Mean pos RMSE
          </dt>
          <dd title={meanTitle}>
            {posRmse && posMetric
              ? `${formatMetric(posRmse.mean, posMetric)}${meanSuffix}`
              : "—"}
          </dd>
        </div>
        <div>
          <dt>Sequences</dt>
          <dd
            title={
              missingSequences.length > 0
                ? `Missing: ${formatSequenceList(missingSequences)}`
                : undefined
            }
          >
            {implementation.trajectories.size}/{model.sequenceCount}
          </dd>
        </div>
      </dl>
    </article>
  );
}

function MetricCard({
  entry,
  sequenceCount,
}: {
  entry: MetricOverall;
  sequenceCount: number;
}) {
  const winners = entry.rows.filter((row) => row.isWinner);

  return (
    <article className="stats-metric-card">
      <div className="stats-metric-head">
        <div>
          <div className="stats-metric-group">{entry.metric.group}</div>
          <h3 className="stats-metric-name">{entry.metric.label}</h3>
        </div>
        <span className="stats-metric-unit">{entry.metric.unit}</span>
      </div>

      {winners.length === 0 ? (
        <p className="stats-metric-note">No data for this metric.</p>
      ) : winners.length === 1 ? (
        <div className="stats-metric-winner">
          <span
            className="table-swatch"
            style={{ backgroundColor: winners[0].implementation.color }}
          />
          <strong>{winners[0].implementation.label}</strong>
          <span className="stats-metric-winner-value">
            {formatMetric(winners[0].mean, entry.metric)}
          </span>
        </div>
      ) : (
        <div className="stats-metric-winner is-tie">
          <strong>Tie</strong>
          <span className="stats-metric-winner-value">
            {winners
              .map(
                (winner) =>
                  `${winner.implementation.label} ${formatMetric(
                    winner.mean,
                    entry.metric,
                  )}`,
              )
              .join(" · ")}
          </span>
        </div>
      )}

      <p className="stats-metric-note">
        {entry.usedFallback
          ? "No common sequence set; using each implementation's available mean."
          : `Mean over ${entry.commonSequenceIds.length} common sequence${
              entry.commonSequenceIds.length === 1 ? "" : "s"
            }${
              entry.commonSequenceIds.length < sequenceCount
                ? ` · ${formatSequenceList(entry.commonSequenceIds)}`
                : ""
            }.`}
      </p>

      {entry.usedFallback ? (
        <p className="stats-warning">
          Values use different sequence sets; compare counts before drawing a
          conclusion.
        </p>
      ) : null}

      <ol className="stats-rank-list">
        {entry.rows.map((row, index) => (
          <li
            key={row.implementation.key}
            className={`stats-rank-row${row.isWinner ? " is-winner" : ""}`}
          >
            <span className="stats-rank-number">{index + 1}</span>
            <span
              className="table-swatch"
              style={{ backgroundColor: row.implementation.color }}
            />
            <span
              className="stats-rank-label"
              title={row.implementation.label}
            >
              {row.implementation.label}
            </span>
            <span className="stats-rank-value">
              {formatMetric(row.mean, entry.metric)}
              {row.availableCount < sequenceCount ? (
                <span
                  className="stats-rank-count"
                  title={
                    row.missingSequenceIds.length > 0
                      ? `Missing: ${formatSequenceList(row.missingSequenceIds)}`
                      : undefined
                  }
                >
                  {" "}
                  · {row.availableCount}/{sequenceCount}
                </span>
              ) : null}
            </span>
            <span className="stats-rank-delta">{formatDelta(row, entry)}</span>
          </li>
        ))}
      </ol>
    </article>
  );
}

function WinsMatrix({
  model,
  implementations,
}: {
  model: StatsModel;
  implementations: Implementation[];
}) {
  return (
    <div className="table-wrap">
      <table className="stats-wins-table">
        <thead>
          <tr>
            <th>Implementation</th>
            {STATS_COLUMNS.map((column) => (
              <th key={column.key}>{column.label}</th>
            ))}
            <th>Total wins</th>
          </tr>
        </thead>
        <tbody>
          {implementations.map((implementation) => {
            const total = totalMetricWins(model, implementation);
            return (
              <tr key={implementation.key}>
                <td>
                  <span className="table-trajectory">
                    <span
                      className="table-swatch"
                      style={{ backgroundColor: implementation.color }}
                    />
                    <span className="table-label">
                      {implementation.label}
                    </span>
                  </span>
                </td>
                {STATS_COLUMNS.map((column) => {
                  const wins =
                    model.wins.get(implementation.key)?.get(column.key) ?? 0;
                  const appearances =
                    model.appearances.get(implementation.key)?.get(column.key) ??
                    0;
                  const bestWins = Math.max(
                    ...model.implementations.map(
                      (candidate) =>
                        model.wins.get(candidate.key)?.get(column.key) ?? 0,
                    ),
                  );
                  const isBest = bestWins > 0 && wins === bestWins;
                  return (
                    <td
                      key={column.key}
                      className={isBest ? "is-best" : undefined}
                    >
                      {appearances > 0 ? `${wins}/${appearances}` : "—"}
                    </td>
                  );
                })}
                <td className="stats-total-cell">{total}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function SequenceTable({
  sequences,
  model,
}: {
  sequences: StatsSequence[];
  model: StatsModel;
}) {
  if (sequences.length === 0) {
    return <p className="empty-state">No sequence matches the filter.</p>;
  }

  return (
    <div className="table-wrap stats-table-wrap">
      <table className="stats-sequence-table">
        <thead>
          <tr>
            <th>Trajectory</th>
            {STATS_COLUMNS.map((column) => (
              <th key={column.key}>
                {column.label}
                <span className="th-unit">{column.unit}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sequences.map((sequence) => (
            <Fragment key={sequence.id}>
              <tr className="stats-sequence-group">
                <td colSpan={STATS_COLUMNS.length + 1}>
                  <span className="stats-sequence-title">
                    {sequence.title}
                  </span>
                  <span className="stats-sequence-ref">
                    vs {sequence.reference.label} ·{" "}
                    {sequence.reference.frames} frames
                  </span>
                  {sequence.skipped && sequence.skipped.length > 0 ? (
                    <span
                      className="stats-sequence-missing"
                      title={sequence.skipped
                        .map((entry) => `${entry.label}: ${entry.reason}`)
                        .join("\n")}
                    >
                      Missing:{" "}
                      {sequence.skipped
                        .map((entry) => entry.label)
                        .join(", ")}
                    </span>
                  ) : null}
                </td>
              </tr>
              {sequence.trajectories.map((trajectory) => {
                const key = implementationKey(trajectory);
                return (
                  <tr key={trajectory.id}>
                    <td>
                      <span className="table-trajectory">
                        <span
                          className="table-swatch"
                          style={{ backgroundColor: trajectory.color }}
                        />
                        <span>
                          <span className="table-label">
                            {trajectory.label}
                          </span>
                          <span className="table-sub">
                            {trajectory.algorithm}
                            {trajectory.variant
                              ? ` · ${trajectory.variant}`
                              : ""}
                          </span>
                        </span>
                      </span>
                    </td>
                    {STATS_COLUMNS.map((column) => {
                      const value = statsValue(trajectory, column);
                      const isBest =
                        model.sequenceWinners
                          .get(sequence.id)
                          ?.get(column.key)
                          ?.has(key) ?? false;
                      return (
                        <td
                          key={column.key}
                          className={isBest ? "is-best" : undefined}
                          title={
                            isBest ? "Best in this sequence" : undefined
                          }
                        >
                          {formatMetric(value, column)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MethodologyPanel({
  referenceLabels,
}: {
  referenceLabels: string[];
}) {
  const referenceText =
    referenceLabels.length === 1
      ? referenceLabels[0]
      : "sequence-specific references";

  return (
    <section className="panel">
      <div className="panel-heading">
        <div className="flex items-center gap-2">
          <Info className="h-4 w-4 text-slate-400" />
          <h2>How to read this</h2>
        </div>
        <span className="panel-kicker">methodology &amp; extending the page</span>
      </div>
      <ul className="stats-method-list">
        <li>
          Every sequence is scored against its own reference ({referenceText}).
          Position and orientation errors use one rigid SE(3) alignment without
          scale; lower is better. Coverage is higher-is-better.
        </li>
        <li>
          Overall values are arithmetic means over the common sequences where
          every compared implementation has a value. Counts and the common set
          are shown; missing data is never treated as zero.
        </li>
        <li>
          Win counts compare implementations within each sequence. Ties count
          for every tied implementation, so the denominator is the number of
          sequences where that implementation has a value. The head-to-head
          cards sum these wins across all metrics.
        </li>
        <li>
          Use the comparison set to include or exclude implementations. Common
          sequence means, win counts, and per-sequence highlights are
          recomputed for the selected methods only.
        </li>
        <li>
          Run-to-run variation is a few percent; treat differences below roughly
          0.1 mm as noise rather than a real ranking change.
        </li>
        <li>
          To add an implementation, add it to{" "}
          <code>webapp/stats.config.json</code> and run{" "}
          <code>npm run export:stats</code>. The page groups implementations by
          algorithm and variant automatically; no component changes are needed.
        </li>
      </ul>
    </section>
  );
}
