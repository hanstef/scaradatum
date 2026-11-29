# scaradatum

Stereo trajectory estimation for the ZED X Mini dataset with ORB-SLAM3.

Sequences `seq01`-`seq10` ship a ground-truth `trajectory.txt` and are used for
validation only. `seq11`-`seq20` have no ground truth; their trajectories are the
deliverable (TUM, `timestamp_ms tx ty tz qx qy qz qw`, left-camera pose).

A third, offline pipeline uses **COLMAP 4.x** bundle adjustment over all frames
and both cameras, with the metric scale recovered from the 5 cm stereo baseline.
See [DOCUMENTATION.md](DOCUMENTATION.md#colmap-pipeline).

See [DOCUMENTATION.md](DOCUMENTATION.md) for script usage, flags, and the end-to-end workflow.

For the local synchronized video + 3D trajectory comparison demo, see [webapp/README.md](webapp/README.md).
The demo includes COLMAP and the two fused trajectories as additional layers for
`seq01` and `seq11`, plus a `/stats` page that ranks the configured
implementations (Basalt, ORB-SLAM3, COLMAP, the two fusion variants, and future
additions) per metric across `seq01`–`seq10`.

## Quick start

```bash
scaradatum/setup_orbslam3.sh                        # once: clone, patch and build
python3 scaradatum/generate_orbslam3_config.py --all
scaradatum/run_orbslam3.sh seq01 --stereo
python3 scaradatum/eval_all.py \
    --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 seq12
```

Validation result on `seq01`-`seq10`: 1.1-2.0 mm ATE (seq10 is an outlier at
8.9 mm), full table in [DOCUMENTATION.md](DOCUMENTATION.md#results).

COLMAP (global SfM, all 1202 images) reaches 1.73 mm on `seq01` and 8.29 mm on
`seq10`; it is an independent third estimate at the ORB-SLAM3 level, not a lower
error floor. Details in
[DOCUMENTATION.md](DOCUMENTATION.md#colmap-pipeline).

## COLMAP quick start (macOS)

The COLMAP path is self-contained: no Docker, no ORB-SLAM3 build, no GPU. It runs
SIFT extraction, matching and SfM on the CPU through `pycolmap`.

**Requirements:** macOS 14 (Sonoma) or newer on Apple Silicon. `pycolmap` 4.2.1
publishes `macosx_14_0_arm64` wheels only; Intel Macs must build COLMAP and
pycolmap from source (see Troubleshooting).

### 1. Clone and install the tools

```bash
git clone <repo-url> scaradatum
cd scaradatum

xcode-select --install        # only if git/python3 are missing
brew install uv ffmpeg
```

`uv` is used to provide Python 3.12 for the `pycolmap` wheel. Without
Homebrew, install it with `curl -LsSf https://astral.sh/uv/install.sh | sh`.
`ffmpeg` is only needed if you start from the ZED videos.

### 2. Get one sequence

Copy these two folders from the shared drive (or from the machine that prepared
the data):

```text
dataset_extracted/seq01/     # calibration.json, timestamps.csv, imu.csv, trajectory.txt
euroc_data/seq01/            # mav0/cam{0,1}/data/*.png (already extracted frames)
```

`convert_to_colmap.py` uses `dataset_extracted/seq01/calibration.json` and the
PNG frames in `euroc_data/seq01/`. If you only have the raw videos, run the
EuRoC converter once after `brew install ffmpeg`:

```bash
# edit SEQ_DIR and OUT_DIR at the top of convert_to_euroc.py for seq01
scaradatum/.venv-colmap/bin/python scaradatum/convert_to_euroc.py
```

### 3. Install the COLMAP environment (once)

```bash
chmod +x scaradatum/*.sh          # if the executable bit was lost
scaradatum/setup_colmap.sh
```

This creates `scaradatum/.venv-colmap/` with Python 3.12 and installs
`pycolmap`. With `uv` it downloads Python 3.12 if needed; without `uv` it falls
back to `python3 -m venv` and requires Python >= 3.10.

Use the venv Python for the stdlib helpers below: the macOS `python3` may be
3.9, which is too old for this repository.

### 4. Run COLMAP

```bash
scaradatum/.venv-colmap/bin/python scaradatum/convert_to_colmap.py seq01
scaradatum/run_colmap.sh seq01 --method global
```

Expected on an M-series Mac: roughly 10-20 minutes for 601 frames (530 s on a
16-core Linux CPU for `seq01`). The last lines should look like:

```text
mapping: ... s (global), 1202 images, ~23k points
scale: ...
trajectory: 601 poses, 2.655 m -> outputs/colmap/seq01/trajectory.txt
```

Outputs:

```text
outputs/colmap/seq01/
├── model/             # binary COLMAP model
├── sparse/            # raw mapper output (incremental method)
├── trajectory.txt     # TUM: timestamp_ms tx ty tz qx qy qz qw (metres)
└── stats.json         # registered images, points, reprojection error, scale
```

The metric TUM trajectory is consumed directly by the local web demo
(`outputs/colmap/{sequence}/trajectory.txt`); see
[webapp/README.md](webapp/README.md).

### 5. Check accuracy (seq01-seq10 only)

```bash
scaradatum/.venv-colmap/bin/python scaradatum/eval_traj.py \
    outputs/colmap/seq01/trajectory.txt \
    dataset_extracted/seq01/trajectory.txt --anchor 2
```

Expected for `seq01`: `ATE rmse: 1.733 mm`. If `dataset_extracted` is not
available, the EuRoC ground truth works too:
`euroc_data/seq01/mav0/state_groundtruth_estimate0/data.csv`.

### 6. Run all sequences

```bash
scaradatum/.venv-colmap/bin/python scaradatum/convert_to_colmap.py --all
scaradatum/run_colmap.sh --all --method global
scaradatum/.venv-colmap/bin/python scaradatum/eval_all.py \
    --est 'outputs/colmap/{seq}/trajectory.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
```

### Troubleshooting (macOS)

| Symptom | Fix |
|---|---|
| `No matching distribution found for pycolmap` | Python < 3.10, macOS < 14, or Intel Mac. Run `brew install uv`, delete `scaradatum/.venv-colmap`, and re-run `setup_colmap.sh` (it installs Python 3.12). On an Intel Mac, use a Linux machine/cloud runner or build COLMAP + pycolmap from source. |
| The wheel is still missing on an M-series Mac | Check `uname -m`; if it prints `x86_64` the shell is running under Rosetta. Use a native arm64 terminal (and an arm64 Homebrew, normally `/opt/homebrew`), then delete `scaradatum/.venv-colmap` and re-run `setup_colmap.sh`. |
| `error: Python 3.9... is too old` | `brew install uv` (recommended), or `brew install python@3.12` and run `PYTHON=python3.12 scaradatum/setup_colmap.sh`. |
| `ffmpeg was not found on PATH` | `brew install ffmpeg`. |
| `Permission denied` running a `*.sh` | `chmod +x scaradatum/*.sh`. |
| `Failed to read faiss index` | Do not pass `--vocab-tree`; the default uses long-range image pairs. |
| Too slow or low memory | `convert_to_colmap.py seq01 --stride 2`, or `--max-features 4000`. |
| `no such file: dataset_extracted/...` | Run from the repository root and keep `dataset_extracted/`, `euroc_data/` and `outputs/` next to `scaradatum/`. |

## Trajectory fusion

`fusion_traj.py` aligns the COLMAP, ORB-SLAM3 and Basalt camera trajectories to
COLMAP and writes two fused estimates:

```text
outputs/fusion/<sequence>/
├── weighted.txt          # COLMAP 0.35 / ORB-SLAM3 0.65
├── weighted_stats.json
├── robust_pair.txt       # 3-way consensus with medoid fallback
└── robust_pair_stats.json
```

Run it from the repository root with the `hackatum` environment:

```bash
conda run -n hackatum python3 fusion_traj.py seq01 seq11 --mode both
```

The equal-weight COLMAP/ORB comparison is:

```bash
conda run -n hackatum python3 fusion_traj.py seq01 seq11 \
    --mode weighted --weights colmap=0.50,orbslam3=0.50 --tag equal
```

The default weighted weights are the best fixed pair over `seq01`-`seq10`. The
robust mode uses a 4 mm agreement threshold, a 2.5 pairwise-distance ratio,
equal closest-pair averaging, and a medoid fallback. Both layers are included
in the local web demo; see [webapp/README.md](webapp/README.md#fusion-layers).

For `seq11`, ORB-SLAM3 is both an input and the configured reference, so the
fusion metrics there are circular. Use `seq01`-`seq10` for accuracy decisions.

## Submission export

`export_submission.py` validates the robust-fusion outputs against each
sequence's `timestamps.csv`, normalizes the first pose to identity, writes the
required TUM files, and builds the Task 1 archive. Run from the `scaradatum/`
repository root:

```bash
conda run -n hackatum python3 export_submission.py
```

Outputs:

```text
scaradatum/submission_task1_scaradatum/
├── seq11.txt
├── ...
└── seq20.txt

submission_task1_scaradatum.zip      # project root, ten files, no subfolders
submission_manifest.json             # checksums and frame validation
```

The ten `seq*.txt` files are committed. The zip and manifest are generated
locally and are not committed. Each trajectory has one pose per image frame,
timestamps copied from `dataset_extracted/<sequence>/timestamps.csv`, metric
translations, and unit `xyzw` quaternions. The first pose is normalized to
`0 0 0 0 0 0 1` by default; pass `--no-normalize-first` to keep the COLMAP
frame.
