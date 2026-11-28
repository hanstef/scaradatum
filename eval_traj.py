#!/usr/bin/env python3
"""Evaluate a TUM trajectory against ground truth with a rigid SE(3) alignment.

The estimate is a TUM file (``timestamp tx ty tz qx qy qz qw``). The ground
truth may be either the ZED TUM export (left-camera poses) or a EuRoC
``state_groundtruth_estimate0/data.csv``; the format is detected from the file
and timestamp units (s, ms, ns) from the values.

Both trajectories are metric, so the alignment is Umeyama **without scale**
(Horn quaternions). Reported figures:

    rmse      absolute trajectory error after aligning on the whole sequence
    max       worst aligned error
    final     aligned error at the last pose
    drift     error after aligning on the first --anchor seconds only

Run:
    python3 scaradatum/eval_traj.py estimate.txt ground_truth.txt
    python3 scaradatum/eval_traj.py estimate.txt ground_truth.txt --anchor 2

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common import die  # noqa: E402
from trajectory_io import read_poses  # noqa: E402
from trajectory_metrics import evaluate_trajectory  # noqa: E402


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("estimate", help="TUM trajectory to evaluate")
    parser.add_argument("truth", help="ground truth (TUM or EuRoC CSV)")
    parser.add_argument(
        "--max-diff", type=float, default=0.02,
        help="max association gap in seconds (default 0.02)",
    )
    parser.add_argument(
        "--anchor", type=float, default=0.0,
        help="also report the error after aligning on the first N seconds",
    )
    args = parser.parse_args()

    estimate = read_poses(Path(args.estimate).expanduser())
    truth = read_poses(Path(args.truth).expanduser())

    result = evaluate_trajectory(estimate, truth, args.max_diff, args.anchor)
    if result.stats is None:
        die(f"only {result.matched} associated poses; check timestamps/units")
    stats = result.stats

    print(f"estimate: {args.estimate}")
    print(f"truth:    {args.truth}")
    print(
        f"matched:  {result.matched} poses over {result.duration:.2f} s, "
        f"GT path {result.path_length:.3f} m"
    )
    print(f"ATE rmse: {stats['rmse'] * 1000:.3f} mm")
    print(f"ATE mean: {stats['mean'] * 1000:.3f} mm")
    print(f"ATE max:  {stats['max'] * 1000:.3f} mm")
    print(f"ATE last: {stats['final'] * 1000:.3f} mm")

    if args.anchor > 0.0:
        if result.drift_stats is None:
            die("--anchor too small: fewer than 3 poses in the anchor window")
        anchored = result.drift_stats
        print(f"anchor:   first {args.anchor:g} s ({result.anchor_poses} poses)")
        print(f"  drift rmse: {anchored['rmse'] * 1000:.3f} mm")
        print(f"  drift last: {anchored['final'] * 1000:.3f} mm")


if __name__ == "__main__":
    main()


