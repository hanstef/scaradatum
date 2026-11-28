"use client";

import { Check, Layers3 } from "lucide-react";
import type { LoadedTrajectory } from "@/lib/types";

type Props = {
  trajectories: LoadedTrajectory[];
  referenceLabel: string;
  selectedIds: Set<string>;
  onToggle: (id: string) => void;
  onSelectAll: () => void;
  onSelectNone: () => void;
  onSolo: (id: string) => void;
};

export default function TrajectorySelector({
  trajectories,
  referenceLabel,
  selectedIds,
  onToggle,
  onSelectAll,
  onSelectNone,
  onSolo,
}: Props) {
  return (
    <section className="panel controls-panel">
      <div className="panel-heading">
        <div className="flex items-center gap-2">
          <Layers3 className="h-4 w-4 text-sky-400" />
          <h2>Layers</h2>
        </div>
        <div className="flex items-center gap-1">
          <span className="panel-kicker">vs {referenceLabel}</span>
          <button type="button" className="mini-button" onClick={onSelectAll}>
            All
          </button>
          <button type="button" className="mini-button" onClick={onSelectNone}>
            None
          </button>
        </div>
      </div>

      <div className="trajectory-list">
        {trajectories.map((trajectory) => {
          const active = selectedIds.has(trajectory.id);
          return (
            <div
              key={trajectory.id}
              className={`trajectory-row ${active ? "is-active" : ""}`}
            >
              <button
                type="button"
                className="trajectory-toggle"
                aria-pressed={active}
                onClick={() => onToggle(trajectory.id)}
              >
                <span
                  className={`check-box ${active ? "is-checked" : ""}`}
                  style={
                    active
                      ? { backgroundColor: trajectory.color, borderColor: trajectory.color }
                      : undefined
                  }
                >
                  {active ? <Check className="h-3 w-3 text-slate-950" /> : null}
                </span>
                <span className="trajectory-copy">
                  <span className="trajectory-label">
                    {trajectory.label}
                    <span className="trajectory-variant">
                      {trajectory.algorithm}
                      {trajectory.variant ? ` · ${trajectory.variant}` : ""}
                    </span>
                  </span>
                  <span className="trajectory-meta">
                    {trajectory.matched_frames} frames ·{" "}
                    {(trajectory.coverage * 100).toFixed(1)}% coverage
                  </span>
                </span>
              </button>
              <button
                type="button"
                className="solo-button"
                title={`Show only ${trajectory.label}`}
                onClick={() => onSolo(trajectory.id)}
              >
                Solo
              </button>
              <span
                className="trajectory-swatch"
                style={{ backgroundColor: trajectory.color }}
              />
            </div>
          );
        })}
      </div>

      <div className="coverage-note">
        <span
          className="coverage-dot"
          style={{ backgroundColor: selectedIds.size ? "#38bdf8" : "#475569" }}
        />
        {selectedIds.size} of {trajectories.length} trajectories visible
      </div>
    </section>
  );
}
