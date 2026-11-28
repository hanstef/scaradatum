#!/usr/bin/env python3
"""Readers and writers for the ZED, EuRoC and TUM file formats.

The readers return plain Python values so the same helpers work in the
standard-library-only scripts.  Pose quaternions are always returned in TUM
order ``(qx, qy, qz, qw)`` regardless of the input column order.

Only the Python standard library is required.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

from common import die
from geometry import matrix_from_rowmajor, se3_from_rt

UNIT_SCALES = {"s": 1.0, "ms": 1e-3, "ns": 1e-9}

EUROC_IMU_HEADER = (
    "#timestamp [ns],w_RS_S_x [rad s^-1],w_RS_S_y [rad s^-1],"
    "w_RS_S_z [rad s^-1],a_RS_S_x [m s^-2],a_RS_S_y [m s^-2],"
    "a_RS_S_z [m s^-2]\n"
)


def is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------
def read_timestamps_ms(path: Path) -> list[float]:
    """Read the first column of a timestamp CSV (header tolerated), in ms."""
    path = Path(path)
    if not path.is_file():
        die(f"timestamps file not found: {path}")
    values: list[float] = []
    with path.open(newline="") as handle:
        for row in csv.reader(handle):
            if not row:
                continue
            first = row[0].strip()
            if not is_number(first):
                continue
            values.append(float(first))
    if len(values) < 2:
        die(f"{path}: expected at least two timestamps")
    if any(values[i + 1] <= values[i] for i in range(len(values) - 1)):
        die(f"{path}: timestamps must be strictly increasing")
    return values


def read_timestamps_ns(path: Path) -> list[int]:
    """Read timestamp_ms values and return integer nanoseconds."""
    return [int(round(value * 1_000_000)) for value in read_timestamps_ms(path)]


def read_imu_csv(
    path: Path, *, gyro_in_degrees: bool = False
) -> list[tuple[int, float, float, float, float, float, float]]:
    """Read imu.csv and return (t_ns, ax, ay, az, gx, gy, gz) in rad/s."""
    path = Path(path)
    if not path.is_file():
        die(f"IMU file not found: {path}")
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7 or not is_number(parts[0]):
            continue  # header
        try:
            ts_ns = int(round(float(parts[0]) * 1_000_000))
            ax, ay, az = (float(v) for v in parts[1:4])
            gx, gy, gz = (float(v) for v in parts[4:7])
        except ValueError as exc:
            die(f"{path}:{line_no}: cannot parse numbers: {exc}")
        if gyro_in_degrees:
            gx, gy, gz = math.radians(gx), math.radians(gy), math.radians(gz)
        rows.append((ts_ns, ax, ay, az, gx, gy, gz))
    if not rows:
        die(f"no IMU samples found in {path}")
    return rows


def read_pose_rows(path: Path, *, strict: bool = False):
    """Read pose rows, keeping the timestamps in their file units.

    Returns ``[(timestamp, [x, y, z], (qx, qy, qz, qw))]`` in file order.
    A comma-separated EuRoC file (``ts, p, qw, qx, qy, qz, ...``) is detected
    from its first data row; anything else is read as TUM
    (``ts x y z qx qy qz qw``).  With ``strict`` the row must have exactly
    eight columns and parse errors abort with the line number.
    """
    path = Path(path)
    if not path.is_file():
        die(f"no such file: {path}")

    entries = [
        (line_no, line.strip())
        for line_no, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), 1
        )
        if line.strip() and not line.strip().startswith("#")
    ]
    if not entries:
        die(f"no poses in {path}")

    euroc = entries[0][1].count(",") >= 7
    rows = []
    for line_no, line in entries:
        parts = [p.strip() for p in line.split(",")] if euroc else line.split()
        if len(parts) < 8:
            if strict:
                die(f"{path}:{line_no}: expected 8 columns, got {len(parts)}")
            continue
        if strict and len(parts) != 8:
            die(f"{path}:{line_no}: expected 8 columns, got {len(parts)}")
        try:
            timestamp = float(parts[0])
            position = [float(v) for v in parts[1:4]]
            if euroc:  # ts, p, qw, qx, qy, qz, ...
                qw, qx, qy, qz = (float(v) for v in parts[4:8])
                orientation = (qx, qy, qz, qw)
            else:  # TUM: ts, p, qx, qy, qz, qw
                orientation = tuple(float(v) for v in parts[4:8])
        except ValueError as exc:
            die(f"{path}:{line_no}: cannot parse numbers: {exc}")
        rows.append((timestamp, position, orientation))
    return rows


def infer_timestamp_scale(timestamps) -> float:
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


def read_poses(path: Path, *, unit: str = "auto"):
    """Return a time-sorted list of ``(t_seconds, [x, y, z], quaternion)``."""
    rows = read_pose_rows(path)
    if not rows:
        die(f"no parsable poses in {path}")
    rows.sort(key=lambda row: row[0])
    if unit == "auto":
        scale = infer_timestamp_scale([row[0] for row in rows])
    elif unit in UNIT_SCALES:
        scale = UNIT_SCALES[unit]
    else:
        die(f"unsupported timestamp unit: {unit}")
    return [(timestamp * scale, position, quaternion)
            for timestamp, position, quaternion in rows]


def read_zed_stereo_transform(calib: dict):
    """Return T_c0_c1 (right camera in the left-camera frame) as a 4x4 matrix."""
    stereo = calib.get("stereo_transform")
    if stereo is not None:
        rotation = matrix_from_rowmajor(
            stereo["rotation_matrix_3x3_rowmajor"], 3, 3
        )
        translation = [float(v) for v in stereo["translation_m"]]
    else:
        rotation = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        translation = [float(calib.get("baseline_m", 0.0)), 0.0, 0.0]
    return se3_from_rt(rotation, translation)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def write_tum_ms(path: Path, rows, *, flip_quaternion: bool = False) -> None:
    """Write ``(t_ms, p, q)`` rows as TUM.

    ``flip_quaternion`` keeps ``qw`` in the positive hemisphere, which the
    deliverable export requires. The Basalt converter already normalizes the
    camera poses and leaves the raw IMU poses unchanged, so it passes ``False``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for t_ms, p, q in rows:
            if flip_quaternion and q[3] < 0.0:
                q = tuple(-v for v in q)
            handle.write(
                f"{t_ms:.3f} "
                f"{p[0]:.7f} {p[1]:.7f} {p[2]:.7f} "
                f"{q[0]:.7f} {q[1]:.7f} {q[2]:.7f} {q[3]:.7f}\n"
            )


def write_euroc_imu_csv(path: Path, rows) -> None:
    """Write ``(t_ns, ax, ay, az, gx, gy, gz)`` rows with gyro values in rad/s."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        handle.write(EUROC_IMU_HEADER)
        for t_ns, ax, ay, az, gx, gy, gz in rows:
            handle.write(
                f"{t_ns},{gx:.9f},{gy:.9f},{gz:.9f},"
                f"{ax:.9f},{ay:.9f},{az:.9f}\n"
            )