#!/usr/bin/env python3
"""Fuse a Basalt VIO trajectory with an ORB-SLAM3 trajectory.

Both inputs are TUM files of the **IMU/body pose** in their own world frame
(Basalt ``trajectory_raw.txt``, ORB-SLAM3 ``f_*.txt``). Basalt is locally very
accurate but drifts; ORB-SLAM3 adds loop-closure/global consistency. The fusion
follows a complementary-filter idea:

    1. interpolate ORB-SLAM3 onto the Basalt timestamps,
    2. rigidly align ORB-SLAM3 onto Basalt (Horn/Umeyama, no scale),
    3. the residual ``E(t) = T_orb(t) * inv(T_basalt(t))`` is near identity;
       its high-frequency part is VIO noise, its low-frequency part is drift,
    4. low-pass filter ``E(t)`` and apply it to Basalt.

Result: Basalt keeps the local accuracy, ORB-SLAM3 imposes the global shape.

Run:
    python3 scaradatum/fuse_trajectories.py \
        --basalt results/seq01/trajectory_raw.txt \
        --orb outputs/orbslam3/seq01/f_seq01.txt \
        --out results/seq01/fused.txt \
        --calib basalt_data/seq01/basalt_calib.json --to-camera

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from convert_basalt_trajectory import (  # noqa: E402
    mat4_mul,
    quat_from_matrix,
    read_t_i_c0,
    se3_from_pq,
    se3_inverse,
)
from convert_to_euroc import quat_mul  # noqa: E402
from eval_traj import align, read_trajectory  # noqa: E402


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


# ---------------------------------------------------------------------------
# Pose helpers
# ---------------------------------------------------------------------------
def pose_matrix(p, q):
    return se3_from_pq(p, q)


def matrix_pose(m):
    p = [m[i][3] for i in range(3)]
    q = quat_from_matrix([[m[i][j] for j in range(3)] for i in range(3)])
    return p, q


def slerp(q0, q1, w: float):
    dot = sum(a * b for a, b in zip(q0, q1))
    if dot < 0.0:
        q1 = tuple(-v for v in q1)
        dot = -dot
    if dot > 0.9995:
        q = tuple(a + w * (b - a) for a, b in zip(q0, q1))
    else:
        theta = math.acos(max(-1.0, min(1.0, dot)))
        sin_theta = math.sin(theta)
        q = tuple(
            (math.sin((1.0 - w) * theta) * a + math.sin(w * theta) * b) / sin_theta
            for a, b in zip(q0, q1)
        )
    norm = math.sqrt(sum(v * v for v in q))
    return tuple(v / norm for v in q)


def interpolate(traj, t: float):
    """Interpolate (p, q) of a time-sorted trajectory at time t."""
    lo, hi = 0, len(traj) - 1
    if t <= traj[0][0]:
        return traj[0][1], traj[0][2]
    if t >= traj[hi][0]:
        return traj[hi][1], traj[hi][2]
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if traj[mid][0] <= t:
            lo = mid
        else:
            hi = mid
    t0, p0, q0 = traj[lo]
    t1, p1, q1 = traj[hi]
    w = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
    p = [p0[k] + w * (p1[k] - p0[k]) for k in range(3)]
    return p, slerp(q0, q1, w)


def rotation_angle(q):
    w = max(-1.0, min(1.0, abs(q[3])))
    return 2.0 * math.acos(w)


def scaled_correction(p, q, blend: float):
    """Interpolate between identity and the correction by ``blend``."""
    if blend >= 1.0:
        return p, q
    q_id = (0.0, 0.0, 0.0, 1.0)
    return [blend * v for v in p], slerp(q_id, q, blend)


def smooth_corrections(samples, window: float):
    """Moving-average a list of (t, p, q) SE(3) corrections."""
    out = []
    n = len(samples)
    j0 = 0
    for i, (t, _, _) in enumerate(samples):
        while samples[j0][0] < t - window / 2.0:
            j0 += 1
        j1 = i
        while j1 + 1 < n and samples[j1 + 1][0] <= t + window / 2.0:
            j1 += 1
        window_samples = samples[j0 : j1 + 1]
        count = float(len(window_samples))
        p = [
            sum(s[1][k] for s in window_samples) / count for k in range(3)
        ]
        # Quaternion averaging: hemisphere-align against the first sample, then
        # normalise the arithmetic mean (adequate for small, near-identity
        # corrections).
        ref = window_samples[0][2]
        q_sum = [0.0, 0.0, 0.0, 0.0]
        for s in window_samples:
            sign = 1.0 if sum(a * b for a, b in zip(ref, s[2])) >= 0.0 else -1.0
            for k in range(4):
                q_sum[k] += sign * s[2][k]
        norm = math.sqrt(sum(v * v for v in q_sum))
        q = tuple(v / norm for v in q_sum) if norm > 1e-12 else ref
        out.append((t, p, q))
    return out


# ---------------------------------------------------------------------------
# Fusion driver
# ---------------------------------------------------------------------------
def fuse(basalt, orb, window: float, blend: float, mode: str = "average", weight: float = 0.5):
    t_start = max(basalt[0][0], orb[0][0])
    t_end = min(basalt[-1][0], orb[-1][0])
    bas = [row for row in basalt if t_start - 1e-9 <= row[0] <= t_end + 1e-9]
    if len(bas) < 10:
        die("overlap between Basalt and ORB-SLAM3 is too short")

    orb_at = [(t,) + interpolate(orb, t) for t, _, _ in bas]

    # Rigidly align the ORB-SLAM3 positions onto Basalt (no scale: both metric).
    r, tvec = align([p for _, p, _ in orb_at], [row[1] for row in bas])
    r_quat = quat_from_matrix(r)

    aligned = []
    for (t, p_orb, q_orb) in orb_at:
        p_aligned = [
            sum(r[i][j] * p_orb[j] for j in range(3)) + tvec[i] for i in range(3)
        ]
        aligned.append((t, p_aligned, quat_mul(r_quat, q_orb)))

    if mode == "average":
        # Per-sample variance-weighted average in the tangent space. Cheap and
        # safe when neither trajectory has loop closures: it reduces noise but
        # cannot remove a systematic drift.
        fused = []
        for (t, p_a, q_a), (_, p_b, q_b) in zip(aligned, bas):
            p = [(1.0 - weight) * p_b[k] + weight * p_a[k] for k in range(3)]
            fused.append((t, p, slerp(q_b, q_a, weight)))
        return fused, []

    if mode != "smooth":
        die(f"unknown fusion mode: {mode}")

    corrections = []
    for (t, p_a, q_a), (_, p_bas, q_bas) in zip(aligned, bas):
        t_orb = pose_matrix(p_a, q_a)
        t_bas = pose_matrix(p_bas, q_bas)
        e = mat4_mul(t_orb, se3_inverse(t_bas))
        p_e, q_e = matrix_pose(e)
        corrections.append((t, p_e, q_e))

    smoothed = smooth_corrections(corrections, window)

    fused = []
    for (t, p_e, q_e), (_, p_bas, q_bas) in zip(smoothed, bas):
        p_e, q_e = scaled_correction(p_e, q_e, blend)
        t_fused = mat4_mul(pose_matrix(p_e, q_e), pose_matrix(p_bas, q_bas))
        fused.append((t,) + matrix_pose(t_fused))
    return fused, corrections


def to_camera_poses(rows, t_i_c0):
    """Express IMU poses as left-camera poses in the first-camera frame."""
    out = []
    anchor = None
    anchor_inv = None
    for t, p, q in rows:
        t_w_c = mat4_mul(pose_matrix(p, q), t_i_c0)
        if anchor is None:
            anchor = t_w_c
            anchor_inv = se3_inverse(t_w_c)
        out.append((t,) + matrix_pose(mat4_mul(anchor_inv, t_w_c)))
    return out


def write_tum(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for t, p, q in rows:
            if q[3] < 0.0:
                q = tuple(-v for v in q)
            handle.write(
                f"{t * 1000.0:.3f} "
                f"{p[0]:.7f} {p[1]:.7f} {p[2]:.7f} "
                f"{q[0]:.7f} {q[1]:.7f} {q[2]:.7f} {q[3]:.7f}\n"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--basalt", required=True, help="Basalt raw IMU TUM file")
    parser.add_argument("--orb", required=True, help="ORB-SLAM3 f_*.txt")
    parser.add_argument("--out", required=True, help="fused output TUM file")
    parser.add_argument(
        "--mode", choices=("average", "smooth"), default="average",
        help="average = variance-weighted mean, smooth = apply low-pass drift "
             "correction (use when ORB-SLAM3 has loop closures)",
    )
    parser.add_argument(
        "--weight", type=float, default=0.5,
        help="ORB-SLAM3 weight in average mode (default 0.5)",
    )
    parser.add_argument(
        "--window", type=float, default=1.0,
        help="low-pass window in seconds for the drift correction (default 1.0)",
    )
    parser.add_argument(
        "--blend", type=float, default=1.0,
        help="0 = pure Basalt, 1 = full ORB-SLAM3 correction (default 1.0)",
    )
    parser.add_argument(
        "--calib", default=None,
        help="Basalt calibration JSON (needed with --to-camera)",
    )
    parser.add_argument(
        "--to-camera", action="store_true",
        help="also write left-camera poses in the first-camera frame",
    )
    args = parser.parse_args()

    basalt = read_trajectory(Path(args.basalt).expanduser())
    orb = read_trajectory(Path(args.orb).expanduser())
    fused, corrections = fuse(
        basalt, orb, args.window, args.blend, args.mode, args.weight
    )

    print(f"basalt:  {len(basalt)} poses")
    print(f"orb:     {len(orb)} poses")
    print(
        f"fused:   {len(fused)} poses (mode {args.mode}, window {args.window:g} s, "
        f"blend {args.blend:g}, weight {args.weight:g})"
    )
    if corrections:
        drift = [math.sqrt(sum(v * v for v in p)) for _, p, _ in corrections]
        angles = [math.degrees(rotation_angle(q)) for _, _, q in corrections]
        print(
            f"correction before filtering: translation mean "
            f"{sum(drift) / len(drift) * 1000:.2f} mm, max {max(drift) * 1000:.2f} mm; "
            f"rotation mean {sum(angles) / len(angles):.3f} deg"
        )

    out = Path(args.out).expanduser()
    write_tum(out, fused)
    print(f"wrote {out}")

    if args.to_camera:
        if not args.calib:
            die("--to-camera needs --calib")
        t_i_c0 = read_t_i_c0(Path(args.calib).expanduser())
        cam_out = out.with_name(out.stem + "_cam.txt")
        write_tum(cam_out, to_camera_poses(fused, t_i_c0))
        print(f"wrote {cam_out}")


if __name__ == "__main__":
    main()

