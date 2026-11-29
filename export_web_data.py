#!/usr/bin/env python3
"""Export local trajectory data for the web demo.

Reads a sequence config (default ``webapp/demo.config.json``), reuses the
alignment and metric functions from ``visualize_trajectory.py``, and writes
compact JSON plus a web-friendly video proxy into
``webapp/public/demo/<sequence>/``.

Run from the repository root::

    conda activate hackatum
    python3 export_web_data.py --config webapp/demo.config.json
    python3 export_web_data.py --config webapp/demo.seq11.config.json
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("MPLBACKEND", "Agg")

import numpy as np
from scipy.spatial.transform import Rotation as Rot

from visualize_trajectory import (
    PROJECT_ROOT,
    align_orientations,
    align_positions,
    error_stats,
    load_tum,
    match_timestamps,
)

WEBAPP_DIR = Path(__file__).resolve().parent / "webapp"
DEFAULT_CONFIG = WEBAPP_DIR / "demo.config.json"


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        die(f"config not found: {path}")
    try:
        config = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        die(f"cannot parse {path}: {exc}")
    if not isinstance(config, dict):
        die(f"{path}: expected a JSON object")
    return config


def resolve_project_path(value: str, sequence: str) -> Path:
    text = value.format(sequence=sequence)
    path = Path(text).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def read_timestamps(path: Path) -> np.ndarray:
    """Read the first column of a timestamp CSV, ignoring its header."""
    if not path.is_file():
        die(f"timestamps file not found: {path}")
    values: list[float] = []
    with path.open(newline="") as fh:
        for row in csv.reader(fh):
            if not row:
                continue
            try:
                values.append(float(row[0]))
            except ValueError:
                continue
    if len(values) < 2:
        die(f"{path}: expected at least two timestamps")
    timestamps = np.asarray(values, dtype=float)
    if not np.all(np.diff(timestamps) > 0):
        die(f"{path}: timestamps must be strictly increasing")
    return timestamps


def ensure_ffmpeg() -> str:
    executable = shutil.which("ffmpeg")
    if executable is None:
        die("ffmpeg was not found on PATH")
    return executable


def verify_video_proxy(path: Path) -> None:
    """Refuse to ship an H.264 profile that browsers cannot decode.

    Browsers support H.264 4:2:0 (yuv420p), not the 4:4:4 (yuv444p) profile
    that the source ZED recordings use.  Catching this here avoids a silent
    black-video failure in the webapp.
    """
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        print("warning: ffprobe not found; skipping video codec validation")
        return
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,profile,pix_fmt",
            "-of",
            "default=noprint_wrappers=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        die(f"cannot inspect {path}: {result.stderr.strip()}")
    values = dict(
        line.split("=", 1)
        for line in result.stdout.splitlines()
        if "=" in line
    )
    if values.get("pix_fmt") != "yuv420p":
        die(
            f"{path}: expected yuv420p for browser playback, "
            f"got {values.get('pix_fmt')!r}"
        )
    print(
        "video codec: "
        f"{values.get('codec_name')} / {values.get('profile')} / "
        f"{values.get('pix_fmt')}"
    )


def make_video_proxy(
    source: Path,
    destination: Path,
    scale: str,
    crf: int | str,
    force: bool,
) -> None:
    if destination.exists() and not force:
        print(f"video: keeping existing {destination.name}")
        verify_video_proxy(destination)
        return
    if not source.is_file():
        die(f"video not found: {source}")
    command = [
        ensure_ffmpeg(),
        "-y",
        "-i",
        str(source),
        "-vf",
        f"scale={scale},format=yuv420p",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level",
        "4.0",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        str(crf),
        "-preset",
        "veryfast",
        "-g",
        "30",
        "-an",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    print("video:", " ".join(command))
    subprocess.run(command, check=True)
    verify_video_proxy(destination)


def make_poster(source: Path, destination: Path, force: bool) -> None:
    if destination.exists() and not force:
        print(f"poster: keeping existing {destination.name}")
        return
    if not source.is_file():
        die(f"video not found: {source}")
    command = [
        ensure_ffmpeg(),
        "-y",
        "-ss",
        "0",
        "-i",
        str(source),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(destination),
    ]
    print("poster:", " ".join(command))
    subprocess.run(command, check=True)


def pose_rows(ts_ms, positions, quaternions) -> list[list[float]]:
    """Build compact ``[t, x, y, z, qx, qy, qz, qw]`` rows."""
    ts = np.asarray(ts_ms, dtype=float)
    pos = np.asarray(positions, dtype=float)
    quats = np.asarray(quaternions, dtype=float)
    return [
        [float(t), *map(float, p), *map(float, q)]
        for t, p, q in zip(ts, pos, quats)
    ]


def metrics_from_stats(pos_stats: dict[str, float], ori_stats: dict[str, float]) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for key, value in pos_stats.items():
        metrics[f"pos_{key}"] = float(value)
    for key, value in ori_stats.items():
        metrics[f"ori_{key}"] = float(value)
    return metrics


def write_json(path: Path, data: Any) -> None:
    try:
        text = json.dumps(data, indent=2, allow_nan=False)
    except ValueError as exc:
        die(f"cannot serialize {path}: {exc}")
    path.write_text(text + "\n")
    try:
        display = path.relative_to(PROJECT_ROOT)
    except ValueError:
        display = path
    print(f"wrote {display}")


def build_trajectory(
    spec: dict[str, Any],
    reference,
    sequence: str,
    max_dt_ms: float,
    *,
    include_series: bool = True,
    strict: bool = True,
) -> dict[str, Any] | None:
    """Align one estimate to the reference and compute its metrics.

    ``include_series`` controls whether the per-frame poses and errors are
    included in the result (the viewer needs them, the stats page does not).
    ``strict`` controls whether a missing file or too few timestamp matches
    aborts the export or returns ``None`` so the caller can skip that estimate.
    """
    path = resolve_project_path(spec["path"], sequence)
    if not path.is_file():
        message = f"{spec['id']}: trajectory file not found: {path}"
        if strict:
            die(message)
        print(f"warning: {message}", file=sys.stderr)
        return None

    estimate = load_tum(path, spec.get("label", spec["id"]))
    time_scale = float(spec.get("time_scale", 1.0))
    if time_scale != 1.0:
        estimate.ts_ms = estimate.ts_ms * time_scale

    ref_idx, est_idx, dt_ms = match_timestamps(
        reference.ts_ms, estimate.ts_ms, max_dt_ms
    )
    if len(ref_idx) < 3:
        message = (
            f"{spec['id']}: only {len(ref_idx)} matched frames within "
            f"{max_dt_ms} ms"
        )
        if strict:
            die(message)
        print(f"warning: {message}", file=sys.stderr)
        return None

    ref_pos = reference.pos[ref_idx]
    est_pos = estimate.pos[est_idx]
    ref_rots = reference.rots[ref_idx]
    est_rots = estimate.rots[est_idx]

    _, _, aligned_pos = align_positions(est_pos, ref_pos)
    R_ori, ori_err_deg = align_orientations(est_rots, ref_rots)
    pos_err = np.linalg.norm(aligned_pos - ref_pos, axis=1)

    data: dict[str, Any] = {
        "id": spec["id"],
        "label": spec.get("label", spec["id"]),
        "algorithm": spec.get("algorithm", spec.get("label", spec["id"])),
        "variant": spec.get("variant", ""),
        "source": spec["path"].format(sequence=sequence),
    }

    if include_series:
        aligned_rots = np.einsum("ij,njk->nik", R_ori, est_rots)
        aligned_quats = Rot.from_matrix(aligned_rots).as_quat()
        data["poses_raw"] = pose_rows(
            estimate.ts_ms[est_idx], est_pos, estimate.quats[est_idx]
        )
        data["poses_aligned"] = pose_rows(
            estimate.ts_ms[est_idx], aligned_pos, aligned_quats
        )
        data["errors"] = {
            "t_ms": [float(value) for value in reference.ts_ms[ref_idx]],
            "pos_m": [float(value) for value in pos_err],
            "ori_deg": [float(value) for value in ori_err_deg],
            "dt_ms": [float(value) for value in dt_ms],
        }

    data.update(
        {
            "metrics": metrics_from_stats(
                error_stats(pos_err), error_stats(ori_err_deg)
            ),
            "matched_frames": int(len(ref_idx)),
            "reference_frames": int(len(reference.ts_ms)),
            "estimate_frames": int(len(estimate.ts_ms)),
            "coverage": float(len(ref_idx) / len(reference.ts_ms)),
            "max_dt_ms": float(np.max(np.abs(dt_ms))),
        }
    )

    print(
        f"[{spec['id']}] {len(estimate.ts_ms)} frames, "
        f"matched {len(ref_idx)}, "
        f"pos_rmse {data['metrics']['pos_rmse']:.4f} m, "
        f"ori_rmse {data['metrics']['ori_rmse']:.4f} deg"
    )
    return data


def update_index(
    index_path: Path,
    sequence: str,
    label: str,
    meta_path: str,
) -> None:
    entries: list[dict[str, Any]] = []
    if index_path.is_file():
        try:
            existing = json.loads(index_path.read_text())
            if isinstance(existing, dict):
                entries = [
                    entry
                    for entry in existing.get("sequences", [])
                    if isinstance(entry, dict)
                ]
        except json.JSONDecodeError:
            entries = []
    entries = [entry for entry in entries if entry.get("id") != sequence]
    entries.append({"id": sequence, "label": label, "meta": meta_path})
    entries.sort(key=lambda entry: str(entry.get("id", "")))
    write_json(index_path, {"sequences": entries})


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export trajectory data for the local Next.js web demo.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG),
        help="demo configuration JSON",
    )
    parser.add_argument(
        "--sequence",
        default=None,
        help="override the sequence id from the config",
    )
    parser.add_argument(
        "--max-dt-ms",
        type=float,
        default=None,
        help="override timestamp matching tolerance",
    )
    parser.add_argument(
        "--force-video",
        action="store_true",
        help="re-encode the video proxy and poster",
    )
    parser.add_argument(
        "--skip-video",
        action="store_true",
        help="only write JSON; keep or omit the video assets",
    )
    parser.add_argument(
        "--skip-poster",
        action="store_true",
        help="do not extract a poster image",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config_path = Path(args.config).expanduser()
    config = load_config(config_path)
    sequence = args.sequence or config.get("sequence")
    if not sequence:
        die("no sequence specified in the config or on the command line")

    out_dir = WEBAPP_DIR / "public" / "demo" / sequence
    out_dir.mkdir(parents=True, exist_ok=True)

    reference_path = resolve_project_path(config["reference"], sequence)
    reference = load_tum(reference_path, "reference")
    if len(reference.ts_ms) < 2:
        die("reference trajectory needs at least 2 frames")

    # The reference is usually the ZED ground truth, but sequences without GT
    # use another estimate (e.g. ORB-SLAM3) as the comparison baseline.
    reference_label = str(config.get("reference_label", "Ground truth"))
    reference_color = str(config.get("reference_color", "#9ca3af"))
    reference_source = str(config["reference"]).format(sequence=sequence)

    video_config = config.get("video", {})
    timestamps_path = resolve_project_path(video_config["timestamps"], sequence)
    timestamps = read_timestamps(timestamps_path)
    start_ms = float(timestamps[0])
    duration_s = round(float((timestamps[-1] - timestamps[0]) / 1000.0), 6)
    fps = (
        float(round((len(timestamps) - 1) / duration_s, 3))
        if duration_s > 0
        else 0.0
    )

    video_name = str(video_config.get("web_name", "left_web.mp4"))
    poster_name = str(video_config.get("poster_name", "poster.jpg"))
    video_source = resolve_project_path(video_config["source"], sequence)
    video_destination = out_dir / video_name
    poster_destination = out_dir / poster_name

    if args.skip_video:
        print("video: skipped")
    else:
        make_video_proxy(
            video_source,
            video_destination,
            str(video_config.get("scale", "960:600")),
            video_config.get("crf", 23),
            args.force_video,
        )
        if not args.skip_poster:
            make_poster(video_source, poster_destination, args.force_video)

    reference_data = {
        "label": reference_label,
        "color": reference_color,
        "source": reference_source,
        "poses": pose_rows(reference.ts_ms, reference.pos, reference.quats),
    }
    write_json(out_dir / "reference.json", reference_data)

    max_dt_ms = (
        float(args.max_dt_ms)
        if args.max_dt_ms is not None
        else float(config.get("max_dt_ms", 20.0))
    )
    trajectory_specs = config.get("trajectories", [])
    if not trajectory_specs:
        die("config contains no trajectories")

    trajectory_entries: list[dict[str, Any]] = []
    for spec in trajectory_specs:
        data = build_trajectory(spec, reference, sequence, max_dt_ms)
        filename = f"{spec['id']}.json"
        write_json(out_dir / filename, data)
        trajectory_entries.append(
            {
                "id": spec["id"],
                "label": spec.get("label", spec["id"]),
                "algorithm": spec.get(
                    "algorithm", spec.get("label", spec["id"])
                ),
                "variant": spec.get("variant", ""),
                "color": spec.get("color", "#38bdf8"),
                "file": filename,
                "source": spec["path"].format(sequence=sequence),
            }
        )

    meta = {
        "schema_version": 1,
        "sequence": sequence,
        "title": config.get("title", f"Sequence {sequence}"),
        "video": {
            "src": f"/demo/{sequence}/{video_name}",
            "poster": (
                f"/demo/{sequence}/{poster_name}"
                if poster_destination.is_file()
                else None
            ),
            "start_ms": start_ms,
            "duration_s": duration_s,
            "fps": fps,
        },
        "reference": {
            "label": reference_label,
            "color": reference_color,
            "file": "reference.json",
            "source": reference_source,
        },
        "trajectories": trajectory_entries,
    }
    write_json(out_dir / "meta.json", meta)
    update_index(
        WEBAPP_DIR / "public" / "demo" / "index.json",
        sequence,
        str(meta["title"]),
        f"/demo/{sequence}/meta.json",
    )

    print()
    print(f"sequence: {sequence}")
    print(f"reference: {reference_label} ({len(reference.ts_ms)} frames)")
    print(
        f"video start: {start_ms:.3f} ms, "
        f"duration: {duration_s:.3f} s, fps: {fps:.1f}"
    )
    print(f"output: {out_dir}")


if __name__ == "__main__":
    main()
