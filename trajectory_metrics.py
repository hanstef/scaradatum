#!/usr/bin/env python3
"""Absolute trajectory error (ATE) for metric TUM trajectories.

The alignment is Umeyama **without scale** (Horn quaternions), matching the
challenge definition: both trajectories are metric, so fitting a scale would
hide the error we care about.

Only the Python standard library is required; the NumPy position/orientation
metrics used by the plots live in ``visualize_trajectory.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from common import die
from geometry import quat_to_matrix, transform_point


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
    errors = [math.dist(transform_point(r, t, est), gt) for _, est, gt in pairs]
    n = len(errors)
    return {
        "rmse": math.sqrt(sum(e * e for e in errors) / n),
        "mean": sum(errors) / n,
        "max": max(errors),
        "final": errors[-1],
    }


# ---------------------------------------------------------------------------
# Full evaluation
# ---------------------------------------------------------------------------
@dataclass
class Evaluation:
    matched: int
    stats: dict[str, float] | None
    drift_stats: dict[str, float] | None
    anchor_poses: int
    duration: float
    path_length: float


def evaluate_trajectory(
    estimate, truth, max_diff: float = 0.02, anchor: float = 0.0
) -> Evaluation:
    """Align and score one estimate, optionally refitting on the first seconds.

    ``stats`` is ``None`` when fewer than three poses associate, so the callers
    can keep their own wording (``eval_traj`` aborts, ``eval_all`` prints a
    placeholder row).
    """
    pairs = associate(estimate, truth, max_diff)
    duration = truth[-1][0] - truth[0][0] if truth else 0.0
    if len(pairs) < 3:
        return Evaluation(len(pairs), None, None, 0, duration, 0.0)

    est_pts = [est for _, est, _ in pairs]
    gt_pts = [gt for _, _, gt in pairs]
    r, t = align(est_pts, gt_pts)
    stats = error_stats(r, t, pairs)
    path_length = sum(
        math.dist(gt_pts[i], gt_pts[i + 1]) for i in range(len(gt_pts) - 1)
    )

    drift_stats = None
    anchor_poses = 0
    if anchor > 0.0:
        t0 = truth[0][0]
        head = [(est, gt) for ts, est, gt in pairs if ts - t0 <= anchor]
        anchor_poses = len(head)
        if len(head) >= 3:
            ra, ta = align([e for e, _ in head], [g for _, g in head])
            drift_stats = error_stats(ra, ta, pairs)

    return Evaluation(
        matched=len(pairs),
        stats=stats,
        drift_stats=drift_stats,
        anchor_poses=anchor_poses,
        duration=duration,
        path_length=path_length,
    )