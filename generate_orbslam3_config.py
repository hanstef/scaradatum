#!/usr/bin/env python3
"""Generate ORB-SLAM3 stereo-inertial settings from a ZED sequence.

The EuRoC layout produced by ``convert_to_euroc.py`` is reused unchanged:

    euroc_data/<seq>/mav0/cam0/data/<ts_ns>.png
    euroc_data/<seq>/mav0/cam1/data/<ts_ns>.png
    euroc_data/<seq>/mav0/imu0/data.csv

This script writes, next to it:

    orbslam3_data/<seq>/ZEDX.yaml   settings for stereo_inertial_euroc
    orbslam3_data/<seq>/times.txt   one timestamp [ns] per line (no header,
                                    required: ORB-SLAM3 uses the raw line as
                                    the image file name)

With ``--uniform-imu`` an alternative EuRoC tree is created whose IMU stream is
resampled to a uniform grid (default 200 Hz), which removes the 10-30 ms gaps
present in the raw ZED recordings:

    orbslam3_data/<seq>/mav0/cam0  -> symlink to euroc_data/.../cam0
    orbslam3_data/<seq>/mav0/cam1  -> symlink to euroc_data/.../cam1
    orbslam3_data/<seq>/mav0/imu0/data.csv   resampled IMU (rad/s, m/s^2)

Run:
    python3 scaradatum/generate_orbslam3_config.py --all
    python3 scaradatum/generate_orbslam3_config.py seq01 seq02 --uniform-imu

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from convert_to_euroc import matrix_from_rowmajor, se3_inverse  # noqa: E402

SEQ_ROOT = PROJECT_ROOT / "dataset_extracted"
EUROC_ROOT = PROJECT_ROOT / "euroc_data"
OUT_ROOT = PROJECT_ROOT / "orbslam3_data"

# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------
# ORB-SLAM3 interprets Stereo.ThDepth in units of the stereo baseline.
STD_TH_DEPTH = 40.0
STD_N_FEATURES = 2000
UNIFORM_IMU_HZ = 200.0

# EuRoC defaults; a reasonable starting point for a MEMS IMU.
IMU_NOISE_GYRO = 1.7e-04
IMU_NOISE_ACC = 2.0e-03
IMU_GYRO_WALK = 1.9393e-05
IMU_ACC_WALK = 3.0e-03


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


# ---------------------------------------------------------------------------
# Input parsing
# ---------------------------------------------------------------------------
def read_calibration(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_timestamps_ns(path: Path) -> list[int]:
    """Read timestamp_ms values (header tolerated) and return nanoseconds."""
    values: list[int] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or not text[0].isdigit():
            continue
        values.append(int(round(float(text.split(",")[0]) * 1_000_000)))
    if not values:
        die(f"no timestamps in {path}")
    return values


def read_imu(path: Path):
    """Return (t_ns, ax, ay, az, gx, gy, gz) with the gyro converted to rad/s."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or not text[0].isdigit():
            continue
        parts = [p.strip() for p in text.split(",")]
        if len(parts) < 7:
            continue
        t_ns = int(round(float(parts[0]) * 1_000_000))
        ax, ay, az = (float(v) for v in parts[1:4])
        gx, gy, gz = (math.radians(float(v)) for v in parts[4:7])
        rows.append((t_ns, ax, ay, az, gx, gy, gz))
    if not rows:
        die(f"no IMU samples in {path}")
    return rows


def nominal_imu_rate(imu) -> float:
    """Nominal rate from the median sample spacing, rounded to 10 Hz."""
    gaps = sorted(
        (imu[i + 1][0] - imu[i][0]) * 1e-9 for i in range(len(imu) - 1)
    )
    median = gaps[len(gaps) // 2]
    if median <= 0.0:
        die("IMU timestamps are not increasing")
    return max(10.0, round((1.0 / median) / 10.0) * 10.0)


# ---------------------------------------------------------------------------
# OpenCV FileStorage YAML
# ---------------------------------------------------------------------------
def fmt_matrix(m) -> str:
    rows = [", ".join(f"{m[i][j]:.12g}" for j in range(4)) for i in range(4)]
    return "[" + ",\n        ".join(rows) + "]"


def stereo_transform(calib: dict):
    """Return T_c1_c2 (pose of the right camera in the left camera frame)."""
    stereo = calib.get("stereo_transform")
    if stereo is not None:
        r = matrix_from_rowmajor(stereo["rotation_matrix_3x3_rowmajor"], 3, 3)
        t = [float(v) for v in stereo["translation_m"]]
    else:
        r = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        t = [float(calib.get("baseline_m", 0.0)), 0.0, 0.0]
    return [
        [r[0][0], r[0][1], r[0][2], t[0]],
        [r[1][0], r[1][1], r[1][2], t[1]],
        [r[2][0], r[2][1], r[2][2], t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


def camera_block(index: int, camera: dict) -> str:
    return (
        f"Camera{index}.fx: {float(camera['fx']):.12g}\n"
        f"Camera{index}.fy: {float(camera['fy']):.12g}\n"
        f"Camera{index}.cx: {float(camera['cx']):.12g}\n"
        f"Camera{index}.cy: {float(camera['cy']):.12g}\n"
        f"Camera{index}.k1: 0.0\n"
        f"Camera{index}.k2: 0.0\n"
        f"Camera{index}.p1: 0.0\n"
        f"Camera{index}.p2: 0.0\n"
        f"Camera{index}.k3: 0.0\n"
    )


def build_yaml(calib: dict, imu_rate: float, n_features: int, th_depth: float) -> str:
    left, right = calib["left"], calib["right"]
    imu_to_cam = matrix_from_rowmajor(
        calib["imu_to_left_camera"]["matrix_4x4_rowmajor"], 4, 4
    )
    # ORB-SLAM3 wants T_b_c1 (camera -> body/IMU), which is the inverse of the
    # SDK's IMU -> camera transform and equals Basalt's "T_imu_cam".
    t_b_c1 = se3_inverse(imu_to_cam)
    t_c1_c2 = stereo_transform(calib)

    return f"""%YAML:1.0

# Generated by scaradatum/generate_orbslam3_config.py -- do not edit by hand.
File.version: "1.0"

Camera.type: "PinHole"

{camera_block(1, left)}
{camera_block(2, right)}
Camera.width: {int(left['width'])}
Camera.height: {int(left['height'])}
Camera.fps: {int(round(float(calib.get('fps', 30))))}
# 0: BGR, 1: RGB (ignored for grayscale images)
Camera.RGB: 0

# Close/Far threshold, in units of the stereo baseline.
Stereo.ThDepth: {float(th_depth)}
Stereo.T_c1_c2: !!opencv-matrix
   rows: 4
   cols: 4
   dt: f
   data: {fmt_matrix(t_c1_c2)}

# Transformation from camera 1 to the body (IMU) frame.
IMU.T_b_c1: !!opencv-matrix
   rows: 4
   cols: 4
   dt: f
   data: {fmt_matrix(t_b_c1)}

# IMU noise (EuRoC defaults, tune if the VIO is unstable)
IMU.NoiseGyro: {float(IMU_NOISE_GYRO)}
IMU.NoiseAcc: {float(IMU_NOISE_ACC)}
IMU.GyroWalk: {float(IMU_GYRO_WALK)}
IMU.AccWalk: {float(IMU_ACC_WALK)}
IMU.Frequency: {float(imu_rate)}
# Skip the strict "acceleration changed by >0.5 m/s^2 between frames" gate in
# Tracking::StereoInitialization(); required for slow handheld sequences.
IMU.fastInit: 1
IMU.InsertKFsWhenLost: 1

# ORB extractor
ORBextractor.nFeatures: {n_features}
ORBextractor.scaleFactor: 1.2
ORBextractor.nLevels: 8
ORBextractor.iniThFAST: 20
ORBextractor.minThFAST: 7

# Viewer (unused: the example runs with the viewer disabled)
Viewer.KeyFrameSize: 0.05
Viewer.KeyFrameLineWidth: 1.0
Viewer.GraphLineWidth: 0.9
Viewer.PointSize: 2.0
Viewer.CameraSize: 0.08
Viewer.CameraLineWidth: 3.0
Viewer.ViewpointX: 0.0
Viewer.ViewpointY: -0.7
Viewer.ViewpointZ: -1.8
Viewer.ViewpointF: 500.0
Viewer.imageViewScale: 1.0
"""


# ---------------------------------------------------------------------------
# Uniform IMU resampling
# ---------------------------------------------------------------------------
def resample_imu(imu, rate_hz: float):
    """Linearly resample the IMU stream onto a uniform grid."""
    step_ns = int(round(1e9 / rate_hz))
    out = []
    j = 0
    for t in range(imu[0][0], imu[-1][0] + 1, step_ns):
        while j + 1 < len(imu) - 1 and imu[j + 1][0] < t:
            j += 1
        a, b = imu[j], imu[min(j + 1, len(imu) - 1)]
        if b[0] == a[0]:
            values = a[1:]
        else:
            w = (t - a[0]) / (b[0] - a[0])
            values = tuple(a[k] + w * (b[k] - a[k]) for k in range(1, 7))
        out.append((t,) + values)
    return out


def write_imu_csv(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        handle.write(
            "#timestamp [ns],w_RS_S_x [rad s^-1],w_RS_S_y [rad s^-1],"
            "w_RS_S_z [rad s^-1],a_RS_S_x [m s^-2],a_RS_S_y [m s^-2],"
            "a_RS_S_z [m s^-2]\n"
        )
        for t_ns, ax, ay, az, gx, gy, gz in rows:
            handle.write(
                f"{t_ns},{gx:.9f},{gy:.9f},{gz:.9f},"
                f"{ax:.9f},{ay:.9f},{az:.9f}\n"
            )


def link_tree(src: Path, dst: Path) -> None:
    target = Path(os.path.relpath(src, dst.parent))
    if dst.is_symlink():
        if Path(os.readlink(dst)) == target:
            return
        dst.unlink()          # stale link (e.g. after a data folder rename)
    elif dst.exists():
        return
    dst.symlink_to(target, target_is_directory=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def process_sequence(seq: str, args) -> None:
    seq_dir = SEQ_ROOT / seq
    euroc_dir = EUROC_ROOT / seq
    out_dir = OUT_ROOT / seq

    for name in ("calibration.json", "timestamps.csv", "imu.csv"):
        if not (seq_dir / name).is_file():
            die(f"missing {name} in {seq_dir}")
    if not (euroc_dir / "mav0").is_dir():
        die(f"missing EuRoC data in {euroc_dir} (run convert_to_euroc.py first)")

    calib = read_calibration(seq_dir / "calibration.json")
    timestamps_ns = read_timestamps_ns(seq_dir / "timestamps.csv")
    imu = read_imu(seq_dir / "imu.csv")
    rate = nominal_imu_rate(imu)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ZEDX.yaml").write_text(
        build_yaml(calib, rate, args.nfeatures, args.th_depth), encoding="utf-8"
    )
    (out_dir / "times.txt").write_text(
        "".join(f"{t}\n" for t in timestamps_ns), encoding="utf-8"
    )

    cam0_dir = euroc_dir / "mav0" / "cam0" / "data"
    images = sorted(cam0_dir.glob("*.png")) if cam0_dir.is_dir() else []
    if len(images) != len(timestamps_ns):
        print(
            f"warning: {seq}: {len(images)} PNGs in cam0 but "
            f"{len(timestamps_ns)} timestamps",
            file=sys.stderr,
        )

    gaps_ms = max((imu[i + 1][0] - imu[i][0]) * 1e-6 for i in range(len(imu) - 1))

    if args.uniform_imu:
        alt = out_dir / "mav0"
        alt.mkdir(parents=True, exist_ok=True)
        link_tree(euroc_dir / "mav0" / "cam0", alt / "cam0")
        link_tree(euroc_dir / "mav0" / "cam1", alt / "cam1")
        gt = euroc_dir / "mav0" / "state_groundtruth_estimate0"
        if gt.is_dir():
            link_tree(gt, alt / "state_groundtruth_estimate0")
        uniform = resample_imu(imu, args.imu_hz)
        write_imu_csv(alt / "imu0" / "data.csv", uniform)
        imu_note = f"uniform {args.imu_hz:.0f} Hz ({len(uniform)} samples)"
    else:
        imu_note = f"raw ({len(imu)} samples, max gap {gaps_ms:.1f} ms)"

    print(
        f"{seq}: {len(timestamps_ns)} frames, imu rate {rate:.0f} Hz -> "
        f"{imu_note}; wrote {out_dir.relative_to(PROJECT_ROOT)}"
    )


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "sequences", nargs="*", help="sequence names, e.g. seq01 seq02"
    )
    parser.add_argument(
        "--all", action="store_true", help="process every sequence in dataset_extracted"
    )
    parser.add_argument(
        "--uniform-imu",
        action="store_true",
        help="also build an alternative EuRoC tree with gap-free IMU data",
    )
    parser.add_argument("--imu-hz", type=float, default=UNIFORM_IMU_HZ)
    parser.add_argument("--nfeatures", type=int, default=STD_N_FEATURES)
    parser.add_argument("--th-depth", type=float, default=STD_TH_DEPTH)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.all:
        sequences = sorted(p.name for p in SEQ_ROOT.glob("seq*") if p.is_dir())
    else:
        sequences = args.sequences
    if not sequences:
        die("no sequences given (pass names or --all)")

    for seq in sequences:
        process_sequence(seq, args)


if __name__ == "__main__":
    main()


