#!/usr/bin/env python3
"""Build the Task 1 submission from robust-fusion trajectories.

The source trajectories are ``outputs/fusion/<sequence>/robust_pair.txt``.
Each one is validated against ``dataset_extracted/<sequence>/timestamps.csv``
and converted to the required submission TUM format::

    timestamp_ms tx ty tz qx qy qz qw

By default the trajectory is rigidly normalized so its first pose is the
identity.  This removes the arbitrary COLMAP world origin without changing the
relative motion.  Use ``--no-normalize-first`` to keep the raw COLMAP frame.

The script writes ``submission_task1_<team>/seq11.txt`` ... ``seq20.txt`` and a
zip archive with those ten files at its root.  It also writes a manifest with
frame counts, checksums and fusion branch diagnostics.

Run from the repository root with the ``hackatum`` environment::

    conda run -n hackatum python3 export_submission.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
DEFAULT_SEQUENCES = tuple(f"seq{i:02d}" for i in range(11, 21))
DEFAULT_TEAM = "scaradatum"


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def repo_path(path: Path | str) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else SCRIPT_DIR / path


def project_path(path: Path | str) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def read_timestamps(path: Path) -> np.ndarray:
    """Read the first column of a timestamps CSV, skipping its header."""
    if not path.is_file():
        die(f"timestamps file not found: {path}")
    values: list[float] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        token = line.split(",", 1)[0].strip()
        try:
            value = float(token)
        except ValueError:
            if line_number == 1:
                continue
            die(f"{path}:{line_number}: cannot parse timestamp {token!r}")
        if not np.isfinite(value):
            die(f"{path}:{line_number}: timestamp is not finite")
        values.append(value)
    if len(values) < 3:
        die(f"{path}: expected at least 3 timestamps, found {len(values)}")
    timestamps = np.asarray(values, dtype=float)
    if np.any(np.diff(timestamps) <= 0.0):
        die(f"{path}: timestamps are not strictly increasing")
    return timestamps


def read_tum(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read a TUM file and return timestamps, positions and xyzw quaternions."""
    if not path.is_file():
        die(f"trajectory not found: {path}")
    try:
        data = np.loadtxt(path, comments="#", ndmin=2)
    except ValueError as exc:
        die(f"cannot parse {path}: {exc}")
    if data.ndim != 2 or data.shape[1] != 8:
        die(f"{path}: expected 8 columns, got {data.shape}")
    timestamps = data[:, 0]
    positions = data[:, 1:4]
    quats = data[:, 4:8]
    if not np.isfinite(data).all():
        die(f"{path}: contains non-finite values")
    if len(timestamps) < 3:
        die(f"{path}: expected at least 3 poses, found {len(timestamps)}")
    if np.any(np.diff(timestamps) <= 0.0):
        die(f"{path}: timestamps are not strictly increasing")
    norms = np.linalg.norm(quats, axis=1)
    if np.any(norms < 1e-12):
        die(f"{path}: contains a zero-norm quaternion")
    if np.max(np.abs(norms - 1.0)) > 1e-5:
        die(
            f"{path}: quaternions are not unit length "
            f"(max error {np.max(np.abs(norms - 1.0)):.2e})"
        )
    return timestamps, positions, quats


def normalize_first_pose(
    positions: np.ndarray, quats: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Apply T0^-1 to every pose, putting the first pose at the origin."""
    first_rotation = R.from_quat(quats[0]).as_matrix()
    positions = (positions - positions[0]) @ first_rotation
    rotations = R.from_quat(quats).as_matrix()
    normalized_rotations = np.einsum("ij,njk->nik", first_rotation.T, rotations)
    normalized_quats = R.from_matrix(normalized_rotations).as_quat()
    normalized_quats[normalized_quats[:, 3] < 0.0] *= -1.0
    positions[0] = 0.0
    normalized_quats[0] = np.array([0.0, 0.0, 0.0, 1.0])
    return positions, normalized_quats


def write_tum(
    path: Path, timestamps: np.ndarray, positions: np.ndarray, quats: np.ndarray
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for timestamp, position, quat in zip(timestamps, positions, quats):
            handle.write(
                "%.3f %.7f %.7f %.7f %.7f %.7f %.7f %.7f\n"
                % (
                    timestamp,
                    position[0],
                    position[1],
                    position[2],
                    quat[0],
                    quat[1],
                    quat[2],
                    quat[3],
                )
            )


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_output(
    path: Path,
    expected_timestamps: np.ndarray,
    expected_frames: int,
    require_identity: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    timestamps, positions, quats = read_tum(path)
    if len(timestamps) != expected_frames:
        die(
            f"{path}: expected {expected_frames} frames from timestamps.csv, "
            f"found {len(timestamps)}"
        )
    if len(timestamps) != len(expected_timestamps):
        die(f"{path}: internal timestamp-count mismatch")
    if not np.allclose(timestamps, expected_timestamps, rtol=0.0, atol=1e-6):
        mismatch = int(np.argmax(np.abs(timestamps - expected_timestamps)))
        die(
            f"{path}: timestamp mismatch at row {mismatch}: "
            f"{timestamps[mismatch]} vs {expected_timestamps[mismatch]}"
        )
    if not np.all(np.isfinite(positions)) or not np.all(np.isfinite(quats)):
        die(f"{path}: output contains non-finite values")
    if require_identity:
        if not np.allclose(positions[0], 0.0, rtol=0.0, atol=1e-9):
            die(f"{path}: first position is not zero: {positions[0]}")
        if not np.allclose(quats[0], np.array([0.0, 0.0, 0.0, 1.0]), atol=1e-9):
            die(f"{path}: first quaternion is not identity: {quats[0]}")
    norms = np.linalg.norm(quats, axis=1)
    max_norm_error = float(np.max(np.abs(norms - 1.0)))
    if max_norm_error > 1e-6:
        die(f"{path}: quaternion norm error too large: {max_norm_error}")
    return timestamps, positions, quats


def fusion_details(fusion_root: Path, sequence: str) -> dict:
    stats_path = fusion_root / sequence / "robust_pair_stats.json"
    if not stats_path.is_file():
        return {}
    try:
        details = json.loads(stats_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"cannot parse {stats_path}: {exc}")
    return details.get("fusion", {})


def build_zip(files: list[Path], zip_path: Path) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = zip_path.with_name(zip_path.name + ".tmp")
    if temporary.exists():
        temporary.unlink()
    with zipfile.ZipFile(
        temporary, "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for path in files:
            archive.write(path, arcname=path.name)
    temporary.replace(zip_path)

    expected = [path.name for path in files]
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        if names != expected:
            die(f"{zip_path}: unexpected archive contents: {names}")
        if any(name.endswith("/") for name in names):
            die(f"{zip_path}: archive contains directories")
        bad = archive.testzip()
        if bad is not None:
            die(f"{zip_path}: corrupted entry {bad}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create the Task 1 submission from robust-fusion trajectories."
    )
    parser.add_argument(
        "--sequences",
        nargs="+",
        default=list(DEFAULT_SEQUENCES),
        help="sequences to export (default: seq11 ... seq20)",
    )
    parser.add_argument(
        "--team-name",
        default=DEFAULT_TEAM,
        help=f"team name used in the directory/zip name (default: {DEFAULT_TEAM})",
    )
    parser.add_argument(
        "--fusion-root",
        default=str(PROJECT_ROOT / "outputs" / "fusion"),
        help="root containing <sequence>/robust_pair.txt",
    )
    parser.add_argument(
        "--timestamps-root",
        default=str(PROJECT_ROOT / "dataset_extracted"),
        help="root containing <sequence>/timestamps.csv",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="output directory (default: submission_task1_<team>)",
    )
    parser.add_argument(
        "--zip",
        default=None,
        help="zip path (default: project-root submission_task1_<team>.zip)",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help="manifest path (default: project-root submission_manifest.json)",
    )
    parser.add_argument(
        "--no-normalize-first",
        action="store_false",
        dest="normalize_first",
        help="keep the raw COLMAP frame instead of normalizing the first pose",
    )
    parser.add_argument(
        "--skip-zip",
        action="store_true",
        help="write the TUM files without creating the zip archive",
    )
    args = parser.parse_args()

    team_name = args.team_name.strip()
    if not team_name:
        die("team name cannot be empty")
    if "/" in team_name or "\\" in team_name:
        die("team name cannot contain path separators")

    fusion_root = project_path(args.fusion_root)
    timestamps_root = project_path(args.timestamps_root)
    out_dir = (
        repo_path(args.out_dir)
        if args.out_dir
        else SCRIPT_DIR / f"submission_task1_{team_name}"
    )
    zip_path = (
        project_path(args.zip)
        if args.zip
        else PROJECT_ROOT / f"submission_task1_{team_name}.zip"
    )
    manifest_path = (
        project_path(args.manifest)
        if args.manifest
        else PROJECT_ROOT / "submission_manifest.json"
    )

    records: list[dict] = []
    files: list[Path] = []
    for sequence in args.sequences:
        source = fusion_root / sequence / "robust_pair.txt"
        timestamps_csv = timestamps_root / sequence / "timestamps.csv"
        expected_timestamps = read_timestamps(timestamps_csv)
        timestamps, positions, quats = read_tum(source)
        if len(timestamps) != len(expected_timestamps):
            die(
                f"{source}: {len(timestamps)} poses but timestamps.csv has "
                f"{len(expected_timestamps)} frames"
            )
        if not np.allclose(
            timestamps, expected_timestamps, rtol=0.0, atol=1e-6
        ):
            mismatch = int(np.argmax(np.abs(timestamps - expected_timestamps)))
            die(
                f"{source}: timestamp mismatch at row {mismatch}: "
                f"{timestamps[mismatch]} vs {expected_timestamps[mismatch]}"
            )

        if args.normalize_first:
            positions, quats = normalize_first_pose(positions, quats)
        else:
            positions = positions.copy()
            quats = quats.copy()

        output_path = out_dir / f"{sequence}.txt"
        write_tum(output_path, timestamps, positions, quats)
        timestamps, positions, quats = validate_output(
            output_path,
            expected_timestamps,
            len(expected_timestamps),
            require_identity=args.normalize_first,
        )
        norm_error = float(
            np.max(np.abs(np.linalg.norm(quats, axis=1) - 1.0))
        )
        records.append(
            {
                "sequence": sequence,
                "frames": int(len(timestamps)),
                "first_timestamp_ms": float(timestamps[0]),
                "last_timestamp_ms": float(timestamps[-1]),
                "sha256": file_sha256(output_path),
                "max_quaternion_norm_error": norm_error,
                "first_pose_identity": bool(args.normalize_first),
                "fusion": fusion_details(fusion_root, sequence),
            }
        )
        files.append(output_path)
        print(
            f"{sequence}: {len(timestamps)} frames, "
            f"{timestamps[0]:.3f} .. {timestamps[-1]:.3f} ms -> {output_path}"
        )

    if not args.skip_zip:
        build_zip(files, zip_path)
        print(f"zip: {zip_path} ({len(files)} files)")

    manifest = {
        "team_name": team_name,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "normalize_first_pose": bool(args.normalize_first),
        "zip": None if args.skip_zip else str(zip_path),
        "files": records,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"manifest: {manifest_path}")


if __name__ == "__main__":
    main()