#!/usr/bin/env python3
"""Fuse camera-frame trajectories from COLMAP, ORB-SLAM3 and Basalt.

The inputs are metric TUM files (``timestamp_ms tx ty tz qx qy qz qw``).
All estimates are aligned to the COLMAP trajectory before fusion, because the
raw world frames of the three methods are unrelated.  COLMAP also provides the
common timestamp grid.

Two fusion modes are available:

``weighted``
    Weighted average of COLMAP and ORB-SLAM3.  The default weights are the
    best fixed pair over ``seq01``-``seq10``: COLMAP 0.35 / ORB-SLAM3 0.65.

``robust-pair``
    Three-way consensus.  If all methods agree, use a weighted average; if two
    agree and the third is far away, average the closest pair; otherwise use a
    medoid fallback.  Basalt is excluded from the all-agree average by default
    because it is much less accurate on the current sequences.

Outputs are written to ``outputs/fusion/<sequence>/`` by default.  The output
TUM remains in the COLMAP frame; ``eval_traj.py`` or the web exporter performs
the final alignment to the reference.

Run from the ``scaradatum/`` repository root with the ``hackatum`` environment:

    conda run -n hackatum python3 fusion_traj.py seq01 seq11 --mode both
    conda run -n hackatum python3 fusion_traj.py seq01 --mode weighted \
        --weights colmap=0.50,orbslam3=0.50 --tag equal
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
from scipy.spatial.transform import Rotation as R

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from visualize_trajectory import (  # noqa: E402
    Trajectory,
    align_orientations,
    align_positions,
    error_stats,
    load_tum,
    match_timestamps,
)

ANCHOR = "colmap"
METHODS = ("basalt", "orbslam3", "colmap")
WEIGHT_ALIASES = {
    "basalt": "basalt",
    "orb": "orbslam3",
    "orbslam3": "orbslam3",
    "colmap": "colmap",
}
DEFAULT_WEIGHTS = "colmap=0.35,orbslam3=0.65"
DEFAULT_ALL_AGREE_WEIGHTS = "colmap=0.50,orbslam3=0.50,basalt=0.00"
DEFAULT_AGREE_THRESHOLD = 0.004
DEFAULT_FAR_RATIO = 2.5


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def resolve_path(path: Path | str) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def input_paths(sequence: str) -> dict[str, Path]:
    return {
        "basalt": PROJECT_ROOT / "results" / sequence / "trajectory.txt",
        "orbslam3": PROJECT_ROOT / "deliveries" / f"{sequence}.txt",
        "colmap": PROJECT_ROOT / "outputs" / "colmap" / sequence / "trajectory.txt",
    }


def parse_weights(text: str) -> dict[str, float]:
    """Parse ``colmap=0.35,orbslam3=0.65`` into canonical method names."""
    weights: dict[str, float] = {}
    for token in text.split(","):
        token = token.strip()
        if not token:
            continue
        if "=" not in token:
            die(f"invalid weight {token!r}; expected name=value")
        key, value_text = (part.strip() for part in token.split("=", 1))
        method = WEIGHT_ALIASES.get(key.lower())
        if method is None:
            die(f"unknown method {key!r}; choose from {sorted(WEIGHT_ALIASES)}")
        try:
            value = float(value_text)
        except ValueError:
            die(f"invalid weight value {value_text!r} for {key}")
        if value < 0.0:
            die(f"weight for {key} must be non-negative")
        weights[method] = value
    if not weights or sum(weights.values()) <= 0.0:
        die("at least one positive weight is required")
    return weights


def normalized_weights(weights: dict[str, float], names: Iterable[str]) -> dict[str, float]:
    names = list(names)
    local = {name: float(weights.get(name, 0.0)) for name in names}
    total = sum(local.values())
    if total <= 0.0:
        die(f"no positive weight for methods {names}")
    return {name: value / total for name, value in local.items()}


@dataclass
class Series:
    """One estimate sampled on the COLMAP timestamp grid."""

    name: str
    ts_ms: np.ndarray
    pos: np.ndarray
    quats: np.ndarray
    available: np.ndarray


@dataclass
class FusionResult:
    ts_ms: np.ndarray
    pos: np.ndarray
    quats: np.ndarray
    details: dict


def _normalize_quats(quats: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(quats, axis=1)
    if np.any(norms < 1e-12):
        die("encountered a zero-norm quaternion")
    return quats / norms[:, None]


def load_series(
    sequence: str,
    names: Iterable[str],
    max_dt_ms: float,
) -> tuple[Trajectory, dict[str, Series], dict[str, Path]]:
    """Load methods and align every non-COLMAP method to COLMAP."""
    names = list(names)
    all_paths = input_paths(sequence)
    paths = {name: all_paths[name] for name in names}
    for name in names:
        if not paths[name].is_file():
            die(f"{sequence}: missing {name} trajectory: {paths[name]}")
    if ANCHOR not in names:
        die("the COLMAP anchor is required")

    anchor = load_tum(paths[ANCHOR], ANCHOR)
    n = len(anchor.ts_ms)
    series: dict[str, Series] = {
        ANCHOR: Series(
            name=ANCHOR,
            ts_ms=anchor.ts_ms,
            pos=anchor.pos.copy(),
            quats=anchor.quats.copy(),
            available=np.ones(n, dtype=bool),
        )
    }

    for name in names:
        if name == ANCHOR:
            continue
        estimate = load_tum(paths[name], name)
        anchor_idx, est_idx, _ = match_timestamps(
            anchor.ts_ms, estimate.ts_ms, max_dt_ms
        )
        if len(anchor_idx) < 3:
            die(
                f"{sequence}: only {len(anchor_idx)} {name} frames match COLMAP "
                f"within {max_dt_ms} ms"
            )
        _, _, aligned_pos = align_positions(
            estimate.pos[est_idx], anchor.pos[anchor_idx]
        )
        rotation, _ = align_orientations(
            estimate.rots[est_idx], anchor.rots[anchor_idx]
        )
        aligned_rots = np.einsum("ij,njk->nik", rotation, estimate.rots[est_idx])
        aligned_quats = R.from_matrix(aligned_rots).as_quat()

        pos = np.full((n, 3), np.nan)
        quats = np.full((n, 4), np.nan)
        available = np.zeros(n, dtype=bool)
        pos[anchor_idx] = aligned_pos
        quats[anchor_idx] = aligned_quats
        available[anchor_idx] = True
        series[name] = Series(
            name=name,
            ts_ms=anchor.ts_ms,
            pos=pos,
            quats=quats,
            available=available,
        )

    return anchor, series, paths


def _canonical_quat(quat: np.ndarray) -> np.ndarray:
    quat = np.asarray(quat, dtype=float)
    norm = float(np.linalg.norm(quat))
    if norm < 1e-12:
        die("encountered a zero-norm quaternion")
    quat = quat / norm
    return -quat if quat[3] < 0.0 else quat


def _slerp(q0: np.ndarray, q1: np.ndarray, t: float) -> np.ndarray:
    """Spherical interpolation from q0 to q1."""
    q0 = _canonical_quat(q0)
    q1 = np.asarray(q1, dtype=float)
    q1 = q1 / np.linalg.norm(q1)
    dot = float(np.dot(q0, q1))
    if dot < 0.0:
        q1 = -q1
        dot = -dot
    dot = float(np.clip(dot, -1.0, 1.0))
    if dot > 0.9995:
        return _canonical_quat((1.0 - t) * q0 + t * q1)
    theta = np.arccos(dot)
    sin_theta = np.sin(theta)
    return _canonical_quat(
        np.sin((1.0 - t) * theta) / sin_theta * q0
        + np.sin(t * theta) / sin_theta * q1
    )


def _average_quats(quats: list[np.ndarray], weights: list[float]) -> np.ndarray:
    """Weighted quaternion average with sign alignment."""
    items = [
        (np.asarray(q, dtype=float), float(w))
        for q, w in zip(quats, weights)
        if w > 1e-12
    ]
    if not items:
        die("cannot average zero-weight quaternions")
    if len(items) == 1:
        return _canonical_quat(items[0][0])
    if len(items) == 2:
        w0, w1 = items[0][1], items[1][1]
        return _slerp(items[0][0], items[1][0], w1 / (w0 + w1))
    reference = _canonical_quat(items[0][0])
    total = sum(weight for _, weight in items)
    acc = np.zeros(4)
    for quat, weight in items:
        quat = np.asarray(quat, dtype=float)
        quat = quat / np.linalg.norm(quat)
        if float(np.dot(reference, quat)) < 0.0:
            quat = -quat
        acc += weight * quat
    return _canonical_quat(acc / total)


def _available(series: dict[str, Series], frame: int, names: Iterable[str]) -> list[str]:
    return [name for name in names if series[name].available[frame]]


def _weighted_frame(
    series: dict[str, Series],
    frame: int,
    names: list[str],
    weights: dict[str, float],
) -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    available = _available(series, frame, names)
    local = normalized_weights(weights, available)
    position = np.zeros(3)
    quats: list[np.ndarray] = []
    quat_weights: list[float] = []
    for name in available:
        weight = local[name]
        position += weight * series[name].pos[frame]
        if weight > 1e-12:
            quats.append(series[name].quats[frame])
            quat_weights.append(weight)
    return position, _average_quats(quats, quat_weights), local


def fuse_weighted(
    ts_ms: np.ndarray,
    series: dict[str, Series],
    weights: dict[str, float],
) -> FusionResult:
    names = ["colmap", "orbslam3"]
    normalized = normalized_weights(weights, names)
    rows_t: list[float] = []
    rows_p: list[np.ndarray] = []
    rows_q: list[np.ndarray] = []
    fallback_frames = 0
    for frame, timestamp in enumerate(ts_ms):
        available = _available(series, frame, names)
        if not available:
            continue
        if len(available) == 1:
            fallback_frames += 1
        position, quat, _ = _weighted_frame(series, frame, names, normalized)
        rows_t.append(float(timestamp))
        rows_p.append(position)
        rows_q.append(quat)
    return FusionResult(
        ts_ms=np.asarray(rows_t),
        pos=np.asarray(rows_p),
        quats=np.asarray(rows_q),
        details={
            "mode": "weighted",
            "input_weights": normalized,
            "frames": len(rows_t),
            "single_method_fallbacks": fallback_frames,
            "method_frames": {
                name: int(series[name].available.sum()) for name in names
            },
        },
    )


def fuse_robust_pair(
    ts_ms: np.ndarray,
    series: dict[str, Series],
    all_agree_weights: dict[str, float],
    agree_threshold: float,
    far_ratio: float,
    fallback: str,
    pair_mode: str,
) -> FusionResult:
    names = list(METHODS)
    weights = normalized_weights(all_agree_weights, names)
    rows_t: list[float] = []
    rows_p: list[np.ndarray] = []
    rows_q: list[np.ndarray] = []
    counts: Counter[str] = Counter()
    pair_counts: Counter[str] = Counter()
    medoid_counts: Counter[str] = Counter()

    for frame, timestamp in enumerate(ts_ms):
        available = _available(series, frame, names)
        if not available:
            continue
        if len(available) == 1:
            counts["single_method_fallback"] += 1
            position = series[available[0]].pos[frame]
            quat = series[available[0]].quats[frame]
        elif len(available) == 2:
            counts["two_methods"] += 1
            position, quat, _ = _weighted_frame(series, frame, names, weights)
        else:
            pairs = [
                ("basalt", "orbslam3"),
                ("basalt", "colmap"),
                ("orbslam3", "colmap"),
            ]
            distances = [
                float(np.linalg.norm(series[a].pos[frame] - series[b].pos[frame]))
                for a, b in pairs
            ]
            dmin = min(distances)
            dmax = max(distances)
            if dmax <= agree_threshold:
                counts["all_agree"] += 1
                position, quat, _ = _weighted_frame(series, frame, names, weights)
            elif dmin <= agree_threshold and dmax / max(dmin, 1e-12) >= far_ratio:
                counts["closest_pair"] += 1
                pair_index = int(np.argmin(distances))
                first, second = pairs[pair_index]
                pair_counts[f"{first}+{second}"] += 1
                if pair_mode == "weighted":
                    pair_weights = normalized_weights(weights, [first, second])
                else:
                    pair_weights = {first: 0.5, second: 0.5}
                position, quat, _ = _weighted_frame(
                    series, frame, [first, second], pair_weights
                )
            else:
                counts["medoid_fallback"] += 1
                medoid_distances = [
                    sum(
                        float(
                            np.linalg.norm(
                                series[name].pos[frame] - series[other].pos[frame]
                            )
                        )
                        for other in names
                        if other != name
                    )
                    for name in names
                ]
                if fallback == "colmap":
                    chosen = "colmap"
                    counts["fallback_colmap"] += 1
                else:
                    chosen = names[int(np.argmin(medoid_distances))]
                    counts["fallback_medoid"] += 1
                medoid_counts[chosen] += 1
                position = series[chosen].pos[frame]
                quat = series[chosen].quats[frame]
        rows_t.append(float(timestamp))
        rows_p.append(position)
        rows_q.append(quat)

    return FusionResult(
        ts_ms=np.asarray(rows_t),
        pos=np.asarray(rows_p),
        quats=np.asarray(rows_q),
        details={
            "mode": "robust-pair",
            "all_agree_weights": weights,
            "agree_threshold_m": agree_threshold,
            "far_ratio": far_ratio,
            "fallback": fallback,
            "pair_mode": pair_mode,
            "frames": len(rows_t),
            "counts": dict(sorted(counts.items())),
            "pair_counts": dict(sorted(pair_counts.items())),
            "medoid_counts": dict(sorted(medoid_counts.items())),
            "method_frames": {
                name: int(series[name].available.sum()) for name in names
            },
        },
    )
def write_tum(path: Path, result: FusionResult) -> None:
    if len(result.ts_ms) < 3:
        die(f"{path}: only {len(result.ts_ms)} fused poses")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for timestamp, position, quat in zip(
            result.ts_ms, result.pos, result.quats
        ):
            quat = _canonical_quat(quat)
            handle.write(
                "%.3f %.7f %.7f %.7f %.7f %.7f %.7f %.7f\n"
                % (
                    timestamp,
                    position[0],
                    position[1],
                    position[2],
                    quat[0],
                    quat[1],
                    quat[2],
                    quat[3],
                )
            )


def reference_for(
    sequence: str, override: str | None
) -> tuple[Path | None, str]:
    if override:
        path = resolve_path(Path(override.format(sequence=sequence)))
        if not path.is_file():
            die(f"reference not found: {path}")
        label = (
            "Ground truth"
            if "dataset_extracted" in str(path)
            else "ORB-SLAM3 reference"
        )
        return path, label
    ground_truth = PROJECT_ROOT / "dataset_extracted" / sequence / "trajectory.txt"
    if ground_truth.is_file():
        return ground_truth, "Ground truth"
    orb = PROJECT_ROOT / "deliveries" / f"{sequence}.txt"
    if orb.is_file():
        return orb, "ORB-SLAM3 reference"
    return None, ""


def evaluate_result(
    result: FusionResult,
    reference_path: Path,
    max_dt_ms: float,
) -> dict:
    reference = load_tum(reference_path, "reference")
    ref_idx, est_idx, _ = match_timestamps(
        reference.ts_ms, result.ts_ms, max_dt_ms
    )
    if len(ref_idx) < 3:
        return {
            "matched_frames": int(len(ref_idx)),
            "error": "fewer than 3 matched frames",
        }
    _, _, aligned_pos = align_positions(
        result.pos[est_idx], reference.pos[ref_idx]
    )
    _, ori_err_deg = align_orientations(
        R.from_quat(result.quats[est_idx]).as_matrix(),
        reference.rots[ref_idx],
    )
    pos_stats = error_stats(
        np.linalg.norm(aligned_pos - reference.pos[ref_idx], axis=1)
    )
    ori_stats = error_stats(ori_err_deg)
    return {
        "matched_frames": int(len(ref_idx)),
        "pos_rmse": float(pos_stats["rmse"]),
        "pos_mean": float(pos_stats["mean"]),
        "pos_p95": float(pos_stats["p95"]),
        "pos_max": float(pos_stats["max"]),
        "ori_rmse": float(ori_stats["rmse"]),
        "ori_mean": float(ori_stats["mean"]),
        "ori_p95": float(ori_stats["p95"]),
        "ori_max": float(ori_stats["max"]),
    }


def write_stats(
    path: Path,
    sequence: str,
    result: FusionResult,
    paths: dict[str, Path],
    reference_path: Path | None,
    reference_label: str,
    max_dt_ms: float,
) -> dict:
    reference_is_input = (
        reference_path is not None
        and reference_path.resolve() in {p.resolve() for p in paths.values()}
    )
    stats: dict = {
        "sequence": sequence,
        "mode": result.details["mode"],
        "anchor": ANCHOR,
        "frames": int(len(result.ts_ms)),
        "inputs": {name: str(path) for name, path in paths.items()},
        "fusion": result.details,
        "output": str(path.with_name(path.name.replace("_stats.json", ".txt"))),
    }
    if reference_path is not None:
        stats["reference"] = {
            "path": str(reference_path),
            "label": reference_label,
            "is_fusion_input": bool(reference_is_input),
        }
        stats["metrics"] = evaluate_result(result, reference_path, max_dt_ms)
    else:
        stats["reference"] = None

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    return stats
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fuse COLMAP, ORB-SLAM3 and Basalt trajectories."
    )
    parser.add_argument("seqs", nargs="+", help="sequence names, e.g. seq01 seq11")
    parser.add_argument(
        "--mode",
        choices=("weighted", "robust-pair", "both"),
        default="both",
        help="fusion mode (default: both)",
    )
    parser.add_argument(
        "--weights",
        default=DEFAULT_WEIGHTS,
        help=f"COLMAP/ORB weights (default: {DEFAULT_WEIGHTS})",
    )
    parser.add_argument(
        "--all-agree-weights",
        default=DEFAULT_ALL_AGREE_WEIGHTS,
        help=f"robust all-agree weights (default: {DEFAULT_ALL_AGREE_WEIGHTS})",
    )
    parser.add_argument(
        "--agree-threshold",
        type=float,
        default=DEFAULT_AGREE_THRESHOLD,
        help="all-agree distance threshold in metres",
    )
    parser.add_argument(
        "--far-ratio",
        type=float,
        default=DEFAULT_FAR_RATIO,
        help="minimum max/min pairwise distance ratio for closest-pair fusion",
    )
    parser.add_argument(
        "--fallback",
        choices=("medoid", "colmap"),
        default="medoid",
        help="all-disagree fallback (default: medoid)",
    )
    parser.add_argument(
        "--pair-mode",
        choices=("equal", "weighted"),
        default="equal",
        help="closest-pair weighting (default: equal)",
    )
    parser.add_argument(
        "--tag",
        default="",
        help="optional filename suffix, e.g. equal",
    )
    parser.add_argument(
        "--out-dir",
        default=str(PROJECT_ROOT / "outputs" / "fusion"),
        help="output root (default: outputs/fusion)",
    )
    parser.add_argument(
        "--reference",
        default=None,
        help=(
            "optional reference TUM template; {sequence} is substituted. "
            "By default uses dataset_extracted/<seq>/trajectory.txt, then "
            "deliveries/<seq>.txt."
        ),
    )
    parser.add_argument(
        "--max-dt-ms",
        type=float,
        default=20.0,
        help="maximum timestamp association difference (default: 20 ms)",
    )
    args = parser.parse_args()

    weights = parse_weights(args.weights)
    all_agree_weights = parse_weights(args.all_agree_weights)
    output_root = resolve_path(Path(args.out_dir))
    for sequence in args.seqs:
        reference_path, reference_label = reference_for(sequence, args.reference)
        jobs: list[tuple[str, FusionResult, dict[str, Path]]] = []

        if args.mode in ("weighted", "both"):
            anchor, series, paths = load_series(
                sequence, ["colmap", "orbslam3"], args.max_dt_ms
            )
            result = fuse_weighted(anchor.ts_ms, series, weights)
            jobs.append(("weighted", result, paths))

        if args.mode in ("robust-pair", "both"):
            anchor, series, paths = load_series(
                sequence, list(METHODS), args.max_dt_ms
            )
            result = fuse_robust_pair(
                anchor.ts_ms,
                series,
                all_agree_weights,
                args.agree_threshold,
                args.far_ratio,
                args.fallback,
                args.pair_mode,
            )
            jobs.append(("robust_pair", result, paths))

        sequence_dir = output_root / sequence
        for stem, result, paths in jobs:
            if args.tag:
                stem = f"{stem}_{args.tag}"
            trajectory_path = sequence_dir / f"{stem}.txt"
            stats_path = sequence_dir / f"{stem}_stats.json"
            write_tum(trajectory_path, result)
            stats = write_stats(
                stats_path,
                sequence,
                result,
                paths,
                reference_path,
                reference_label,
                args.max_dt_ms,
            )
            print(
                f"{sequence} {result.details['mode']}: "
                f"{result.details['frames']} frames -> {trajectory_path}"
            )
            metrics = stats.get("metrics")
            if metrics and "error" not in metrics:
                print(
                    f"  pos_rmse {metrics['pos_rmse']:.4f} m, "
                    f"ori_rmse {metrics['ori_rmse']:.4f} deg vs "
                    f"{reference_label}"
                    + (
                        " (reference is a fusion input)"
                        if stats["reference"]["is_fusion_input"]
                        else ""
                    )
                )


if __name__ == "__main__":
    main()