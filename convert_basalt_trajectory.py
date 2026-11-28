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
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common import PROJECT_ROOT, die, resolve_path  # noqa: E402
from geometry import (  # noqa: E402
    mat4_mul,
    quat_from_matrix,
    se3_from_pq,
    se3_inverse,
)
from trajectory_io import read_pose_rows, write_tum_ms  # noqa: E402

# ---------------------------------------------------------------------------
# Configuration -- edit these constants if you do not use the CLI arguments
# ---------------------------------------------------------------------------
# Paths may be absolute or relative to the project root (the parent of the
# directory containing this script).

CURRENT_SEQ = "seq01" 
CSV_PATH = PROJECT_ROOT / "results" / CURRENT_SEQ / "trajectory.csv"
CALIB_PATH = PROJECT_ROOT / "euroc_data" / CURRENT_SEQ / "basalt_calib.json"

# Outputs are written next to the CSV:
#   trajectory.txt      GT-comparable left-camera trajectory
#   trajectory_raw.txt  raw Basalt IMU trajectory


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

    rows = read_pose_rows(csv_path, strict=True)
    t_i_c0 = read_t_i_c0(calib_path)
    cam_rows = camera_poses(rows, t_i_c0)

    write_tum_ms(cam_out, [(ts_ns / 1e6, p, q) for ts_ns, p, q in cam_rows])
    write_tum_ms(raw_out, [(ts_ns / 1e6, p, q) for ts_ns, p, q in rows])

    print(f"read {len(rows)} poses from {csv_path}")
    print(f"wrote camera trajectory: {cam_out}")
    print(f"wrote raw trajectory:    {raw_out}")


if __name__ == "__main__":
    main()
