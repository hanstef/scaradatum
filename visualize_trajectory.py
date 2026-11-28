#!/usr/bin/env python3
"""Compare one or more estimated trajectories with a reference trajectory.

Each trajectory is a TUM-style text file::

    timestamp_ms tx ty tz qx qy qz qw

The reference is the ground truth.  Every file passed with ``--est`` is
aligned to the reference and evaluated with the two challenge metrics:

Position
    One rigid transform (rotation + translation, scale fixed, no reflection)
    is fitted by least squares to the positions only.  The per-frame error is
    the distance in meters between the aligned estimate and the reference.

Orientation
    One constant rotation is fitted by least squares to the orientations only.
    It maps the estimate world frame onto the reference world frame.  The
    per-frame error is the angle in degrees of the remaining relative rotation.

The ``hackatum`` conda environment has numpy/scipy/matplotlib::

    conda activate hackatum
    python scaradatum/visualize_trajectory.py

    python scaradatum/visualize_trajectory.py \
        --ref dataset_extracted/seq01/trajectory.txt \
        --est results/seq01/trajectory.txt results/seq01/trajectory_raw.txt \
        --labels camera raw_imu \
        --metrics pos_rmse pos_max ori_rmse ori_max \
        --save results/seq01/trajectory_comparison.png

Relative paths are resolved against the project root.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    import matplotlib.pyplot as plt
    import numpy as np
    from scipy.spatial.transform import Rotation as R
except ModuleNotFoundError as exc:
    raise SystemExit(
        f"missing dependency: {exc.name}. Activate the 'hackatum' conda "
        "environment or install numpy, scipy and matplotlib."
    )

# ---------------------------------------------------------------------------
# Configuration -- edit these constants if you do not use the CLI arguments
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE_FILE = PROJECT_ROOT / "dataset_extracted" / "seq01" / "trajectory.txt"
ESTIMATE_FILES = [
    PROJECT_ROOT / "results" / "seq01" / "trajectory.txt",
    PROJECT_ROOT / "results" / "seq01" / "trajectory_raw.txt",
]

POS_METRICS = (
    "pos_mse",
    "pos_rmse",
    "pos_mean",
    "pos_median",
    "pos_std",
    "pos_min",
    "pos_max",
    "pos_p95",
    "pos_final",
)
ORI_METRICS = (
    "ori_mse",
    "ori_rmse",
    "ori_mean",
    "ori_median",
    "ori_std",
    "ori_min",
    "ori_max",
    "ori_p95",
    "ori_final",
)
METRIC_CHOICES = POS_METRICS + ORI_METRICS


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------
@dataclass
class Trajectory:
    path: Path
    label: str
    ts_ms: np.ndarray
    pos: np.ndarray
    quats: np.ndarray
    rots: np.ndarray


@dataclass
class Comparison:
    label: str
    trajectory: Trajectory
    ts_ms: np.ndarray
    ref_idx: np.ndarray
    est_idx: np.ndarray
    dt_ms: np.ndarray
    R_pos: np.ndarray
    t_pos: np.ndarray
    aligned_pos: np.ndarray
    R_ori: np.ndarray
    pos_err: np.ndarray
    ori_err_deg: np.ndarray
    pos_stats: dict
    ori_stats: dict
    color: tuple = (0.12, 0.47, 0.71, 1.0)

    @property
    def frames(self) -> int:
        return len(self.pos_err)

    @property
    def max_dt_ms(self) -> float:
        return float(np.max(np.abs(self.dt_ms)))


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def resolve_path(path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def load_tum(path: Path, label: str | None = None) -> Trajectory:
    """Load timestamp_ms tx ty tz qx qy qz qw, sorted by timestamp."""
    if not path.is_file():
        die(f"trajectory file not found: {path}")
    try:
        data = np.loadtxt(path, comments="#", ndmin=2)
    except ValueError as exc:
        die(f"cannot parse {path}: {exc}")
    if data.ndim != 2 or data.shape[1] < 8:
        die(f"{path}: expected at least 8 columns, got shape {data.shape}")
    data = data[:, :8]
    data = data[np.argsort(data[:, 0], kind="stable")]
    ts_ms = data[:, 0]
    pos = data[:, 1:4]
    quats = data[:, 4:8]
    norms = np.linalg.norm(quats, axis=1)
    if np.any(norms < 1e-12):
        die(f"{path}: zero-norm quaternion")
    quats = quats / norms[:, None]
    rots = R.from_quat(quats).as_matrix()
    return Trajectory(
        path=path,
        label=label or path.stem,
        ts_ms=ts_ms,
        pos=pos,
        quats=quats,
        rots=rots,
    )


def match_timestamps(ref_ts, est_ts, max_dt_ms):
    """Match every estimate frame to its nearest reference frame."""
    if len(ref_ts) == 0:
        die("reference trajectory is empty")
    idx = np.searchsorted(ref_ts, est_ts)
    idx = np.clip(idx, 0, len(ref_ts) - 1)
    left = np.clip(idx - 1, 0, len(ref_ts) - 1)
    right = idx
    choose = np.where(
        np.abs(ref_ts[left] - est_ts) <= np.abs(ref_ts[right] - est_ts),
        left,
        right,
    )
    dt = ref_ts[choose] - est_ts
    valid = np.abs(dt) <= max_dt_ms
    return choose[valid], np.nonzero(valid)[0], dt[valid]


# ---------------------------------------------------------------------------
# Challenge metrics
# ---------------------------------------------------------------------------
def align_positions(est_pos, ref_pos):
    """Least-squares rigid transform (no scale, no reflection) for positions."""
    if len(est_pos) < 3:
        die("need at least 3 matched frames for the position alignment")
    mu_e = est_pos.mean(axis=0)
    mu_r = ref_pos.mean(axis=0)
    cov = (est_pos - mu_e).T @ (ref_pos - mu_r)
    U, _, Vt = np.linalg.svd(cov)
    det = np.linalg.det(Vt.T @ U.T)
    D = np.diag([1.0, 1.0, 1.0 if det >= 0.0 else -1.0])
    R_pos = Vt.T @ D @ U.T
    t_pos = mu_r - R_pos @ mu_e
    aligned = (R_pos @ est_pos.T).T + t_pos
    return R_pos, t_pos, aligned


def align_orientations(est_rots, ref_rots):
    """Least-squares constant rotation mapping estimate world -> reference world."""
    M = np.einsum("nij,nkj->ik", ref_rots, est_rots)
    U, _, Vt = np.linalg.svd(M)
    det = np.linalg.det(U @ Vt)
    D = np.diag([1.0, 1.0, 1.0 if det >= 0.0 else -1.0])
    R_ori = U @ D @ Vt
    rel = np.einsum("nji,jk,nkl->nil", ref_rots, R_ori, est_rots)
    cos_angle = np.clip((np.trace(rel, axis1=1, axis2=2) - 1.0) / 2.0, -1.0, 1.0)
    return R_ori, np.degrees(np.arccos(cos_angle))


def error_stats(err):
    err = np.asarray(err, dtype=float)
    return {
        "mean": float(np.mean(err)),
        "median": float(np.median(err)),
        "std": float(np.std(err)),
        "mse": float(np.mean(err * err)),
        "rmse": float(np.sqrt(np.mean(err * err))),
        "min": float(np.min(err)),
        "max": float(np.max(err)),
        "p95": float(np.percentile(err, 95.0)),
        "final": float(err[-1]),
    }


# ---------------------------------------------------------------------------
# Console analytics
# ---------------------------------------------------------------------------
def print_table(comparisons):
    header = (
        f"{'label':<16} {'frames':>6} "
        f"{'pos_rmse':>10} {'pos_min':>10} {'pos_max':>10} {'pos_p95':>10} "
        f"{'ori_rmse':>10} {'ori_min':>10} {'ori_max':>10} {'ori_p95':>10}"
    )
    print(header)
    print("-" * len(header))
    for c in comparisons:
        p, o = c.pos_stats, c.ori_stats
        print(
            f"{c.label:<16} {c.frames:>6d} "
            f"{p['rmse']:>10.6f} {p['min']:>10.6f} {p['max']:>10.6f} {p['p95']:>10.6f} "
            f"{o['rmse']:>10.4f} {o['min']:>10.4f} {o['max']:>10.4f} {o['p95']:>10.4f}"
        )
    print("(position errors in meters, orientation errors in degrees)")


def print_details(c, verbose=False):
    p, o = c.pos_stats, c.ori_stats
    print()
    print(f"[{c.label}] {c.frames} matched frames (max |dt| = {c.max_dt_ms:.3f} ms)")
    print(
        f"  position    MSE={p['mse']:.3e} m^2  RMSE={p['rmse']:.6f} m  "
        f"mean={p['mean']:.6f} m  median={p['median']:.6f} m  "
        f"std={p['std']:.6f} m  min={p['min']:.6f} m  max={p['max']:.6f} m  "
        f"p95={p['p95']:.6f} m  final={p['final']:.6f} m"
    )
    print(
        f"  orientation MSE={o['mse']:.3e} deg^2  RMSE={o['rmse']:.6f} deg  "
        f"mean={o['mean']:.6f} deg  median={o['median']:.6f} deg  "
        f"std={o['std']:.6f} deg  min={o['min']:.6f} deg  max={o['max']:.6f} deg  "
        f"p95={o['p95']:.6f} deg  final={o['final']:.6f} deg"
    )
    if verbose:
        print("  R_pos =\n" + np.array2string(c.R_pos, precision=6, suppress_small=True))
        print("  t_pos =", np.round(c.t_pos, 6))
        print("  R_ori =\n" + np.array2string(c.R_ori, precision=6, suppress_small=True))


def metrics_box_text(comparisons, metrics):
    if not metrics:
        return ""
    lines = []
    for c in comparisons:
        lines.append(c.label)
        parts = []
        for key in metrics:
            domain, name = key.split("_", 1)
            stats = c.pos_stats if domain == "pos" else c.ori_stats
            if name == "mse":
                unit = "m^2" if domain == "pos" else "deg^2"
                parts.append(f"{key}={stats[name]:.3e} {unit}")
            else:
                unit = "m" if domain == "pos" else "deg"
                parts.append(f"{key}={stats[name]:.4f} {unit}")
        for i in range(0, len(parts), 2):
            lines.append("  " + "  ".join(parts[i : i + 2]))
    return "\n".join(lines)


def save_errors(comparisons, directory):
    out_dir = resolve_path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    for c in comparisons:
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", c.label).strip("_") or "trajectory"
        path = out_dir / f"errors_{safe}.csv"
        data = np.column_stack(
            [
                c.ts_ms,
                c.trajectory.ts_ms[c.est_idx],
                c.dt_ms,
                c.pos_err,
                c.ori_err_deg,
            ]
        )
        np.savetxt(
            path,
            data,
            fmt="%.6f",
            delimiter=",",
            header="ref_timestamp_ms,est_timestamp_ms,dt_ms,pos_err_m,ori_err_deg",
            comments="# ",
        )
        print(f"saved errors: {path}")


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------
def _with_png_suffix(path: Path) -> Path:
    return path if path.suffix else path.with_suffix(".png")


def _set_equal_3d_limits(ax, positions):
    all_pos = np.vstack(positions)
    mins = all_pos.min(axis=0)
    maxs = all_pos.max(axis=0)
    mid = (mins + maxs) / 2.0
    max_range = float(np.max(maxs - mins)) / 2.0
    if max_range < 1e-6:
        max_range = 1.0
    ax.set_xlim(mid[0] - max_range, mid[0] + max_range)
    ax.set_ylim(mid[1] - max_range, mid[1] + max_range)
    ax.set_zlim(mid[2] - max_range, mid[2] + max_range)
    ax.set_box_aspect((1.0, 1.0, 1.0))


def plot_single(reference, args):
    fig = plt.figure(figsize=(9, 7))
    ax = fig.add_subplot(111, projection="3d")
    pos = reference.pos
    ax.plot(
        pos[:, 0],
        pos[:, 1],
        pos[:, 2],
        color="royalblue",
        linewidth=2,
        label=reference.label,
    )
    ax.scatter(*pos[0], color="green", s=60, label="start")
    ax.scatter(*pos[-1], color="red", s=60, label="end")
    if args.show_axes:
        step = max(1, len(pos) // 25)
        for i in range(0, len(pos), step):
            z_axis = reference.rots[i][:, 2] * args.axis_scale
            ax.quiver(*pos[i], *z_axis, color="darkorange", alpha=0.8)
    _set_equal_3d_limits(ax, [pos])
    ax.set_xlabel("X (m)")
    ax.set_ylabel("Y (m)")
    ax.set_zlabel("Z (m)")
    ax.grid(True, alpha=0.3)
    ax.legend()
    ax.set_title(args.title or f"Trajectory: {reference.label}")
    fig.tight_layout()
    if args.save:
        path = _with_png_suffix(resolve_path(args.save))
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=160, bbox_inches="tight")
        print(f"saved figure: {path}")
    return fig


def plot_results(reference, comparisons, args):
    fig = plt.figure(figsize=(15, 9))
    gs = fig.add_gridspec(2, 2, width_ratios=[2.1, 1.0], height_ratios=[1.0, 1.0])
    ax3d = fig.add_subplot(gs[:, 0], projection="3d")
    ax_pos = fig.add_subplot(gs[0, 1])
    ax_ori = fig.add_subplot(gs[1, 1])

    ref_pos = reference.pos
    ax3d.plot(
        ref_pos[:, 0],
        ref_pos[:, 1],
        ref_pos[:, 2],
        color="black",
        linewidth=2.0,
        label="reference",
    )
    ax3d.scatter(
        *ref_pos[0], color="green", s=60, marker="o", label="reference start"
    )
    ax3d.scatter(*ref_pos[-1], color="red", s=60, marker="X", label="reference end")

    plotted = [ref_pos]
    plot_data = []
    for c in comparisons:
        if args.plot_align == "position":
            pos = c.aligned_pos
            rots = np.einsum(
                "ij,njk->nik", c.R_pos, c.trajectory.rots[c.est_idx]
            )
        else:
            pos = c.trajectory.pos[c.est_idx]
            rots = c.trajectory.rots[c.est_idx]
        plot_data.append((c, pos, rots))
        plotted.append(pos)
        ax3d.plot(
            pos[:, 0],
            pos[:, 1],
            pos[:, 2],
            color=c.color,
            linewidth=1.5,
            label=c.label,
        )
        ax3d.scatter(*pos[0], color=c.color, s=25, marker="o")

    if args.show_axes:
        step = max(1, len(ref_pos) // 25)
        for i in range(0, len(ref_pos), step):
            z_axis = reference.rots[i][:, 2] * args.axis_scale
            ax3d.quiver(*ref_pos[i], *z_axis, color="darkorange", alpha=0.7)
        for c, pos, rots in plot_data:
            step = max(1, len(pos) // 25)
            for i in range(0, len(pos), step):
                z_axis = rots[i][:, 2] * args.axis_scale
                ax3d.quiver(*pos[i], *z_axis, color=c.color, alpha=0.5)

    _set_equal_3d_limits(ax3d, plotted)
    ax3d.set_xlabel("X (m)")
    ax3d.set_ylabel("Y (m)")
    ax3d.set_zlabel("Z (m)")
    ax3d.grid(True, alpha=0.3)
    ax3d.legend(loc="upper right", fontsize=8)
    if args.plot_align == "position":
        ax3d.set_title(args.title or "Trajectory comparison (position-aligned)")
    else:
        ax3d.set_title(args.title or "Trajectory comparison (raw frames)")

    if args.metrics:
        text = metrics_box_text(comparisons, args.metrics)
        if text:
            ax3d.text2D(
                0.02,
                0.98,
                text,
                transform=ax3d.transAxes,
                fontsize=8,
                family="monospace",
                va="top",
                ha="left",
                bbox=dict(
                    boxstyle="round",
                    facecolor="white",
                    alpha=0.85,
                    edgecolor="0.7",
                ),
            )

    for c in comparisons:
        t_s = (c.ts_ms - reference.ts_ms[0]) / 1000.0
        ax_pos.plot(t_s, c.pos_err, color=c.color, linewidth=1.2, label=c.label)
        ax_ori.plot(t_s, c.ori_err_deg, color=c.color, linewidth=1.2, label=c.label)
    ax_pos.set_xlabel("time since reference start (s)")
    ax_pos.set_ylabel("position error (m)")
    ax_pos.set_title("Position error (aligned)")
    ax_pos.grid(True, alpha=0.3)
    ax_pos.legend(fontsize=7)
    ax_ori.set_xlabel("time since reference start (s)")
    ax_ori.set_ylabel("orientation error (deg)")
    ax_ori.set_title("Orientation error (aligned)")
    ax_ori.grid(True, alpha=0.3)
    ax_ori.legend(fontsize=7)

    fig.tight_layout()
    if args.save:
        path = _with_png_suffix(resolve_path(args.save))
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=160, bbox_inches="tight")
        print(f"saved figure: {path}")
    return fig


def plot_histograms(comparisons, save_path):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for c in comparisons:
        axes[0].hist(c.pos_err, bins=40, alpha=0.45, color=c.color, label=c.label)
        axes[1].hist(
            c.ori_err_deg, bins=40, alpha=0.45, color=c.color, label=c.label
        )
    axes[0].set_xlabel("position error (m)")
    axes[0].set_ylabel("frames")
    axes[0].set_title("Position error distribution")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend(fontsize=8)
    axes[1].set_xlabel("orientation error (deg)")
    axes[1].set_ylabel("frames")
    axes[1].set_title("Orientation error distribution")
    axes[1].grid(True, alpha=0.3)
    axes[1].legend(fontsize=8)
    fig.tight_layout()
    if save_path:
        path = _with_png_suffix(resolve_path(save_path))
        hist_path = path.with_name(path.stem + "_hist" + path.suffix)
        fig.savefig(hist_path, dpi=160, bbox_inches="tight")
        print(f"saved histogram figure: {hist_path}")
    return fig


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(
        description="Compare estimated trajectories with a reference trajectory.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--ref", default=REFERENCE_FILE, help="reference trajectory")
    parser.add_argument(
        "--est",
        nargs="*",
        default=list(ESTIMATE_FILES),
        help="estimated trajectories (empty list plots only the reference)",
    )
    parser.add_argument("--labels", nargs="*", default=None, help="labels for --est")
    parser.add_argument(
        "--max-dt-ms",
        type=float,
        default=20.0,
        help="timestamp matching tolerance",
    )
    parser.add_argument(
        "--plot-align",
        choices=("position", "raw"),
        default="position",
        help="3D plot in the reference frame or in the original frames",
    )
    parser.add_argument(
        "--show-axes",
        action="store_true",
        help="draw camera forward axes",
    )
    parser.add_argument(
        "--axis-scale",
        type=float,
        default=0.05,
        help="camera axis length in meters",
    )
    parser.add_argument(
        "--hist",
        action="store_true",
        help="add error histograms",
    )
    parser.add_argument(
        "--metrics",
        nargs="*",
        default=[],
        choices=METRIC_CHOICES,
        help="metrics to show in the plot (none by default)",
    )
    parser.add_argument("--save", default=None, help="save the main figure (PNG/PDF)")
    parser.add_argument(
        "--no-show",
        action="store_true",
        help="do not open the interactive window",
    )
    parser.add_argument(
        "--save-errors",
        default=None,
        help="write per-frame errors to this directory",
    )
    parser.add_argument("--title", default=None, help="override the plot title")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="print the fitted transforms",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    ref = load_tum(resolve_path(args.ref), "reference")
    if len(ref.ts_ms) < 2:
        die("reference trajectory needs at least 2 frames")

    print(
        f"reference: {ref.path} ({len(ref.ts_ms)} frames, "
        f"{(ref.ts_ms[-1] - ref.ts_ms[0]) / 1000.0:.2f} s)"
    )
    print(
        f"  start pos (m): {ref.pos[0].round(4)} | "
        f"end pos (m): {ref.pos[-1].round(4)}"
    )
    print(f"  start quat (xyzw): {ref.quats[0].round(4)}")

    est_paths = [resolve_path(p) for p in args.est]
    if args.labels is not None and len(args.labels) != len(est_paths):
        die("--labels must have one name per --est file")
    if not est_paths:
        plot_single(ref, args)
        if args.no_show:
            plt.close("all")
        else:
            plt.show()
        return

    comparisons = []
    cmap = plt.cm.tab10
    for i, path in enumerate(est_paths):
        label = args.labels[i] if args.labels else path.stem
        est = load_tum(path, label)
        ref_idx, est_idx, dt_ms = match_timestamps(
            ref.ts_ms, est.ts_ms, args.max_dt_ms
        )
        if len(ref_idx) < 3:
            die(
                f"{label}: only {len(ref_idx)} matched frames within "
                f"{args.max_dt_ms} ms"
            )
        ref_pos = ref.pos[ref_idx]
        est_pos = est.pos[est_idx]
        ref_rots = ref.rots[ref_idx]
        est_rots = est.rots[est_idx]
        R_pos, t_pos, aligned_pos = align_positions(est_pos, ref_pos)
        R_ori, ori_err_deg = align_orientations(est_rots, ref_rots)
        pos_err = np.linalg.norm(aligned_pos - ref_pos, axis=1)
        comparisons.append(
            Comparison(
                label=label,
                trajectory=est,
                ts_ms=ref.ts_ms[ref_idx],
                ref_idx=ref_idx,
                est_idx=est_idx,
                dt_ms=dt_ms,
                R_pos=R_pos,
                t_pos=t_pos,
                aligned_pos=aligned_pos,
                R_ori=R_ori,
                pos_err=pos_err,
                ori_err_deg=ori_err_deg,
                pos_stats=error_stats(pos_err),
                ori_stats=error_stats(ori_err_deg),
                color=cmap(i % 10),
            )
        )
        print(
            f"[{label}] {len(est.ts_ms)} frames, matched {len(ref_idx)} "
            f"(max |dt| = {np.max(np.abs(dt_ms)):.3f} ms)"
        )

    print()
    print_table(comparisons)
    for c in comparisons:
        print_details(c, verbose=args.verbose)
    if args.save_errors:
        save_errors(comparisons, args.save_errors)

    plot_results(ref, comparisons, args)
    if args.hist:
        plot_histograms(comparisons, args.save)
    if args.no_show:
        plt.close("all")
    else:
        plt.show()


if __name__ == "__main__":
    main()

