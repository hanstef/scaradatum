#!/usr/bin/env python3
"""Run COLMAP on a prepared ZED stereo sequence and export a metric TUM file.

The pipeline is:

    features -> sequential + long-range + stereo matching -> incremental/global SfM
    -> scale from the 5 cm stereo baseline -> TUM

COLMAP recovers the scene up to an arbitrary scale. The stereo baseline is
known from the ZED calibration, so ``colmap_to_tum.py`` fixes the scale and
writes the left-camera trajectory in metres.

Preparation:
    python3 scaradatum/convert_to_colmap.py seq01     # symlinks + calibration
    scaradatum/setup_colmap.sh                        # once: venv + pycolmap

Run:
    scaradatum/run_colmap.sh seq01
    scaradatum/run_colmap.sh seq01 seq03 seq10
    scaradatum/run_colmap.sh --all --method global

Requires ``pycolmap`` and ``numpy`` (installed by setup_colmap.sh).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pycolmap

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from colmap_to_tum import export_trajectory, load_calibration  # noqa: E402

DEFAULT_COLMAP_ROOT = PROJECT_ROOT / "colmap_data"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "outputs" / "colmap"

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


def camera_dir(images_dir: Path, camera: str) -> Path:
    return images_dir / "rig1" / camera


def frame_names(images_dir: Path, camera: str) -> list[str]:
    directory = camera_dir(images_dir, camera)
    if not directory.is_dir():
        die(f"{directory} not found; run convert_to_colmap.py first")
    names = sorted(p.name for p in directory.glob("*.png"))
    if not names:
        die(f"{directory}: no PNG frames")
    return names


def build_pair_list(images_dir: Path, seq_dir: Path, overlap: int,
                    long_range: bool) -> tuple[Path, int]:
    """Write the stereo (and optional long-range) image pair list."""
    names0 = frame_names(images_dir, REFERENCE_CAMERA)
    names1 = frame_names(images_dir, OTHER_CAMERA)
    if names0 != names1:
        die("camera0 and camera1 contain different frame names")

    pairs: set[tuple[str, str]] = set()
    for name in names0:
        pairs.add((f"rig1/{REFERENCE_CAMERA}/{name}", f"rig1/{OTHER_CAMERA}/{name}"))

    if long_range:
        for camera in (REFERENCE_CAMERA, OTHER_CAMERA):
            prefix = f"rig1/{camera}/"
            for index in range(len(names0)):
                for step in (overlap, 2 * overlap, 4 * overlap,
                             8 * overlap, 16 * overlap, 32 * overlap):
                    other = index + step
                    if other < len(names0):
                        pairs.add((prefix + names0[index], prefix + names0[other]))

    pairs_path = seq_dir / "pairs.txt"
    with pairs_path.open("w", encoding="utf-8") as handle:
        for first, second in sorted(pairs):
            handle.write(f"{first} {second}\n")
    return pairs_path, len(pairs)


def extract_features(db_path: Path, images_dir: Path, calibration: dict,
                     args: argparse.Namespace) -> None:
    options = pycolmap.FeatureExtractionOptions()
    options.sift.max_num_features = args.max_features
    options.num_threads = args.threads
    params = ",".join(f"{value:.9f}" for value in calibration["camera_params"])
    reader = pycolmap.ImageReaderOptions(
        camera_model=calibration.get("camera_model", "PINHOLE"),
        camera_params=params,
    )
    pycolmap.extract_features(
        db_path, images_dir,
        camera_mode=pycolmap.CameraMode.PER_FOLDER,
        reader_options=reader,
        extraction_options=options,
    )


def match_features(db_path: Path, pairs_path: Path, args: argparse.Namespace,
                   vocab_tree: Path | None) -> None:
    matching = pycolmap.FeatureMatchingOptions()
    matching.num_threads = args.threads
    matching.rig_verification = False

    pairing = pycolmap.SequentialPairingOptions()
    pairing.overlap = args.overlap
    pairing.quadratic_overlap = True
    if vocab_tree is not None:
        pairing.loop_detection = True
        pairing.vocab_tree_path = str(vocab_tree)
        pairing.loop_detection_num_images = args.loop_images
        pairing.loop_detection_period = max(2, args.overlap // 2)
    try:
        pycolmap.match_sequential(db_path, matching_options=matching,
                                  pairing_options=pairing)
    except Exception as exc:  # noqa: BLE001 - fall back to long-range pairs
        if vocab_tree is None:
            raise
        warn(f"loop-detection matching failed ({exc}); retrying without it")
        pairing.loop_detection = False
        pycolmap.match_sequential(db_path, matching_options=matching,
                                  pairing_options=pairing)

    imported = pycolmap.ImportedPairingOptions()
    imported.match_list_path = str(pairs_path)
    pycolmap.match_image_pairs(db_path, matching_options=matching,
                               pairing_options=imported)


def run_incremental(db_path: Path, images_dir: Path, sparse_dir: Path,
                    args: argparse.Namespace) -> dict[int, pycolmap.Reconstruction]:
    options = pycolmap.IncrementalPipelineOptions()
    options.num_threads = args.threads
    options.min_num_matches = args.min_matches
    options.multiple_models = True
    options.ba_refine_focal_length = False
    options.ba_refine_extra_params = False
    options.ba_refine_principal_point = False
    options.mapper.abs_pose_refine_focal_length = False
    options.mapper.abs_pose_refine_extra_params = False
    options.mapper.init_min_tri_angle = args.init_min_tri_angle
    options.mapper.init_min_num_inliers = 50
    options.mapper.init_max_error = 6.0
    return pycolmap.incremental_mapping(db_path, images_dir, sparse_dir, options)


def run_global(db_path: Path, images_dir: Path, sparse_dir: Path,
               args: argparse.Namespace) -> dict[int, pycolmap.Reconstruction]:
    options = pycolmap.GlobalPipelineOptions()
    options.num_threads = args.threads
    options.min_num_matches = args.min_matches
    options.mapper.skip_retriangulation = args.skip_retriangulation
    bundle = options.mapper.bundle_adjustment
    bundle.refine_focal_length = False
    bundle.refine_extra_params = False
    bundle.refine_principal_point = False
    return pycolmap.global_mapping(db_path, images_dir, sparse_dir, options)


def best_model(models: dict[int, pycolmap.Reconstruction],
               expected_images: int) -> pycolmap.Reconstruction:
    if not models:
        die(
            "COLMAP produced no reconstruction. Check the matches and try "
            "--method global, a larger --overlap or a lower --init-min-tri-angle."
        )
    reconstruction = max(models.values(), key=lambda model: model.num_reg_images())
    if reconstruction.num_reg_images() < 0.5 * expected_images:
        warn(
            f"only {reconstruction.num_reg_images()} of {expected_images} images "
            f"were registered (models: {sorted(models)})"
        )
    return reconstruction


def process_sequence(seq: str, args: argparse.Namespace) -> dict:
    seq_dir = resolve_path(args.colmap_root) / seq
    images_dir = seq_dir / "images"
    calib_path = seq_dir / "calibration.json"
    out_dir = resolve_path(args.output_root) / seq
    db_path = seq_dir / "database.db"
    model_dir = out_dir / "model"
    sparse_dir = out_dir / "sparse"

    if not images_dir.is_dir():
        die(f"{images_dir} not found; run convert_to_colmap.py {seq} first")
    calibration = load_calibration(calib_path)
    expected_images = 2 * len(frame_names(images_dir, REFERENCE_CAMERA))
    print(f"{seq}: {expected_images // 2} frames, {expected_images} images")

    if args.overwrite:
        for path in (db_path, seq_dir / "pairs.txt"):
            if path.exists():
                path.unlink()
        if out_dir.exists():
            shutil.rmtree(out_dir)

    if not db_path.exists():
        started = time.time()
        extract_features(db_path, images_dir, calibration, args)
        print(f"  features: {time.time() - started:.1f} s")

    database = pycolmap.Database.open(db_path)
    matched = database.num_matched_image_pairs()
    database.close()
    if matched == 0 or args.rematch:
        pairs_path, pair_count = build_pair_list(
            images_dir, seq_dir, args.overlap, long_range=args.vocab_tree is None
        )
        started = time.time()
        match_features(db_path, pairs_path, args, args.vocab_tree)
        database = pycolmap.Database.open(db_path)
        matched = database.num_matched_image_pairs()
        database.close()
        print(f"  matching: {time.time() - started:.1f} s, "
              f"{pair_count} explicit pairs, {matched} matched pairs")
    else:
        print(f"  matching: reusing {matched} matched pairs in {db_path}")

    if model_dir.exists() and not (args.overwrite or args.remap):
        print(f"  mapping: reusing {model_dir}")
        reconstruction = pycolmap.Reconstruction(model_dir)
    else:
        if out_dir.exists() and (args.overwrite or args.remap):
            shutil.rmtree(out_dir)
        sparse_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()
        if args.method == "global":
            models = run_global(db_path, images_dir, sparse_dir, args)
        else:
            models = run_incremental(db_path, images_dir, sparse_dir, args)
        reconstruction = best_model(models, expected_images)
        model_dir = out_dir / "model"
        model_dir.mkdir(parents=True, exist_ok=True)
        reconstruction.write(model_dir)
        print(f"  mapping: {time.time() - started:.1f} s ({args.method}), "
              f"{reconstruction.num_reg_images()} images, "
              f"{reconstruction.num_points3D()} points")

    stats = export_trajectory(reconstruction, calibration,
                              out_dir / "trajectory.txt")
    stats.update({
        "sequence": seq,
        "method": args.method,
        "frames": expected_images // 2,
        "images": expected_images,
        "matched_pairs": matched,
        "model": str(model_dir),
    })
    (out_dir / "stats.json").write_text(json.dumps(stats, indent=2) + "\n",
                                        encoding="utf-8")
    print(f"  scale: {stats['scale_to_metres']:.6f} "
          f"(baseline {stats['model_baseline']:.6f} -> {stats['baseline_m']:.6f} m, "
          f"{100.0 * stats['baseline_relative_mad']:.2f} % MAD)")
    print(f"  trajectory: {stats['poses']} poses, {stats['path_length_m']:.3f} m -> "
          f"{stats['trajectory']}")
    return stats


def discover_sequences(colmap_root: Path) -> list[str]:
    if not colmap_root.is_dir():
        die(f"{colmap_root} not found; run convert_to_colmap.py --all first")
    seqs = sorted(p.name for p in colmap_root.glob("seq*")
                  if (p / "images").is_dir())
    if not seqs:
        die(f"no prepared sequences found in {colmap_root}")
    return seqs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("seqs", nargs="*", help="sequence names, e.g. seq01")
    parser.add_argument("--all", action="store_true", help="run every prepared sequence")
    parser.add_argument("--method", choices=("incremental", "global"),
                        default="incremental", help="SfM backend (default: incremental)")
    parser.add_argument("--colmap-root", default=str(DEFAULT_COLMAP_ROOT),
                        help="prepared image/database root (default: colmap_data)")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT),
                        help="output root (default: outputs/colmap)")
    parser.add_argument("--overwrite", action="store_true",
                        help="delete the database and previous model first")
    parser.add_argument("--rematch", action="store_true",
                        help="rerun matching, keep features")
    parser.add_argument("--remap", action="store_true",
                        help="rerun mapping, keep features/matches")
    parser.add_argument("--skip-retriangulation", action="store_true",
                        help="global method only: stop after rotation/positioning/BA")
    parser.add_argument("--max-features", type=int, default=6000,
                        help="SIFT features per image (default: 6000)")
    parser.add_argument("--overlap", type=int, default=15,
                        help="sequential matching overlap in frames (default: 15)")
    parser.add_argument("--loop-images", type=int, default=25,
                        help="loop-detection candidates per image (default: 25)")
    parser.add_argument("--vocab-tree", default="",
                        help="COLMAP-4 faiss vocabulary tree for loop detection "
                             "(default: off; long-range pairs are matched instead)")
    parser.add_argument("--no-loop-detection", action="store_true",
                        help="disable loop detection explicitly")
    parser.add_argument("--min-matches", type=int, default=15,
                        help="minimum verified matches per image pair (default: 15)")
    parser.add_argument("--init-min-tri-angle", type=float, default=4.0,
                        help="minimum triangulation angle for initialization, degrees")
    parser.add_argument("--threads", type=int, default=0,
                        help="worker threads (default: all cores)")
    args = parser.parse_args()

    args.colmap_root = resolve_path(Path(args.colmap_root))
    args.output_root = resolve_path(Path(args.output_root))
    args.threads = args.threads or (os.cpu_count() or 4)

    if args.no_loop_detection or not args.vocab_tree:
        args.vocab_tree = None
    else:
        vocab_tree = resolve_path(Path(args.vocab_tree))
        if not vocab_tree.is_file():
            die(f"vocabulary tree not found: {vocab_tree}")
        args.vocab_tree = vocab_tree

    seqs = discover_sequences(args.colmap_root) if args.all else args.seqs
    if not seqs:
        parser.error("pass one or more sequences or --all")

    results = []
    started = time.time()
    for seq in seqs:
        results.append(process_sequence(seq, args))
        print()

    print(f"done in {time.time() - started:.1f} s")
    print("seq     images  points   reproj[px]  poses  path[m]  scale")
    for stats in results:
        print(f"{stats['sequence']:<7} {stats['registered_images']:>6} "
              f"{stats['points']:>7} {stats['mean_reprojection_error_px']:>11.3f} "
              f"{stats['poses']:>6} {stats['path_length_m']:>8.3f} "
              f"{stats['scale_to_metres']:>7.4f}")


if __name__ == "__main__":
    main()
