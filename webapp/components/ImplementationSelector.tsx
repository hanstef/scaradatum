"use client";

import { Check, Layers3 } from "lucide-react";
import type { Implementation } from "@/lib/stats";

type Props = {
  implementations: Implementation[];
  selectedKeys: Set<string>;
  sequenceCount: number;
  onToggle: (key: string) => void;
  onSelectAll: () => void;
  onSelectNone: () => void;
};

export default function ImplementationSelector({
  implementations,
  selectedKeys,
  sequenceCount,
  onToggle,
  onSelectAll,
  onSelectNone,
}: Props) {
  const allSelected =
    implementations.length > 0 &&
    selectedKeys.size === implementations.length;
  const noneSelected = selectedKeys.size === 0;

  return (
    <section className="panel stats-comparison-panel">
      <div className="panel-heading">
        <div className="flex items-center gap-2">
          <Layers3 className="h-4 w-4 text-sky-400" />
          <h2>Comparison set</h2>
        </div>
        <div className="flex items-center gap-1">
          <span className="panel-kicker">
            toggle methods · all statistics recompute
          </span>
          <button
            type="button"
            className="mini-button"
            onClick={onSelectAll}
            disabled={allSelected || implementations.length === 0}
          >
            All
          </button>
          <button
            type="button"
            className="mini-button"
            onClick={onSelectNone}
            disabled={noneSelected}
          >
            None
          </button>
        </div>
      </div>

      <div className="stats-comparison-list">
        {implementations.map((implementation) => {
          const active = selectedKeys.has(implementation.key);
          return (
            <div
              key={implementation.key}
              className={`trajectory-row stats-comparison-row${
                active ? " is-active" : " is-off"
              }`}
            >
              <button
                type="button"
                className="trajectory-toggle"
                aria-pressed={active}
                title={`${active ? "Hide" : "Show"} ${
                  implementation.label
                } in the comparison`}
                onClick={() => onToggle(implementation.key)}
              >
                <span
                  className={`check-box${active ? " is-checked" : ""}`}
                  style={
                    active
                      ? {
                          backgroundColor: implementation.color,
                          borderColor: implementation.color,
                        }
                      : undefined
                  }
                >
                  {active ? <Check className="h-3 w-3 text-slate-950" /> : null}
                </span>
                <span className="trajectory-copy">
                  <span className="trajectory-label">
                    {implementation.label}
                  </span>
                  <span className="trajectory-meta">
                    {implementation.trajectories.size}/{sequenceCount}{" "}
                    sequences
                  </span>
                </span>
              </button>
              <span
                className="trajectory-swatch"
                style={{ backgroundColor: implementation.color }}
              />
            </div>
          );
        })}
      </div>

      <div className="coverage-note">
        <span
          className="coverage-dot"
          style={{
            backgroundColor: selectedKeys.size ? "#38bdf8" : "#475569",
          }}
        />
        {selectedKeys.size} of {implementations.length} implementations
        compared
      </div>
    </section>
  );
}