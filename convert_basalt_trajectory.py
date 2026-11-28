#!/usr/bin/env python3
"""Convert Basalt's Euroc-format trajectory CSV to TUM-like text files.

Basalt writes ``trajectory.csv`` with the IMU pose ``T_W_I``:

    #timestamp [ns],p_RS_R_x [m],p_RS_R_y [m],p_RS_R_z [m],
    #q_RS_w [],q_RS_x [],q_RS_y [],q_RS_z []

This script writes two files next to the CSV:

    trajectory.txt      left-camera pose in the first-camera frame, directly
                        comparable to the ZED ground-truth ``trajectory.txt``
    trajectory_raw.txt  raw Basalt IMU pose, values unchanged apart from the
                        timestamp unit and the quaternion order

Both use the TUM layout::

    timestamp_ms tx ty tz qx qy qz qw

The camera pose is obtained with::

    T_W_C  = T_W_I * T_i_c0
    T_C0_C = inv(T_W_C0) * T_W_C

where ``T_i_c0`` (camera -> IMU) is read from ``basalt_calib.json``
(``value0`` -> ``T_imu_cam`` -> first entry).

Run::

    python3 scaradatum/convert_basalt_trajectory.py
    python3 scaradatum/convert_basalt_trajectory.py path/to/trajectory.csv \
        --calib path/to/basalt_calib.json

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration -- edit these constants if you do not use the CLI arguments
# ---------------------------------------------------------------------------
# Paths may be absolute or relative to the project root (the parent of the
# directory containing this script).

CURRENT_SEQ = "seq01" 
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = PROJECT_ROOT / "results" / CURRENT_SEQ / "trajectory.csv"
CALIB_PATH = PROJECT_ROOT / "basalt_data" / CURRENT_SEQ / "basalt_calib.json"

# Outputs are written next to the CSV:
#   trajectory.txt      GT-comparable left-camera trajectory
#   trajectory_raw.txt  raw Basalt IMU trajectory


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def resolve_path(path: Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


# ---------------------------------------------------------------------------
# Rigid-body / quaternion helpers
# ---------------------------------------------------------------------------
def mat4_mul(a, b):
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
        for i in range(4)
    ]


def se3_from_rt(r, t):
    return [
        [r[0][0], r[0][1], r[0][2], t[0]],
        [r[1][0], r[1][1], r[1][2], t[1]],
        [r[2][0], r[2][1], r[2][2], t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


def se3_from_pq(p, q):
    """(translation, (qx, qy, qz, qw)) -> 4x4 matrix."""
    return se3_from_rt(quat_to_matrix(q), p)


def se3_inverse(t):
    r = [[t[i][j] for j in range(3)] for i in range(3)]
    p = [t[i][3] for i in range(3)]
    rt = [[r[j][i] for j in range(3)] for i in range(3)]
    pt = [-sum(rt[i][j] * p[j] for j in range(3)) for i in range(3)]
    return se3_from_rt(rt, pt)


def quat_to_matrix(q):
    """(qx, qy, qz, qw) -> rotation matrix."""
    qx, qy, qz, qw = q
    n = qx * qx + qy * qy + qz * qz + qw * qw
    if n < 1e-15:
        return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    s = 2.0 / n
    xx, yy, zz = qx * qx * s, qy * qy * s, qz * qz * s
    xy, xz, yz = qx * qy * s, qx * qz * s, qy * qz * s
    wx, wy, wz = qw * qx * s, qw * qy * s, qw * qz * s
    return [
        [1.0 - yy - zz, xy - wz, xz + wy],
        [xy + wz, 1.0 - xx - zz, yz - wx],
        [xz - wy, yz + wx, 1.0 - xx - yy],
    ]


def quat_from_matrix(r):
    """Rotation matrix -> (qx, qy, qz, qw), normalized."""
    trace = r[0][0] + r[1][1] + r[2][2]
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * s
        qx = (r[2][1] - r[1][2]) / s
        qy = (r[0][2] - r[2][0]) / s
        qz = (r[1][0] - r[0][1]) / s
    else:
        i = max(range(3), key=lambda k: r[k][k])
        if i == 0:
            s = math.sqrt(1.0 + r[0][0] - r[1][1] - r[2][2]) * 2.0
            qw = (r[2][1] - r[1][2]) / s
            qx = 0.25 * s
            qy = (r[0][1] + r[1][0]) / s
            qz = (r[0][2] + r[2][0]) / s
        elif i == 1:
            s = math.sqrt(1.0 + r[1][1] - r[0][0] - r[2][2]) * 2.0
            qw = (r[0][2] - r[2][0]) / s
            qx = (r[0][1] + r[1][0]) / s
            qy = 0.25 * s
            qz = (r[1][2] + r[2][1]) / s
        else:
            s = math.sqrt(1.0 + r[2][2] - r[0][0] - r[1][1]) * 2.0
            qw = (r[1][0] - r[0][1]) / s
            qx = (r[0][2] + r[2][0]) / s
            qy = (r[1][2] + r[2][1]) / s
            qz = 0.25 * s
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    return (qx / n, qy / n, qz / n, qw / n)


# ---------------------------------------------------------------------------
# Input / output
# ---------------------------------------------------------------------------
def read_t_i_c0(path: Path):
    """Read T_i_c0 (camera -> IMU) from Basalt's calibration JSON."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        die(f"calibration file not found: {path}")
    except json.JSONDecodeError as exc:
        die(f"cannot parse {path}: {exc}")

    try:
        t = data["value0"]["T_imu_cam"][0]
        p = [float(t["px"]), float(t["py"]), float(t["pz"])]
        q = [float(t["qx"]), float(t["qy"]), float(t["qz"]), float(t["qw"])]
    except (KeyError, IndexError, TypeError) as exc:
        die(f"unexpected calibration layout in {path}: {exc}")

    return se3_from_pq(p, q)


def read_basalt_csv(path: Path):
    """Read Basalt's trajectory.csv into (timestamp_ns, p, q) tuples."""
    try:
        handle = path.open("r", encoding="utf-8", newline="")
    except FileNotFoundError:
        die(f"trajectory CSV not found: {path}")

    rows = []
    with handle:
        for line_no, row in enumerate(csv.reader(handle), 1):
            if not row or all(not cell.strip() for cell in row):
                continue
            if row[0].lstrip().startswith("#"):
                continue
            if len(row) != 8:
                die(f"{path}:{line_no}: expected 8 columns, got {len(row)}")
            try:
                ts_ns = int(row[0])
                px, py, pz = (float(v) for v in row[1:4])
                qw, qx, qy, qz = (float(v) for v in row[4:8])
            except ValueError as exc:
                die(f"{path}:{line_no}: cannot parse numbers: {exc}")
            rows.append((ts_ns, [px, py, pz], [qx, qy, qz, qw]))

    if not rows:
        die(f"no poses found in {path}")
    return rows


def camera_poses(rows, t_i_c0):
    """Express the IMU poses as left-camera poses in the first-camera frame."""
    out = []
    t_w_c0 = None
    t_c0_w0 = None
    for ts_ns, p, q in rows:
        t_w_i = se3_from_pq(p, q)
        t_w_c = mat4_mul(t_w_i, t_i_c0)
        if t_w_c0 is None:
            t_w_c0 = t_w_c
            t_c0_w0 = se3_inverse(t_w_c0)
        t_c0_c = mat4_mul(t_c0_w0, t_w_c)
        p_c = [t_c0_c[i][3] for i in range(3)]
        q_c = quat_from_matrix(
            [[t_c0_c[i][j] for j in range(3)] for i in range(3)]
        )
        if q_c[3] < 0.0:  # keep quaternions in the qw >= 0 hemisphere
            q_c = tuple(-v for v in q_c)
        out.append((ts_ns, p_c, q_c))
    return out


def format_pose(ts_ns, p, q):
    qx, qy, qz, qw = q
    return (
        f"{ts_ns / 1e6:.3f} "
        f"{p[0]:.7f} {p[1]:.7f} {p[2]:.7f} "
        f"{qx:.7f} {qy:.7f} {qz:.7f} {qw:.7f}"
    )


def write_tum(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for ts_ns, p, q in rows:
            handle.write(format_pose(ts_ns, p, q) + "\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args():
    parser = argparse.ArgumentParser(
        description="Convert Basalt's trajectory.csv to TUM-like text files."
    )
    parser.add_argument(
        "csv",
        nargs="?",
        default=str(CSV_PATH),
        help=f"Basalt trajectory CSV (default: {CSV_PATH})",
    )
    parser.add_argument(
        "--calib",
        default=str(CALIB_PATH),
        help=f"Basalt calibration JSON (default: {CALIB_PATH})",
    )
    parser.add_argument(
        "--cam-out",
        default=None,
        help="camera trajectory output (default: <csv stem>.txt)",
    )
    parser.add_argument(
        "--raw-out",
        default=None,
        help="raw IMU trajectory output (default: <csv stem>_raw.txt)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    csv_path = resolve_path(args.csv)
    calib_path = resolve_path(args.calib)
    cam_out = (
        resolve_path(args.cam_out)
        if args.cam_out
        else csv_path.with_suffix(".txt")
    )
    raw_out = (
        resolve_path(args.raw_out)
        if args.raw_out
        else csv_path.with_name(csv_path.stem + "_raw.txt")
    )

    rows = read_basalt_csv(csv_path)
    t_i_c0 = read_t_i_c0(calib_path)
    cam_rows = camera_poses(rows, t_i_c0)

    write_tum(cam_out, cam_rows)
    write_tum(raw_out, rows)

    print(f"read {len(rows)} poses from {csv_path}")
    print(f"wrote camera trajectory: {cam_out}")
    print(f"wrote raw trajectory:    {raw_out}")


if __name__ == "__main__":
    main()
