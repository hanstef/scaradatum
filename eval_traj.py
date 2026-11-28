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
import math
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from convert_to_euroc import quat_to_matrix  # noqa: E402


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


# ---------------------------------------------------------------------------
# Trajectory readers
# ---------------------------------------------------------------------------
def _timestamp_scale(timestamps) -> float:
    """Infer the timestamp unit (s, ms, ns) from the median sample spacing.

    Absolute magnitudes are unreliable because these recordings use device
    uptime (a few hundred seconds), not Unix time.
    """
    deltas = sorted(
        timestamps[i + 1] - timestamps[i]
        for i in range(len(timestamps) - 1)
        if timestamps[i + 1] > timestamps[i]
    )
    if not deltas:
        die("timestamps are not increasing")
    median_dt = deltas[len(deltas) // 2]
    if median_dt > 1e6:    # nanoseconds (~33 ms frame spacing -> 3.3e7)
        return 1e-9
    if median_dt > 1.0:    # milliseconds (33 ms -> 33)
        return 1e-3
    return 1.0             # seconds (0.033)


def read_trajectory(path: Path):
    """Return a sorted list of (t_seconds, [x, y, z], (qx, qy, qz, qw))."""
    if not path.is_file():
        die(f"no such file: {path}")

    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not lines:
        die(f"no poses in {path}")

    rows = []
    if lines[0].count(",") >= 7:  # EuRoC CSV: ts, p, qw, qx, qy, qz, ...
        for line in lines:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 8:
                continue
            qw, qx, qy, qz = (float(v) for v in parts[4:8])
            rows.append((float(parts[0]), [float(v) for v in parts[1:4]],
                         (qx, qy, qz, qw)))
    else:  # TUM: ts, p, qx, qy, qz, qw
        for line in lines:
            parts = line.split()
            if len(parts) < 8:
                continue
            rows.append((float(parts[0]), [float(v) for v in parts[1:4]],
                         (float(parts[4]), float(parts[5]),
                          float(parts[6]), float(parts[7]))))

    if not rows:
        die(f"no parsable poses in {path}")
    rows.sort(key=lambda row: row[0])
    scale = _timestamp_scale([row[0] for row in rows])
    rows = [(t * scale, p, q) for t, p, q in rows]
    return rows


# ---------------------------------------------------------------------------
# Symmetric eigen-decomposition (cyclic Jacobi) and Horn alignment
# ---------------------------------------------------------------------------
def jacobi_eigen(matrix, tol: float = 1e-15, max_sweeps: int = 100):
    """Eigen-decomposition of a symmetric matrix; returns (values, vectors)."""
    n = len(matrix)
    a = [row[:] for row in matrix]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]

    for _ in range(max_sweeps):
        off = sum(
            a[i][j] * a[i][j] for i in range(n) for j in range(n) if i != j
        )
        if off < tol:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = a[p][q]
                if abs(apq) < 1e-18:
                    continue
                theta = (a[q][q] - a[p][p]) / (2.0 * apq)
                t = math.copysign(1.0, theta) / (
                    abs(theta) + math.sqrt(theta * theta + 1.0)
                )
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c
                for k in range(n):
                    akp, akq = a[k][p], a[k][q]
                    a[k][p] = c * akp - s * akq
                    a[k][q] = s * akp + c * akq
                for k in range(n):
                    apk, aqk = a[p][k], a[q][k]
                    a[p][k] = c * apk - s * aqk
                    a[q][k] = s * apk + c * aqk
                for k in range(n):
                    vkp, vkq = v[k][p], v[k][q]
                    v[k][p] = c * vkp - s * vkq
                    v[k][q] = s * vkp + c * vkq

    values = [a[i][i] for i in range(n)]
    vectors = [
        [v[i][j] for i in range(n)] for j in range(n)
    ]  # eigenvectors as rows
    return values, vectors


def horn_rotation(source, target):
    """Rotation R that best maps the centred source points onto the targets."""
    m = [[0.0] * 3 for _ in range(3)]
    for (px, py, pz), (qx, qy, qz) in zip(source, target):
        m[0][0] += px * qx
        m[0][1] += px * qy
        m[0][2] += px * qz
        m[1][0] += py * qx
        m[1][1] += py * qy
        m[1][2] += py * qz
        m[2][0] += pz * qx
        m[2][1] += pz * qy
        m[2][2] += pz * qz

    n_matrix = [
        [m[0][0] + m[1][1] + m[2][2], m[1][2] - m[2][1],
         m[2][0] - m[0][2], m[0][1] - m[1][0]],
        [m[1][2] - m[2][1], m[0][0] - m[1][1] - m[2][2],
         m[0][1] + m[1][0], m[2][0] + m[0][2]],
        [m[2][0] - m[0][2], m[0][1] + m[1][0],
         -m[0][0] + m[1][1] - m[2][2], m[1][2] + m[2][1]],
        [m[0][1] - m[1][0], m[2][0] + m[0][2],
         m[1][2] + m[2][1], -m[0][0] - m[1][1] + m[2][2]],
    ]
    values, vectors = jacobi_eigen(n_matrix)
    best = max(range(4), key=lambda i: values[i])
    qw, qx, qy, qz = vectors[best]
    norm = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz)
    if norm < 1e-12:
        die("degenerate alignment (zero rotation)")
    return quat_to_matrix((qx / norm, qy / norm, qz / norm, qw / norm))


def centroid(points):
    n = float(len(points))
    return [sum(p[k] for p in points) / n for k in range(3)]


def align(source, target):
    """Return (R, t) minimising ||target - (R * source + t)||."""
    mu_s, mu_t = centroid(source), centroid(target)
    src0 = [[p[k] - mu_s[k] for k in range(3)] for p in source]
    tgt0 = [[p[k] - mu_t[k] for k in range(3)] for p in target]
    r = horn_rotation(src0, tgt0)
    t = [mu_t[k] - sum(r[k][j] * mu_s[j] for j in range(3)) for k in range(3)]
    return r, t


def apply(r, t, p):
    return [sum(r[i][j] * p[j] for j in range(3)) + t[i] for i in range(3)]


# ---------------------------------------------------------------------------
# Association and metrics
# ---------------------------------------------------------------------------
def associate(estimate, truth, max_diff: float):
    """Match ground-truth samples to their nearest estimate in time."""
    est_t = [row[0] for row in estimate]
    matched = []
    j = 0
    for gt_t, gt_p, _ in truth:
        while (
            j + 1 < len(estimate)
            and abs(estimate[j + 1][0] - gt_t) <= abs(estimate[j][0] - gt_t)
        ):
            j += 1
        if abs(est_t[j] - gt_t) <= max_diff:
            matched.append((gt_t, estimate[j][1], gt_p))
    return matched


def error_stats(r, t, pairs):
    errors = [math.dist(apply(r, t, est), gt) for _, est, gt in pairs]
    n = len(errors)
    return {
        "rmse": math.sqrt(sum(e * e for e in errors) / n),
        "mean": sum(errors) / n,
        "max": max(errors),
        "final": errors[-1],
    }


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

    estimate = read_trajectory(Path(args.estimate).expanduser())
    truth = read_trajectory(Path(args.truth).expanduser())

    pairs = associate(estimate, truth, args.max_diff)
    if len(pairs) < 3:
        die(f"only {len(pairs)} associated poses; check timestamps/units")

    est_pts = [est for _, est, _ in pairs]
    gt_pts = [gt for _, _, gt in pairs]
    r, t = align(est_pts, gt_pts)
    stats = error_stats(r, t, pairs)

    duration = truth[-1][0] - truth[0][0]
    path_len = sum(
        math.dist(gt_pts[i], gt_pts[i + 1]) for i in range(len(gt_pts) - 1)
    )
    print(f"estimate: {args.estimate}")
    print(f"truth:    {args.truth}")
    print(
        f"matched:  {len(pairs)} poses over {duration:.2f} s, "
        f"GT path {path_len:.3f} m"
    )
    print(f"ATE rmse: {stats['rmse'] * 1000:.3f} mm")
    print(f"ATE mean: {stats['mean'] * 1000:.3f} mm")
    print(f"ATE max:  {stats['max'] * 1000:.3f} mm")
    print(f"ATE last: {stats['final'] * 1000:.3f} mm")

    if args.anchor > 0.0:
        t0 = truth[0][0]
        head = [(est, gt) for ts, est, gt in pairs if ts - t0 <= args.anchor]
        if len(head) < 3:
            die("--anchor too small: fewer than 3 poses in the anchor window")
        ra, ta = align([e for e, _ in head], [g for _, g in head])
        anchored = error_stats(ra, ta, pairs)
        print(f"anchor:   first {args.anchor:g} s ({len(head)} poses)")
        print(f"  drift rmse: {anchored['rmse'] * 1000:.3f} mm")
        print(f"  drift last: {anchored['final'] * 1000:.3f} mm")


if __name__ == "__main__":
    main()


