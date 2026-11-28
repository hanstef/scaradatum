#!/usr/bin/env python3
"""Convert a COLMAP reconstruction into a metric TUM trajectory.

COLMAP recovers structure and camera poses up to an arbitrary scale. The
calibration gives the true stereo baseline, so the scale is fixed by the median
distance between the two camera centres of every registered frame::

    scale = baseline_m / median(||c_cam0 - c_cam1||)

The left-camera pose is written in TUM format::

    timestamp_ms tx ty tz qx qy qz qw

``tx ty tz`` are the camera centre in the reconstruction's (now metric) world
frame and ``qx qy qz qw`` is the camera-to-world rotation.

Run:
    scaradatum/.venv-colmap/bin/python scaradatum/colmap_to_tum.py \
        outputs/colmap/seq01/model \
        --calib colmap_data/seq01/calibration.json \
        --out outputs/colmap/seq01/trajectory.txt

Requires ``pycolmap`` (see setup_colmap.sh).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pycolmap

PROJECT_ROOT = Path(__file__).resolve().parent.parent

REFERENCE_CAMERA = "camera0"
OTHER_CAMERA = "camera1"


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def resolve_path(path: Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def load_calibration(path: Path) -> dict:
    """Read either the reduced COLMAP calibration or the raw ZED file."""
    path = Path(path)
    if not path.is_file():
        die(f"calibration file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if "camera_params" in raw:
        return {
            "camera_params": [float(v) for v in raw["camera_params"]],
            "baseline_m": float(raw["baseline_m"]),
        }
    if "left" in raw:
        left = raw["left"]
        baseline = raw.get("baseline_m")
        if baseline is None and "stereo_transform" in raw:
            baseline = raw["stereo_transform"]["translation_m"][0]
        if baseline is None:
            die(f"{path}: missing baseline_m")
        return {
            "camera_params": [float(left["fx"]), float(left["fy"]),
                              float(left["cx"]), float(left["cy"])],
            "baseline_m": float(baseline),
        }
    die(f"{path}: unexpected calibration layout")


def frame_index(reconstruction: pycolmap.Reconstruction) -> dict[str, dict[str, pycolmap.Image]]:
    """Group the registered images by frame file name and camera folder."""
    frames: dict[str, dict[str, pycolmap.Image]] = {}
    for image in reconstruction.images.values():
        name = Path(image.name)
        parts = name.parts
        if len(parts) < 3:
            die(f"unexpected image name in reconstruction: {image.name}")
        camera = parts[-2]
        frames.setdefault(name.name, {})[camera] = image
    return frames


def baseline_scale(reconstruction: pycolmap.Reconstruction, baseline_m: float,
                   min_pairs: int = 10) -> tuple[float, float, int, float]:
    """Return (scale, model baseline median, pairs, relative MAD)."""
    frames = frame_index(reconstruction)
    distances = [
        float(np.linalg.norm(
            np.asarray(images[REFERENCE_CAMERA].projection_center(), dtype=float)
            - np.asarray(images[OTHER_CAMERA].projection_center(), dtype=float)
        ))
        for images in frames.values()
        if REFERENCE_CAMERA in images and OTHER_CAMERA in images
    ]
    if len(distances) < min_pairs:
        die(
            f"only {len(distances)} stereo pairs with both cameras registered; "
            f"need at least {min_pairs}"
        )
    distances_array = np.asarray(distances, dtype=float)
    median = float(np.median(distances_array))
    if median <= 0.0:
        die("degenerate reconstruction: zero stereo baseline")
    relative_mad = float(np.median(np.abs(distances_array - median)) / median)
    return baseline_m / median, median, len(distances), relative_mad


def camera_poses(reconstruction: pycolmap.Reconstruction, scale: float,
                 camera: str = REFERENCE_CAMERA):
    """Return (timestamp_ns, position_m, quaternion_xyzw) for one camera."""
    poses = []
    for image in reconstruction.images.values():
        name = Path(image.name)
        if len(name.parts) < 3 or name.parts[-2] != camera:
            continue
        if not name.stem.isdigit():
            die(f"image name has no nanosecond timestamp: {image.name}")
        world_from_cam = image.cam_from_world().inverse()
        position = np.asarray(world_from_cam.translation, dtype=float) * scale
        quat = np.asarray(world_from_cam.rotation.quat, dtype=float)
        norm = float(np.linalg.norm(quat))
        if norm <= 0.0:
            die(f"zero-norm quaternion for {image.name}")
        quat = quat / norm
        if quat[3] < 0.0:
            quat = -quat
        poses.append((int(name.stem), position, quat))
    poses.sort(key=lambda item: item[0])
    return poses


def export_trajectory(reconstruction: pycolmap.Reconstruction, calibration: dict,
                      out_path: Path, camera: str = REFERENCE_CAMERA) -> dict:
    """Scale the reconstruction, write a TUM file and return summary statistics."""
    baseline_m = float(calibration["baseline_m"])
    scale, model_baseline, pairs, relative_mad = baseline_scale(
        reconstruction, baseline_m
    )
    if relative_mad > 0.01:
        warn(
            f"stereo baseline varies by {100.0 * relative_mad:.2f} % (MAD) across "
            "frames; check the reconstruction"
        )

    poses = camera_poses(reconstruction, scale, camera)
    if len(poses) < 3:
        die(f"only {len(poses)} registered {camera} images")

    path_length = sum(
        float(np.linalg.norm(poses[i + 1][1] - poses[i][1]))
        for i in range(len(poses) - 1)
    )

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        for timestamp_ns, position, quat in poses:
            handle.write(
                "%.3f %.7f %.7f %.7f %.7f %.7f %.7f %.7f\n"
                % (
                    timestamp_ns / 1e6,
                    position[0], position[1], position[2],
                    quat[0], quat[1], quat[2], quat[3],
                )
            )

    return {
        "registered_images": reconstruction.num_reg_images(),
        "points": reconstruction.num_points3D(),
        "mean_reprojection_error_px": reconstruction.compute_mean_reprojection_error(),
        "stereo_pairs": pairs,
        "model_baseline": model_baseline,
        "baseline_m": baseline_m,
        "scale_to_metres": scale,
        "baseline_relative_mad": relative_mad,
        "poses": len(poses),
        "path_length_m": path_length,
        "trajectory": str(out_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", help="COLMAP model directory (cameras.bin, images.bin, ...)")
    parser.add_argument("--seq", help="sequence name; used to find colmap_data/<seq>/calibration.json")
    parser.add_argument("--calib", help="calibration JSON (raw ZED or colmap_data copy)")
    parser.add_argument("--out", help="output TUM file (default: <model>/../trajectory.txt)")
    parser.add_argument("--camera", default=REFERENCE_CAMERA,
                        help="camera folder to export (default: camera0)")
    parser.add_argument("--baseline", type=float,
                        help="override the metric baseline in metres")
    parser.add_argument("--stats", help="optional path for a JSON summary")
    args = parser.parse_args()

    model_dir = resolve_path(Path(args.model))
    if not model_dir.is_dir():
        die(f"model directory not found: {model_dir}")

    if args.calib:
        calib_path = resolve_path(Path(args.calib))
    elif args.seq:
        calib_path = PROJECT_ROOT / "colmap_data" / args.seq / "calibration.json"
    else:
        die("pass --calib or --seq")
    calibration = load_calibration(calib_path)
    if args.baseline is not None:
        calibration["baseline_m"] = args.baseline

    reconstruction = pycolmap.Reconstruction(model_dir)
    out_path = Path(args.out) if args.out else (model_dir.parent / "trajectory.txt")
    stats = export_trajectory(reconstruction, calibration, resolve_path(out_path),
                              args.camera)

    print(f"model:       {model_dir}")
    print(f"registered:  {stats['registered_images']} images, "
          f"{stats['points']} points, "
          f"{stats['mean_reprojection_error_px']:.3f} px mean reprojection error")
    print(f"stereo:      {stats['stereo_pairs']} pairs, "
          f"model baseline {stats['model_baseline']:.6f}, "
          f"scale {stats['scale_to_metres']:.6f} -> {stats['baseline_m']:.6f} m")
    print(f"trajectory:  {stats['poses']} poses, {stats['path_length_m']:.3f} m path")
    print(f"wrote:       {stats['trajectory']}")

    if args.stats:
        stats_path = resolve_path(Path(args.stats))
        stats_path.parent.mkdir(parents=True, exist_ok=True)
        stats_path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
        print(f"wrote:       {stats_path}")


if __name__ == "__main__":
    main()
