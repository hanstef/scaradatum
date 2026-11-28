#!/usr/bin/env python3
"""Build the COLMAP image tree for a ZED stereo sequence.

The converter links the EuRoC-layout frames produced by ``convert_to_euroc.py``
into the folder layout COLMAP uses for one stereo rig::

    colmap_data/seq01/
    ├── calibration.json              # PINHOLE intrinsics + metric baseline
    └── images/
        └── rig1/
            ├── camera0/<timestamp_ns>.png -> euroc_data/seq01/mav0/cam0/data/...
            └── camera1/<timestamp_ns>.png -> euroc_data/seq01/mav0/cam1/data/...

The two cameras share one timestamp per frame, so a stereo pair is simply the
two images with the same file name. Only symlinks are created; no frame data is
copied.

Run:
    python3 scaradatum/convert_to_colmap.py seq01
    python3 scaradatum/convert_to_colmap.py --all
    python3 scaradatum/convert_to_colmap.py seq01 --stride 5   # quick subset

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EUROC_ROOT = PROJECT_ROOT / "euroc_data"
DATASET_ROOT = PROJECT_ROOT / "dataset_extracted"
COLMAP_ROOT = PROJECT_ROOT / "colmap_data"

IMAGE_ROOT = Path("images") / "rig1"
CAMERAS = ("camera0", "camera1")
EUROC_CAMERAS = ("cam0", "cam1")


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def resolve_path(path: Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def read_camera_csv(path: Path) -> list[str]:
    """Return the frame file names from a EuRoC ``data.csv`` in order."""
    names: list[str] = []
    with path.open(newline="") as handle:
        for row in csv.reader(handle):
            if not row or row[0].startswith("#"):
                continue
            if len(row) < 2:
                die(f"{path}: expected '#timestamp [ns],filename' rows")
            names.append(row[1].strip())
    if not names:
        die(f"{path}: no frames found")
    return names


def read_calibration(path: Path) -> dict:
    """Reduce the ZED calibration to the PINHOLE parameters COLMAP needs."""
    if not path.is_file():
        die(f"calibration file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    left = raw.get("left")
    if not left or "fx" not in left:
        die(f"{path}: unexpected calibration layout (missing left.fx)")
    right = raw.get("right", left)
    if any(left[key] != right[key] for key in ("fx", "fy", "cx", "cy")):
        die(
            f"{path}: left/right intrinsics differ; this converter assumes a "
            "rectified stereo pair with identical intrinsics"
        )
    baseline = raw.get("baseline_m")
    if baseline is None and "stereo_transform" in raw:
        baseline = raw["stereo_transform"]["translation_m"][0]
    if baseline is None:
        die(f"{path}: missing baseline_m")
    return {
        "camera_model": "PINHOLE",
        "camera_params": [float(left["fx"]), float(left["fy"]),
                          float(left["cx"]), float(left["cy"])],
        "width": int(left["width"]),
        "height": int(left["height"]),
        "baseline_m": float(baseline),
        "source": str(path.relative_to(PROJECT_ROOT)),
    }


def link_frames(src_dir: Path, dst_dir: Path, names: list[str], overwrite: bool) -> None:
    if dst_dir.exists():
        if not overwrite:
            existing = {p.name for p in dst_dir.glob("*.png")}
            if existing == set(names):
                print(f"  reusing {dst_dir} ({len(names)} frames)")
                return
            die(f"{dst_dir} exists with a different frame set; pass --overwrite")
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True)
    for name in names:
        src = src_dir / name
        if not src.is_file():
            die(f"missing frame: {src}")
        link = dst_dir / name
        os.symlink(os.path.relpath(src.resolve(), dst_dir.resolve()), link)
    print(f"  linked {len(names)} frames into {dst_dir}")


def build_sequence(seq: str, stride: int, overwrite: bool, colmap_root: Path) -> None:
    euroc_dir = EUROC_ROOT / seq
    calib_path = DATASET_ROOT / seq / "calibration.json"
    if not euroc_dir.is_dir():
        die(f"{euroc_dir} not found; run convert_to_euroc.py first")
    if not calib_path.is_file():
        die(f"{calib_path} not found")

    calib = read_calibration(calib_path)

    names0 = read_camera_csv(euroc_dir / "mav0" / "cam0" / "data.csv")
    names1 = read_camera_csv(euroc_dir / "mav0" / "cam1" / "data.csv")
    if names0 != names1:
        die(f"{seq}: cam0 and cam1 data.csv frame lists differ")
    if stride > 1:
        names0 = names0[::stride]
        names1 = names1[::stride]
    if len(names0) < 3:
        die(f"{seq}: need at least 3 frames, got {len(names0)}")

    out_dir = colmap_root / seq
    images_dir = out_dir / IMAGE_ROOT
    print(f"{seq}: {len(names0)} frames -> {images_dir}")

    for dst_cam, src_cam in zip(CAMERAS, EUROC_CAMERAS):
        link_frames(euroc_dir / "mav0" / src_cam / "data", images_dir / dst_cam,
                    names0, overwrite)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "calibration.json").write_text(
        json.dumps(calib, indent=2) + "\n", encoding="utf-8"
    )

    fx, fy, cx, cy = calib["camera_params"]
    print(f"  intrinsics: fx={fx:.3f} fy={fy:.3f} cx={cx:.3f} cy={cy:.3f}")
    print(f"  baseline:   {calib['baseline_m']:.6f} m")
    repo_name = Path(__file__).resolve().parent.name
    print(f"  next:       {repo_name}/run_colmap.sh {seq}")
    print()


def discover_sequences() -> list[str]:
    if not DATASET_ROOT.is_dir():
        die(f"{DATASET_ROOT} not found")
    seqs = sorted(p.name for p in DATASET_ROOT.glob("seq*") if p.is_dir())
    if not seqs:
        die(f"no sequences found in {DATASET_ROOT}")
    return seqs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("seqs", nargs="*", help="sequence names, e.g. seq01")
    parser.add_argument("--all", action="store_true", help="convert every dataset_extracted/seq*")
    parser.add_argument("--stride", type=int, default=1,
                        help="keep every Nth frame (default: 1, all frames)")
    parser.add_argument("--overwrite", action="store_true",
                        help="rebuild the image tree even if it is complete")
    parser.add_argument("--colmap-root", default=str(COLMAP_ROOT),
                        help="output root (default: colmap_data)")
    args = parser.parse_args()

    colmap_root = resolve_path(Path(args.colmap_root))
    if args.all:
        seqs = discover_sequences()
    else:
        seqs = args.seqs
    if not seqs:
        parser.error("pass one or more sequences or --all")
    if args.stride < 1:
        die("--stride must be at least 1")

    for seq in seqs:
        build_sequence(seq, args.stride, args.overwrite, colmap_root)


if __name__ == "__main__":
    main()
