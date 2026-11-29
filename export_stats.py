#!/usr/bin/env python3
"""Export compact per-sequence metrics for the webapp stats page.

Reads ``webapp/stats.config.json``, computes the same reference-aligned
metrics as ``export_web_data.py`` for every configured sequence, and writes a
metrics-only ``webapp/public/demo/stats.json`` (no per-frame pose or error
arrays). The webapp groups implementations by algorithm and variant, so adding
an implementation or sequence here is enough to make it appear on the page.

Run from the repository root::

    conda activate hackatum
    python3 export_stats.py --config webapp/stats.config.json

Unlike the viewer exporter, missing trajectories are skipped with a warning so
a partial dataset still produces useful stats.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from export_web_data import (
    build_trajectory,
    die,
    load_config,
    resolve_project_path,
    write_json,
)
from visualize_trajectory import load_tum

WEBAPP_DIR = Path(__file__).resolve().parent / "webapp"
DEFAULT_CONFIG = WEBAPP_DIR / "stats.config.json"
DEFAULT_OUTPUT = WEBAPP_DIR / "public" / "demo" / "stats.json"
SCHEMA_VERSION = 1


def sequence_specs(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalise ``sequences`` entries (strings or objects) to dictionaries."""
    entries = config.get("sequences", [])
    if not isinstance(entries, list) or not entries:
        die("config contains no sequences")
    specs: list[dict[str, Any]] = []
    for entry in entries:
        if isinstance(entry, str):
            specs.append({"id": entry})
        elif isinstance(entry, dict) and entry.get("id"):
            specs.append(entry)
        else:
            die(f"invalid sequence entry: {entry!r}")
    return specs


def sequence_reference(
    config: dict[str, Any], spec: dict[str, Any], sequence: str
) -> tuple[Path, str, str]:
    """Return (resolved path, reference label, source template)."""
    template = str(spec.get("reference", config.get("reference", "")))
    if not template:
        die(f"{sequence}: no reference configured")
    label = str(
        spec.get("reference_label", config.get("reference_label", "Ground truth"))
    )
    return resolve_project_path(template, sequence), label, template


def sequence_title(
    config: dict[str, Any], spec: dict[str, Any], sequence: str
) -> str:
    template = str(spec.get("title", config.get("title_template", "{sequence}")))
    return template.format(sequence=sequence)


def load_existing(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "sequences": []}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        die(f"cannot parse existing stats file {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("sequences"), list):
        die(f"{path}: expected an object with a sequences list")
    return data


def merge_sequences(
    existing: dict[str, Any],
    new_sequences: list[dict[str, Any]],
    replace: bool,
) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    if not replace:
        for entry in existing.get("sequences", []):
            if isinstance(entry, dict) and entry.get("id"):
                by_id[str(entry["id"])] = entry
    for entry in new_sequences:
        by_id[str(entry["id"])] = entry
    return sorted(by_id.values(), key=lambda entry: str(entry["id"]))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export compact per-sequence metrics for the webapp stats page.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG),
        help="stats configuration JSON",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT),
        help="output stats JSON",
    )
    parser.add_argument(
        "--sequences",
        nargs="*",
        default=None,
        help="override the configured sequence list",
    )
    parser.add_argument(
        "--max-dt-ms",
        type=float,
        default=None,
        help="override timestamp matching tolerance",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="drop sequences that are not part of this run",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = load_config(Path(args.config).expanduser())
    specs = sequence_specs(config)
    if args.sequences:
        wanted = set(args.sequences)
        specs = [spec for spec in specs if spec["id"] in wanted]
        missing = wanted - {spec["id"] for spec in specs}
        if missing:
            die(f"sequences not present in the config: {', '.join(sorted(missing))}")

    trajectory_specs = config.get("trajectories", [])
    if not trajectory_specs:
        die("config contains no trajectories")
    max_dt_ms = (
        float(args.max_dt_ms)
        if args.max_dt_ms is not None
        else float(config.get("max_dt_ms", 20.0))
    )

    output_path = Path(args.output).expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_existing(output_path)

    exported: list[dict[str, Any]] = []
    for spec in specs:
        sequence = str(spec["id"])
        reference_path, reference_label, reference_template = sequence_reference(
            config, spec, sequence
        )
        if not reference_path.is_file():
            print(
                f"warning: {sequence}: reference not found: {reference_path}",
                file=sys.stderr,
            )
            continue
        reference = load_tum(reference_path, "reference")
        if len(reference.ts_ms) < 2:
            print(
                f"warning: {sequence}: reference needs at least 2 frames",
                file=sys.stderr,
            )
            continue

        trajectories: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for trajectory_spec in trajectory_specs:
            trajectory_path = resolve_project_path(trajectory_spec["path"], sequence)
            if not trajectory_path.is_file():
                reason = (
                    "file not found: "
                    f"{trajectory_spec['path'].format(sequence=sequence)}"
                )
                skipped.append(
                    {
                        "id": trajectory_spec["id"],
                        "label": trajectory_spec.get("label", trajectory_spec["id"]),
                        "reason": reason,
                    }
                )
                print(
                    f"warning: {sequence}/{trajectory_spec['id']}: {reason}",
                    file=sys.stderr,
                )
                continue
            data = build_trajectory(
                trajectory_spec,
                reference,
                sequence,
                max_dt_ms,
                include_series=False,
                strict=False,
            )
            if data is None:
                skipped.append(
                    {
                        "id": trajectory_spec["id"],
                        "label": trajectory_spec.get("label", trajectory_spec["id"]),
                        "reason": (
                            "fewer than 3 matched frames within "
                            f"{max_dt_ms} ms"
                        ),
                    }
                )
                continue
            data["color"] = str(trajectory_spec.get("color", "#38bdf8"))
            trajectories.append(data)

        if not trajectories:
            print(
                f"warning: {sequence}: no trajectories could be evaluated",
                file=sys.stderr,
            )
            continue

        exported.append(
            {
                "id": sequence,
                "title": sequence_title(config, spec, sequence),
                "reference": {
                    "label": reference_label,
                    "source": reference_template.format(sequence=sequence),
                    "frames": int(len(reference.ts_ms)),
                },
                "trajectories": trajectories,
                "skipped": skipped,
            }
        )
        print(
            f"[{sequence}] {len(trajectories)} trajectories"
            + (f", skipped {len(skipped)}" if skipped else "")
        )

    if not exported:
        die("no sequences could be exported")

    sequences = merge_sequences(existing, exported, args.replace)
    write_json(
        output_path,
        {
            "schema_version": SCHEMA_VERSION,
            "title": str(config.get("title", "Implementation stats")),
            "sequences": sequences,
        },
    )

    summary: dict[str, list[tuple[float, float]]] = {}
    for entry in exported:
        for trajectory in entry["trajectories"]:
            summary.setdefault(trajectory["algorithm"], []).append(
                (
                    trajectory["metrics"]["pos_rmse"],
                    trajectory["metrics"]["ori_rmse"],
                )
            )
    if summary:
        print()
        for algorithm in sorted(summary):
            values = summary[algorithm]
            mean_pos = sum(value[0] for value in values) / len(values)
            mean_ori = sum(value[1] for value in values) / len(values)
            print(
                f"  {algorithm:<12} {len(values):>2} seq  "
                f"pos_rmse {mean_pos * 1000:7.3f} mm  "
                f"ori_rmse {mean_ori:6.3f} deg"
            )

    print()
    print(f"stats: {len(exported)} sequence(s) exported, {len(sequences)} total")
    print(f"output: {output_path}")


if __name__ == "__main__":
    main()
