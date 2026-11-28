#!/usr/bin/env python3
"""Convert a ZED stereo sequence to the EuRoC layout expected by Basalt.

The input sequence directory is expected to contain:
    calibration.json
    timestamps.csv          # header: timestamp_ms
    imu.csv                 # header: timestamp_ms,ax,ay,az,gx,gy,gz
                            # (gyro is in deg/s, as stated in calibration.json)
    left.mp4
    right.mp4
    trajectory.txt          # optional, TUM-like:
                            # timestamp_ms tx ty tz qx qy qz qw

The output directory will contain:
    mav0/cam0/data.csv
    mav0/cam0/data/<timestamp_ns>.png
    mav0/cam1/data.csv
    mav0/cam1/data/<timestamp_ns>.png
    mav0/imu0/data.csv
    mav0/state_groundtruth_estimate0/data.csv   # if trajectory.txt exists
    basalt_calib.json

Run:
    python3 scaradatum/convert_to_euroc.py

Only the Python standard library is required; ffmpeg must be on PATH.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration -- edit these two constants
# ---------------------------------------------------------------------------
# Paths may be absolute or relative to the project root (the parent of the
# directory containing this script).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEQ_DIR = PROJECT_ROOT / "dataset_extracted" / "seq01"
OUT_DIR = PROJECT_ROOT / "basalt_data" / "seq01"

# "png" is lossless; "jpg" is much smaller and is usually fine for VIO.
IMAGE_FORMAT = "png"
JPEG_QUALITY = 2  # ffmpeg -q:v value, only used when IMAGE_FORMAT == "jpg"

# Set to False to refuse to overwrite an existing output directory.
OVERWRITE = True

# trajectory.txt is the left-camera pose. Basalt's GT file stores the IMU
# pose, so convert it with the camera->IMU transform by default. Set this to
# False if your trajectory.txt already contains IMU poses.
GT_IS_CAMERA_POSE = True

# Basalt camera model. "pinhole" is exact for the rectified ZED images.
# The installed Basalt binary also supports "pinhole-radtan8".
BASALT_CAMERA_TYPE = "pinhole"

# Continuous-time IMU noise parameters (EuRoC defaults). These are a
# reasonable starting point; tune them if the VIO is unstable.
ACCEL_NOISE_STD = 0.016
GYRO_NOISE_STD = 0.000282
ACCEL_BIAS_STD = 0.001
GYRO_BIAS_STD = 0.0001

# Identity vignetting spline, in the format Basalt's cereal serializer uses.
# The spline is evaluated at radius_pixels * 1e9, with knots every 50 px.
VIGNETTE_KNOTS = 15
VIGNETTE_DT_NS = 50_000_000_000


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def resolve_path(path: Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def read_timestamps(path: Path) -> list[int]:
    """Read timestamp_ms values and return integer nanoseconds."""
    values: list[int] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        first = line.split(",")[0].strip()
        if not is_number(first):
            continue  # header
        values.append(int(round(float(first) * 1_000_000)))
    if not values:
        die(f"no timestamps found in {path}")
    return values


def read_imu(path: Path) -> list[tuple[int, float, float, float, float, float, float]]:
    """Read imu.csv and return (t_ns, ax, ay, az, gx, gy, gz)."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7 or not is_number(parts[0]):
            continue  # header
        ts_ns = int(round(float(parts[0]) * 1_000_000))
        ax, ay, az = (float(v) for v in parts[1:4])
        gx, gy, gz = (float(v) for v in parts[4:7])
        rows.append((ts_ns, ax, ay, az, gx, gy, gz))
    if not rows:
        die(f"no IMU samples found in {path}")
    return rows


def read_gt(path: Path):
    """Read trajectory.txt: timestamp_ms tx ty tz qx qy qz qw."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 8 or not is_number(parts[0]):
            continue
        ts_ns = int(round(float(parts[0]) * 1_000_000))
        p = tuple(float(v) for v in parts[1:4])
        q = tuple(float(v) for v in parts[4:8])  # qx, qy, qz, qw
        rows.append((ts_ns, p, q))
    return rows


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


def se3_inverse(t):
    r = [[t[i][j] for j in range(3)] for i in range(3)]
    p = [t[i][3] for i in range(3)]
    rt = [[r[j][i] for j in range(3)] for i in range(3)]
    pt = [-sum(rt[i][j] * p[j] for j in range(3)) for i in range(3)]
    return se3_from_rt(rt, pt)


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


def quat_mul(a, b):
    """Hamilton product of (qx, qy, qz, qw) quaternions."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def quat_normalize(q):
    n = math.sqrt(sum(v * v for v in q))
    if n < 1e-15:
        die("zero-norm quaternion")
    return tuple(v / n for v in q)


def matrix_from_rowmajor(values, rows, cols):
    if len(values) != rows * cols:
        die(f"expected {rows * cols} matrix values, got {len(values)}")
    return [[float(values[i * cols + j]) for j in range(cols)] for i in range(rows)]


# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------
def build_calibration(calib: dict, imu_rate_hz: float):
    """Build the Basalt calibration dict from the ZED calibration.json."""
    imu_to_cam = matrix_from_rowmajor(
        calib["imu_to_left_camera"]["matrix_4x4_rowmajor"], 4, 4
    )
    # Basalt's "T_imu_cam" JSON field stores T_i_c, i.e. camera -> IMU.
    t_i_c0 = se3_inverse(imu_to_cam)

    stereo = calib.get("stereo_transform")
    if stereo is not None:
        r_c0_c1 = matrix_from_rowmajor(stereo["rotation_matrix_3x3_rowmajor"], 3, 3)
        t_c0_c1 = [float(v) for v in stereo["translation_m"]]
    else:
        r_c0_c1 = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        t_c0_c1 = [float(calib.get("baseline_m", 0.0)), 0.0, 0.0]
    t_c0_c1 = se3_from_rt(r_c0_c1, t_c0_c1)
    t_i_c1 = mat4_mul(t_i_c0, t_c0_c1)

    def intrinsics(camera):
        intr = {
            "fx": float(camera["fx"]),
            "fy": float(camera["fy"]),
            "cx": float(camera["cx"]),
            "cy": float(camera["cy"]),
        }
        if BASALT_CAMERA_TYPE == "pinhole-radtan8":
            intr.update(
                {
                    "k1": 0.0,
                    "k2": 0.0,
                    "p1": 0.0,
                    "p2": 0.0,
                    "k3": 0.0,
                    "k4": 0.0,
                    "k5": 0.0,
                    "k6": 0.0,
                    "rpmax": 1000.0,
                }
            )
        elif BASALT_CAMERA_TYPE != "pinhole":
            die(f"unsupported BASALT_CAMERA_TYPE: {BASALT_CAMERA_TYPE}")
        return {"camera_type": BASALT_CAMERA_TYPE, "intrinsics": intr}

    def se3_json(t):
        r = [[t[i][j] for j in range(3)] for i in range(3)]
        p = [t[i][3] for i in range(3)]
        qx, qy, qz, qw = quat_from_matrix(r)
        return {
            "px": p[0],
            "py": p[1],
            "pz": p[2],
            "qx": qx,
            "qy": qy,
            "qz": qz,
            "qw": qw,
        }

    identity_vignette = {
        "value0": 0,
        "value1": VIGNETTE_DT_NS,
        "value2": [[1.0] for _ in range(VIGNETTE_KNOTS)],
    }

    calibration_json = {
        "value0": {
            "T_imu_cam": [se3_json(t_i_c0), se3_json(t_i_c1)],
            "intrinsics": [intrinsics(calib["left"]), intrinsics(calib["right"])],
            "resolution": [
                [int(calib["left"]["width"]), int(calib["left"]["height"])],
                [int(calib["right"]["width"]), int(calib["right"]["height"])],
            ],
            "calib_accel_bias": [0.0] * 9,
            "calib_gyro_bias": [0.0] * 12,
            "imu_update_rate": float(imu_rate_hz),
            "accel_noise_std": [ACCEL_NOISE_STD] * 3,
            "gyro_noise_std": [GYRO_NOISE_STD] * 3,
            "accel_bias_std": [ACCEL_BIAS_STD] * 3,
            "gyro_bias_std": [GYRO_BIAS_STD] * 3,
            "cam_time_offset_ns": 0,
            "vignette": [identity_vignette, identity_vignette],
        }
    }
    return calibration_json, imu_to_cam


# ---------------------------------------------------------------------------
# Frame extraction
# ---------------------------------------------------------------------------
def ffmpeg_path() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        die("ffmpeg was not found on PATH")
    return ffmpeg


def extract_frames(
    video: Path, data_dir: Path, timestamps_ns: list[int], camera: str
) -> str:
    if IMAGE_FORMAT == "png":
        ext = ".png"
        codec_args = ["-compression_level", "3"]
    elif IMAGE_FORMAT == "jpg":
        ext = ".jpg"
        codec_args = ["-q:v", str(JPEG_QUALITY)]
    else:
        die(f"unsupported IMAGE_FORMAT: {IMAGE_FORMAT}")

    data_dir.mkdir(parents=True, exist_ok=True)
    for old in data_dir.iterdir():
        if old.is_file():
            old.unlink()

    tmp_dir = data_dir.parent / f".tmp_{camera}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)

    pattern = str(tmp_dir / f"frame_%06d{ext}")
    cmd = [
        ffmpeg_path(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video),
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "gray",
        *codec_args,
        "-start_number",
        "0",
        pattern,
    ]
    print(f"  {camera}: extracting frames from {video.name}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        die(f"ffmpeg failed for {video}:\n{result.stderr.strip()}")

    frames = sorted(tmp_dir.glob(f"frame_*{ext}"))
    if len(frames) != len(timestamps_ns):
        die(
            f"{camera}: extracted {len(frames)} frames but timestamps.csv has "
            f"{len(timestamps_ns)} entries"
        )

    for frame, ts_ns in zip(frames, timestamps_ns):
        frame.rename(data_dir / f"{ts_ns}{ext}")
    shutil.rmtree(tmp_dir)
    print(f"  {camera}: wrote {len(frames)} frames")
    return ext


# ---------------------------------------------------------------------------
# CSV writers
# ---------------------------------------------------------------------------
def write_camera_csv(path: Path, timestamps_ns: list[int], ext: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["#timestamp [ns]", "filename"])
        for ts_ns in timestamps_ns:
            writer.writerow([ts_ns, f"{ts_ns}{ext}"])


def write_imu_csv(path: Path, imu) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "#timestamp [ns]",
                "w_RS_S_x [rad s^-1]",
                "w_RS_S_y [rad s^-1]",
                "w_RS_S_z [rad s^-1]",
                "a_RS_S_x [m s^-2]",
                "a_RS_S_y [m s^-2]",
                "a_RS_S_z [m s^-2]",
            ]
        )
        for ts_ns, ax, ay, az, gx, gy, gz in imu:
            writer.writerow(
                [
                    ts_ns,
                    f"{math.radians(gx):.9f}",
                    f"{math.radians(gy):.9f}",
                    f"{math.radians(gz):.9f}",
                    f"{ax:.9f}",
                    f"{ay:.9f}",
                    f"{az:.9f}",
                ]
            )


def write_gt_csv(path: Path, gt, imu_to_cam) -> None:
    r_cam_imu = [[imu_to_cam[i][j] for j in range(3)] for i in range(3)]
    t_cam_imu = [imu_to_cam[i][3] for i in range(3)]
    q_cam_imu = quat_from_matrix(r_cam_imu)

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "#timestamp [ns]",
                "p_RS_R_x [m]",
                "p_RS_R_y [m]",
                "p_RS_R_z [m]",
                "q_RS_w []",
                "q_RS_x []",
                "q_RS_y []",
                "q_RS_z []",
                "v_RS_R_x [m s^-1]",
                "v_RS_R_y [m s^-1]",
                "v_RS_R_z [m s^-1]",
                "b_w_RS_S_x [rad s^-1]",
                "b_w_RS_S_y [rad s^-1]",
                "b_w_RS_S_z [rad s^-1]",
                "b_a_RS_S_x [m s^-2]",
                "b_a_RS_S_y [m s^-2]",
                "b_a_RS_S_z [m s^-2]",
            ]
        )
        for ts_ns, p_cam, q_cam in gt:
            if GT_IS_CAMERA_POSE:
                r = quat_to_matrix(q_cam)
                p_imu = [
                    sum(r[i][j] * t_cam_imu[j] for j in range(3)) + p_cam[i]
                    for i in range(3)
                ]
                q_imu = quat_normalize(quat_mul(q_cam, q_cam_imu))
            else:
                p_imu, q_imu = p_cam, quat_normalize(q_cam)
            qx, qy, qz, qw = q_imu
            writer.writerow(
                [
                    ts_ns,
                    f"{p_imu[0]:.9f}",
                    f"{p_imu[1]:.9f}",
                    f"{p_imu[2]:.9f}",
                    f"{qw:.9f}",
                    f"{qx:.9f}",
                    f"{qy:.9f}",
                    f"{qz:.9f}",
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                ]
            )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    seq_dir = resolve_path(SEQ_DIR)
    out_dir = resolve_path(OUT_DIR)

    print(f"sequence: {seq_dir}")
    print(f"output:   {out_dir}")

    required = ["calibration.json", "timestamps.csv", "imu.csv", "left.mp4", "right.mp4"]
    for name in required:
        if not (seq_dir / name).is_file():
            die(f"missing {name} in {seq_dir}")

    calibration = json.loads((seq_dir / "calibration.json").read_text(encoding="utf-8"))
    timestamps_ns = read_timestamps(seq_dir / "timestamps.csv")
    imu = read_imu(seq_dir / "imu.csv")
    gt_path = seq_dir / "trajectory.txt"
    gt = read_gt(gt_path) if gt_path.is_file() else []

    # --- validation -------------------------------------------------------
    if len(timestamps_ns) < 2:
        die("need at least two image timestamps")
    for i in range(len(timestamps_ns) - 1):
        if timestamps_ns[i + 1] <= timestamps_ns[i]:
            die("timestamps.csv is not strictly increasing")
    for i in range(len(imu) - 1):
        if imu[i + 1][0] <= imu[i][0]:
            die("imu.csv timestamps are not strictly increasing")

    if imu[0][0] > timestamps_ns[0]:
        warn("the first IMU sample is after the first image")
    if imu[-1][0] < timestamps_ns[-1]:
        warn(
            "the last IMU sample is before the last image; the final frame(s) "
            "may be dropped by Basalt"
        )
    if gt and len(gt) != len(timestamps_ns):
        warn(
            f"trajectory.txt has {len(gt)} rows but timestamps.csv has "
            f"{len(timestamps_ns)}; Basalt associates GT by timestamp"
        )

    imu_duration_s = (imu[-1][0] - imu[0][0]) * 1e-9
    imu_rate_hz = (len(imu) - 1) / imu_duration_s
    calibration_json, imu_to_cam = build_calibration(calibration, imu_rate_hz)

    # --- prepare output ---------------------------------------------------
    mav0 = out_dir / "mav0"
    if mav0.exists():
        if not OVERWRITE:
            die(f"{mav0} already exists (set OVERWRITE=True to replace it)")
        shutil.rmtree(mav0)
    for cam in ("cam0", "cam1"):
        (mav0 / cam / "data").mkdir(parents=True, exist_ok=True)
    (mav0 / "imu0").mkdir(parents=True, exist_ok=True)

    # --- frames -----------------------------------------------------------
    ext0 = extract_frames(
        seq_dir / "left.mp4", mav0 / "cam0" / "data", timestamps_ns, "cam0"
    )
    ext1 = extract_frames(
        seq_dir / "right.mp4", mav0 / "cam1" / "data", timestamps_ns, "cam1"
    )

    # --- CSVs -------------------------------------------------------------
    write_camera_csv(mav0 / "cam0" / "data.csv", timestamps_ns, ext0)
    write_camera_csv(mav0 / "cam1" / "data.csv", timestamps_ns, ext1)
    write_imu_csv(mav0 / "imu0" / "data.csv", imu)
    if gt:
        gt_dir = mav0 / "state_groundtruth_estimate0"
        gt_dir.mkdir(parents=True, exist_ok=True)
        write_gt_csv(gt_dir / "data.csv", gt, imu_to_cam)

    # --- calibration ------------------------------------------------------
    calib_path = out_dir / "basalt_calib.json"
    calib_path.write_text(
        json.dumps(calibration_json, indent=2) + "\n", encoding="utf-8"
    )

    # --- summary ----------------------------------------------------------
    t_ic = calibration_json["value0"]["T_imu_cam"]
    print()
    print("done")
    print(f"  frames:       {len(timestamps_ns)} per camera")
    print(f"  IMU samples:  {len(imu)} ({imu_rate_hz:.2f} Hz)")
    print(f"  ground truth: {'yes' if gt else 'no'}")
    print(
        "  T_i_c0:       "
        f"p=({t_ic[0]['px']:.6f}, {t_ic[0]['py']:.6f}, {t_ic[0]['pz']:.6f})"
    )
    print(
        "                "
        f"q=({t_ic[0]['qx']:.6f}, {t_ic[0]['qy']:.6f}, "
        f"{t_ic[0]['qz']:.6f}, {t_ic[0]['qw']:.6f})"
    )
    print(f"  baseline:     {calibration.get('baseline_m', float('nan')):.6f} m")
    print()
    print("Basalt arguments:")
    print(f"  --dataset-path {out_dir}")
    print(f"  --cam-calib    {calib_path}")


if __name__ == "__main__":
    main()

