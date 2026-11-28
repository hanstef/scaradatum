#!/usr/bin/env python3
"""Evaluate one estimate per sequence and print a compact ATE table.

Paths are templates containing ``{seq}``:

    python3 scaradatum/eval_all.py \
        --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
        --gt  'dataset_extracted/{seq}/trajectory.txt' \
        --anchor 2
    # any other estimate file, for example the keyframe trajectory
    python3 scaradatum/eval_all.py \
        --est 'outputs/orbslam3/{seq}-stereo/kf_{seq}-stereo.txt' \
        --gt  'dataset_extracted/{seq}/trajectory.txt'

Only sequences whose estimate exists are reported, so the script can be run
while a batch is still producing files.

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from eval_traj import align, associate, error_stats, read_trajectory  # noqa: E402


def evaluate(est_path: Path, gt_path: Path, max_diff: float, anchor: float):
    estimate = read_trajectory(est_path)
    truth = read_trajectory(gt_path)
    pairs = associate(estimate, truth, max_diff)
    if len(pairs) < 3:
        return None
    est_pts = [est for _, est, _ in pairs]
    gt_pts = [gt for _, _, gt in pairs]
    r, t = align(est_pts, gt_pts)
    stats = error_stats(r, t, pairs)
    drift = None
    if anchor > 0.0:
        t0 = truth[0][0]
        head = [(est, gt) for ts, est, gt in pairs if ts - t0 <= anchor]
        if len(head) >= 3:
            ra, ta = align([e for e, _ in head], [g for _, g in head])
            drift = error_stats(ra, ta, pairs)
    return len(pairs), stats, drift


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--est", required=True, help="estimate path template")
    parser.add_argument("--gt", required=True, help="ground-truth path template")
    parser.add_argument(
        "--seqs", nargs="*",
        default=[f"seq{n:02d}" for n in range(1, 11)],
        help="sequence names (default: seq01..seq10)",
    )
    parser.add_argument("--max-diff", type=float, default=0.02)
    parser.add_argument("--anchor", type=float, default=0.0)
    args = parser.parse_args()

    header = f"{'seq':7s} {'poses':>6s} {'rmse[mm]':>9s} {'max[mm]':>8s} {'last[mm]':>9s}"
    if args.anchor > 0.0:
        header += f" {'drift[mm]':>10s}"
    print(header)
    print("-" * len(header))

    rmses = []
    for seq in args.seqs:
        est_path = PROJECT_ROOT / args.est.format(seq=seq)
        gt_path = PROJECT_ROOT / args.gt.format(seq=seq)
        if not est_path.is_file() or not gt_path.is_file():
            print(f"{seq:7s} {'-':>6s} (missing)")
            continue
        result = evaluate(est_path, gt_path, args.max_diff, args.anchor)
        if result is None:
            print(f"{seq:7s} {'-':>6s} (no association)")
            continue
        count, stats, drift = result
        line = (
            f"{seq:7s} {count:6d} {stats['rmse'] * 1000:9.3f} "
            f"{stats['max'] * 1000:8.3f} {stats['final'] * 1000:9.3f}"
        )
        if args.anchor > 0.0:
            line += f" {drift['rmse'] * 1000:10.3f}" if drift else f" {'-':>10s}"
        print(line)
        rmses.append(stats["rmse"])

    if rmses:
        mean = sum(rmses) / len(rmses)
        print("-" * len(header))
        print(f"mean ATE rmse over {len(rmses)} sequences: {mean * 1000:.3f} mm")


if __name__ == "__main__":
    main()
