# Script Documentation

This repository estimates the trajectory of a ZED X Mini stereo sequence with
**ORB-SLAM3** and validates it against the supplied ground truth. Basalt VIO was
evaluated as an alternative and as a fusion partner; for these recordings stereo
ORB-SLAM3 is stronger on every sequence, so the Basalt path is optional. A third,
offline **COLMAP** pipeline provides an independent global-bundle-adjustment
estimate over every frame and both cameras, with the metric scale fixed by the
5 cm stereo baseline.

| Script | Purpose |
|---|---|
| `convert_to_euroc.py` | Convert a ZED stereo sequence into the EuRoC layout (PNG frames + IMU + GT). |
| `generate_orbslam3_config.py` | Generate the ORB-SLAM3 settings YAML and `times.txt` per sequence. |
| `setup_orbslam3.sh` | Clone, patch and build ORB-SLAM3 inside the docker image (once). |
| `run_orbslam3.sh` | Run ORB-SLAM3 on one or more sequences. |
| `orbslam3_to_tum.py` | Convert ORB-SLAM3 output (ns) into the deliverable TUM format (ms). |
| `eval_traj.py` | ATE of one estimate against ground truth (SE(3) alignment, no scale). |
| `eval_all.py` | ATE table over `seq01`-`seq10`. |
| `convert_basalt_trajectory.py` | *Optional:* convert Basalt's `trajectory.csv` into TUM-style camera/IMU trajectories. |
| `visualize_trajectory.py` | Compare trajectories against a reference, compute errors, and plot them. |
| `export_web_data.py` | Export reference-aligned trajectories, metrics, and the video proxy for the local web demo. |
| `export_stats.py` | Aggregate per-sequence metrics across implementations for the webapp stats page. |
| `convert_to_colmap.py` | Build the COLMAP rig image tree (`colmap_data/`) and calibration. |
| `setup_colmap.sh` | Create the `pycolmap` environment (once). |
| `run_colmap.py` | COLMAP SfM: features, matching, mapping and metric TUM export. |
| `run_colmap.sh` | Wrapper that runs `run_colmap.py` inside `.venv-colmap/`. |
| `colmap_to_tum.py` | Convert a COLMAP model to metric TUM using the stereo baseline. |
| `fusion_traj.py` | Late fusion of COLMAP/ORB-SLAM3/Basalt trajectories (weighted or robust-pair). |
| `export_submission.py` | Validate robust fusion against `timestamps.csv` and build the Task 1 submission files/zip. |

The scripts live in `scaradatum/`. The data folders (`dataset_extracted/`,
`euroc_data/`, `orbslam3_data/`, `outputs/`, `deliveries/`, `results/`) live at
the project root, i.e. the parent directory of `scaradatum/`. The scripts resolve
relative paths against that project root, so they can be run from either the
project root or `scaradatum/`.

## Quick start

This is the short path; every step is documented in detail below. Commands are
run from the project root (the parent directory of `scaradatum/`). See
[Prerequisites](#prerequisites) for the full tool list.

### ORB-SLAM3 (main pipeline)

```bash
scaradatum/setup_orbslam3.sh                        # once: clone, patch and build
python3 scaradatum/generate_orbslam3_config.py --all
scaradatum/run_orbslam3.sh seq01 --stereo
python3 scaradatum/eval_all.py \
    --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 seq12
```

Validation result on `seq01`-`seq10`: 1.1-2.0 mm ATE (`seq10` is an outlier at
8.9 mm); full table in [Results](#results).

### COLMAP (offline, no Docker)

The COLMAP path is self-contained: no Docker, no ORB-SLAM3 build, no GPU. It runs
SIFT extraction, matching and SfM on the CPU through `pycolmap`.

**Requirements:** macOS 14 (Sonoma) or newer on Apple Silicon. `pycolmap` 4.2.1
publishes `macosx_14_0_arm64` wheels only; Intel Macs must build COLMAP and
pycolmap from source (see [macOS troubleshooting](#macos-troubleshooting)).

#### 1. Clone and install the tools

```bash
git clone <repo-url> scaradatum
xcode-select --install        # only if git/python3 are missing
brew install uv ffmpeg
```

`uv` is used to provide Python 3.12 for the `pycolmap` wheel. Without Homebrew,
install it with `curl -LsSf https://astral.sh/uv/install.sh | sh`. `ffmpeg` is
only needed if you start from the ZED videos.

#### 2. Get one sequence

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

#### 3. Install the COLMAP environment (once)

```bash
chmod +x scaradatum/*.sh          # if the executable bit was lost
scaradatum/setup_colmap.sh
```

This creates `scaradatum/.venv-colmap/` with Python 3.12 and installs `pycolmap`.
With `uv` it downloads Python 3.12 if needed; without `uv` it falls back to
`python3 -m venv` and requires Python >= 3.10.

Use the venv Python for the stdlib helpers below: the macOS `python3` may be 3.9,
which is too old for this repository.

#### 4. Run COLMAP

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

#### 5. Check accuracy (seq01-seq10 only)

```bash
scaradatum/.venv-colmap/bin/python scaradatum/eval_traj.py \
    outputs/colmap/seq01/trajectory.txt \
    dataset_extracted/seq01/trajectory.txt --anchor 2
```

Expected for `seq01`: `ATE rmse: 1.733 mm`. If `dataset_extracted` is not
available, the EuRoC ground truth works too:
`euroc_data/seq01/mav0/state_groundtruth_estimate0/data.csv`.

#### 6. Run all sequences

```bash
scaradatum/.venv-colmap/bin/python scaradatum/convert_to_colmap.py --all
scaradatum/run_colmap.sh --all --method global
scaradatum/.venv-colmap/bin/python scaradatum/eval_all.py \
    --est 'outputs/colmap/{seq}/trajectory.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
```

#### macOS troubleshooting

| Symptom | Fix |
|---|---|
| `No matching distribution found for pycolmap` | Python < 3.10, macOS < 14, or Intel Mac. Run `brew install uv`, delete `scaradatum/.venv-colmap`, and re-run `setup_colmap.sh` (it installs Python 3.12). On an Intel Mac, use a Linux machine/cloud runner or build COLMAP + pycolmap from source. |
| The wheel is still missing on an M-series Mac | Check `uname -m`; if it prints `x86_64` the shell is running under Rosetta. Use a native arm64 terminal (and an arm64 Homebrew, normally `/opt/homebrew`), then delete `scaradatum/.venv-colmap` and re-run `setup_colmap.sh`. |
| `error: Python 3.9... is too old` | `brew install uv` (recommended), or `brew install python@3.12` and run `PYTHON=python3.12 scaradatum/setup_colmap.sh`. |
| `ffmpeg was not found on PATH` | `brew install ffmpeg`. |
| `Permission denied` running a `*.sh` | `chmod +x scaradatum/*.sh`. |
| `Failed to read faiss index` | Do not pass `--vocab-tree`; the default uses long-range image pairs. |
| Too slow or low memory | `convert_to_colmap.py seq01 --stride 2`, or `--max-features 4000`. |
| `no such file: dataset_extracted/...` | Run from the project root and keep `dataset_extracted/`, `euroc_data/` and `outputs/` next to `scaradatum/`. |

### Fused trajectories

```bash
conda run -n hackatum python3 scaradatum/fusion_traj.py seq01 seq11 --mode both
```

The equal-weight COLMAP/ORB comparison:

```bash
conda run -n hackatum python3 scaradatum/fusion_traj.py seq01 seq11 \
    --mode weighted --weights colmap=0.50,orbslam3=0.50 --tag equal
```

Outputs land in `outputs/fusion/<sequence>/` (`weighted.txt`, `robust_pair.txt`
and their stats JSON). See [Trajectory fusion](#trajectory-fusion).

### Web demo

The default configs also include COLMAP and fused layers, so generate
`outputs/colmap/<sequence>/trajectory.txt`,
`outputs/fusion/<sequence>/weighted.txt`, and
`outputs/fusion/<sequence>/robust_pair.txt` first with the COLMAP and fusion
quick starts above (or remove those entries temporarily).

```bash
conda activate hackatum
python3 scaradatum/export_web_data.py --config scaradatum/webapp/demo.config.json
python3 scaradatum/export_web_data.py --config scaradatum/webapp/demo.seq11.config.json
python3 scaradatum/export_stats.py --config scaradatum/webapp/stats.config.json

cd scaradatum/webapp
npm install
npm run dev
```

Open `http://localhost:3000` for the viewer and `http://localhost:3000/stats`
for the implementation leaderboard. See [Local web demo](#local-web-demo).

## Table of contents

- [Quick start](#quick-start)
- [Project layout](#project-layout)
- [Prerequisites](#prerequisites)
- [End-to-end workflow](#end-to-end-workflow)
- [convert_to_euroc.py](#convert_to_eurocpy)
- [generate_orbslam3_config.py](#generate_orbslam3_configpy)
- [setup_orbslam3.sh](#setup_orbslam3sh)
- [run_orbslam3.sh](#run_orbslam3sh)
- [orbslam3_to_tum.py](#orbslam3_to_tumpy)
- [eval_traj.py and eval_all.py](#eval_trajpy-and-eval_allpy)
- [Results](#results)
- [COLMAP pipeline](#colmap-pipeline)
- [Trajectory fusion](#trajectory-fusion)
- [Submission export](#submission-export)
- [convert_basalt_trajectory.py](#convert_basalt_trajectorypy)
- [visualize_trajectory.py](#visualize_trajectorypy)
- [Metric definitions](#metric-definitions)
- [Error CSV format](#error-csv-format)
- [Troubleshooting](#troubleshooting)
- [Using another sequence](#using-another-sequence)
- [External Basalt VIO step](#external-basalt-vio-step)
- [Local web demo](#local-web-demo)

## Project layout

```text
project/
├── dataset_extracted/
│   └── seq01/                  # input ZED sequence
│       ├── calibration.json
│       ├── timestamps.csv
│       ├── imu.csv
│       ├── left.mp4
│       ├── right.mp4
│       └── trajectory.txt      # ground truth, seq01-seq10 only
├── euroc_data/
│   └── seq01/                  # EuRoC layout consumed by ORB-SLAM3 and Basalt
│       ├── basalt_calib.json
│       └── mav0/
│           ├── cam0/{data.csv,data/*.png}
│           ├── cam1/{data.csv,data/*.png}
│           ├── imu0/data.csv
│           └── state_groundtruth_estimate0/data.csv
├── colmap_data/
│   └── seq01/
│       ├── calibration.json     # PINHOLE intrinsics + 5 cm baseline
│       ├── pairs.txt            # explicit stereo/long-range image pairs
│       ├── database.db          # COLMAP features + matches
│       └── images/rig1/camera{0,1}/<timestamp_ns>.png -> ../../euroc_data/...
├── orbslam3_data/
│   └── seq01/
│       ├── ZEDX.yaml           # ORB-SLAM3 settings
│       ├── times.txt           # one ns timestamp per line
│       └── mav0/               # only with --uniform-imu (cam0/cam1 are symlinks)
├── outputs/
│   └── orbslam3/
│       └── seq01-stereo/
│           ├── f_seq01-stereo.txt    # one pose per frame (TUM, ns)
│           └── kf_seq01-stereo.txt   # keyframes only
│   └── colmap/
│       └── seq01/
│           ├── model/               # binary model exported from the pipeline
│           ├── sparse/              # raw mapper output (incremental runs)
│           ├── trajectory.txt       # metric TUM, ms (left camera)
│           └── stats.json           # registered images, scale, path length
├── deliveries/
│   └── seq11.txt               # deliverable (TUM, ms)
├── results/                    # optional Basalt output
│   └── seq01/
│       ├── trajectory.csv
│       ├── trajectory.txt
│       └── trajectory_raw.txt
├── ORB_SLAM3/                  # vendored source + binaries (not in git)
└── scaradatum/                 # git repository
    ├── README.md
    ├── DOCUMENTATION.md
    ├── convert_to_euroc.py
    ├── generate_orbslam3_config.py
    ├── setup_orbslam3.sh
    ├── run_orbslam3.sh
    ├── orbslam3_to_tum.py
    ├── eval_traj.py
    ├── eval_all.py
    ├── convert_basalt_trajectory.py
    ├── visualize_trajectory.py
    ├── export_web_data.py
    ├── export_stats.py
    ├── convert_to_colmap.py
    ├── setup_colmap.sh
    ├── run_colmap.py
    ├── run_colmap.sh
    ├── colmap_to_tum.py
    └── webapp/                 # local Next.js viewer and stats page
```

The `euroc_data` folder is the EuRoC-layout dataset consumed by ORB-SLAM3 and by
Basalt. The calibration file is still called `basalt_calib.json` because it is
Basalt's calibration format; only the parent folder is named `euroc_data`.

## Prerequisites

- Python 3.10+.
- `docker` for ORB-SLAM3 (the image `jahaniam/orbslam3:ubuntu20_noetic_cpu` is
  pulled once by `setup_orbslam3.sh`).
- `ffmpeg` on `PATH` for `convert_to_euroc.py`.
- All ORB-SLAM3 scripts (`generate_orbslam3_config.py`, `run_orbslam3.sh`,
  `orbslam3_to_tum.py`, `eval_traj.py`, `eval_all.py`) use the Python standard
  library only - no numpy, no evo.
- `visualize_trajectory.py` needs `numpy`, `scipy`, `matplotlib`. The project
  uses the `hackatum` conda environment:

  ```bash
  conda activate hackatum
  ```

- `webapp/`: Node.js 20+ and npm.
- COLMAP pipeline: `scaradatum/setup_colmap.sh` creates `.venv-colmap/` and
  installs `pycolmap` (CPU; no CUDA required). With `uv` it provides Python 3.12
  automatically. The 4.2.1 wheels are `macosx_14_0_arm64` only, so macOS needs
  14+ on Apple Silicon; Intel Macs need a source build. The legacy vocabulary
  trees from the COLMAP website are flann-based and incompatible with COLMAP
  4.x, so loop closure is implemented with long-range image pairs instead.
- *Optional:* the external Basalt VIO binary (`basalt_vio`) for the Basalt path;
  it is not part of this repository.

## End-to-end workflow

```text
dataset_extracted/seq01              ZED raw: left/right.mp4, calibration.json,
      │                              timestamps.csv, imu.csv, trajectory.txt
      │  python3 scaradatum/convert_to_euroc.py
      ▼
euroc_data/seq01/mav0/cam{0,1}/data/<ts_ns>.png     (+ imu0, GT CSV)
      │
      │  python3 scaradatum/generate_orbslam3_config.py --all
      ▼
orbslam3_data/seq01/{ZEDX.yaml,times.txt}
      │
      │  scaradatum/setup_orbslam3.sh          (once: clone, patch, build)
      │  scaradatum/run_orbslam3.sh seq01 --stereo
      ▼
outputs/orbslam3/seq01-stereo/f_seq01-stereo.txt   (TUM, ns, left camera)
      │
      ├─ python3 scaradatum/eval_all.py ...        -> ATE table (seq01-seq10)
      │
      └─ python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 ...
                ▼
         deliveries/seq11.txt                      (TUM, ms - the deliverable)
```

Optional Basalt branch (only if you want to compare against a VIO):

```text
euroc_data/seq01
      │  basalt_vio (external)
      ▼
results/seq01/trajectory.csv
      │  python3 scaradatum/convert_basalt_trajectory.py
      ▼
results/seq01/trajectory{,_raw}.txt
      │  python3 scaradatum/visualize_trajectory.py
      ▼
3D comparison, error plots, optional metrics/histograms/CSVs
```

COLMAP branch (offline global bundle adjustment, metric scale from the stereo baseline):

```text
euroc_data/seq01
      │  python3 scaradatum/convert_to_colmap.py seq01
      ▼
colmap_data/seq01/{calibration.json, images/rig1/camera{0,1}/..., pairs.txt}
      │  scaradatum/setup_colmap.sh          (once: venv + pycolmap)
      │  scaradatum/run_colmap.sh seq01
      ▼
outputs/colmap/seq01/{model/, sparse/0/, trajectory.txt, stats.json}
      │  python3 scaradatum/eval_traj.py outputs/colmap/seq01/trajectory.txt \
      │        dataset_extracted/seq01/trajectory.txt --anchor 2
      ▼
ATE / drift; add it to webapp/demo.config.json (viewer) and webapp/stats.config.json (stats)
```

## `convert_to_euroc.py`

Converts a ZED stereo sequence into the EuRoC layout consumed by ORB-SLAM3 and by
Basalt. Two constraints come from ORB-SLAM3 and are not optional: frames stay
**PNG** (the extension is hardcoded) and are named by their nanosecond timestamp,
which must match the corresponding line in `times.txt` exactly.

### Run

```bash
python3 scaradatum/convert_to_euroc.py
```

### Command-line flags

**This script has no command-line flags.** It is configured by editing the constants at the top of the file. All paths are resolved against the project root.

### Configuration constants

| Constant | Default | Description |
|---|---|---|
| `SEQ_DIR` | `dataset_extracted/seq01` | Input sequence directory. |
| `OUT_DIR` | `euroc_data/seq01` | Output EuRoC directory. |
| `IMAGE_FORMAT` | `"png"` | Output frame format: `"png"` or `"jpg"`. |
| `JPEG_QUALITY` | `2` | `ffmpeg -q:v` value; only used for `"jpg"`. |
| `OVERWRITE` | `True` | If `False` and `mav0` already exists, abort instead of deleting it. |
| `GT_IS_CAMERA_POSE` | `True` | Treat input `trajectory.txt` as left-camera pose and convert it to IMU pose. Set `False` if the GT is already an IMU pose. |
| `BASALT_CAMERA_TYPE` | `"pinhole"` | Basalt camera model. `"pinhole"` is exact for the rectified ZED images; `"pinhole-radtan8"` is also supported by the installed Basalt binary. |
| `ACCEL_NOISE_STD` | `0.016` | Accelerometer noise standard deviation. |
| `GYRO_NOISE_STD` | `0.000282` | Gyroscope noise standard deviation. |
| `ACCEL_BIAS_STD` | `0.001` | Accelerometer bias random walk. |
| `GYRO_BIAS_STD` | `0.0001` | Gyroscope bias random walk. |
| `VIGNETTE_KNOTS` | `15` | Number of knots in the identity vignetting spline. |
| `VIGNETTE_DT_NS` | `50_000_000_000` | Vignetting spline knot spacing in nanoseconds. |

### Inputs

The input directory must contain:

| File | Description |
|---|---|
| `calibration.json` | ZED calibration (left/right intrinsics, resolution, baseline, IMU-to-left-camera transform). |
| `timestamps.csv` | Image timestamps; header `timestamp_ms`. |
| `imu.csv` | IMU samples; header `timestamp_ms,ax,ay,az,gx,gy,gz`. Gyroscope values are in **deg/s**. |
| `left.mp4` | Left camera video. |
| `right.mp4` | Right camera video. |
| `trajectory.txt` | Optional ground truth in TUM-like format: `timestamp_ms tx ty tz qx qy qz qw`. |

### Outputs

```text
euroc_data/seq01/
├── basalt_calib.json
└── mav0/
    ├── cam0/
    │   ├── data.csv
    │   └── data/<timestamp_ns>.png
    ├── cam1/
    │   ├── data.csv
    │   └── data/<timestamp_ns>.png
    ├── imu0/
    │   └── data.csv
    └── state_groundtruth_estimate0/
        └── data.csv              # only if trajectory.txt exists
```

- Frames are extracted with `ffmpeg` as grayscale images, named by timestamp in nanoseconds.
- `cam0`/`cam1` `data.csv` use the EuRoC header `#timestamp [ns],filename`.
- `imu0/data.csv` uses the EuRoC IMU header; gyroscope values are converted from deg/s to rad/s.
- `state_groundtruth_estimate0/data.csv` is written only when `trajectory.txt` exists. With `GT_IS_CAMERA_POSE=True`, the left-camera pose is converted to the IMU pose using `T_i_c0`.
- `basalt_calib.json` contains `T_imu_cam`, intrinsics, resolution, IMU noise parameters, and an identity vignetting spline.

### Behavior and validation

- Checks that all required input files exist.
- Requires at least two image timestamps and strictly increasing timestamps in `timestamps.csv` and `imu.csv`.
- Warns if the first IMU sample is after the first image, or the last IMU sample is before the last image.
- Warns if `trajectory.txt` has a different number of rows than `timestamps.csv`.
- Requires the number of extracted frames to match the number of timestamps.
- If `mav0` exists:
  - `OVERWRITE=True`: removes `mav0` and rebuilds it.
  - `OVERWRITE=False`: aborts.
- `basalt_calib.json` is rewritten each run.
- At the end, prints a summary (frames, IMU rate, GT yes/no, `T_i_c0`, baseline) and the Basalt arguments:

  ```text
  --dataset-path <OUT_DIR>
  --cam-calib  <OUT_DIR>/basalt_calib.json
  ```

### Example

```bash
# 1. edit SEQ_DIR / OUT_DIR at the top of the script if needed
python3 scaradatum/convert_to_euroc.py
```

## `generate_orbslam3_config.py`

Writes the ORB-SLAM3 settings per sequence: the YAML with
intrinsics/extrinsics/ORB parameters and the `times.txt` timestamp list.

### Run

```bash
python3 scaradatum/generate_orbslam3_config.py --all
python3 scaradatum/generate_orbslam3_config.py seq01 seq02 --uniform-imu
```

### Flags

| Flag | Default | Description |
|---|---|---|
| `seqs` | — | Sequence names (positional). |
| `--all` | off | Process every `dataset_extracted/seq*`. |
| `--uniform-imu` | off | Also build `orbslam3_data/<seq>/mav0/` with the IMU resampled onto a gap-free grid (200 Hz). `cam0`/`cam1` are symlinks into `euroc_data/`. Only needed for the stereo-**inertial** example. |
| `-h`, `--help` | — | Show help and exit. |

### Outputs

```text
orbslam3_data/seq01/ZEDX.yaml    settings
orbslam3_data/seq01/times.txt    one timestamp [ns] per line, NO header
```

`times.txt` must stay headerless: ORB-SLAM3 uses the raw line as the image file
name, so a header would be interpreted as a filename.

### What goes into the YAML

| Key | Source |
|---|---|
| `Camera1.fx/fy/cx/cy` | `calibration.json`, per sequence |
| `Camera1.k1..k3, p1, p2` | always `0` - the ZED images are already rectified |
| `Camera2.*` | same as camera 1 |
| `Camera.width/height/fps` | calibration / `timestamps.csv` |
| `Stereo.T_c1_c2` | right camera w.r.t. left; translation = the **5 cm baseline** |
| `Stereo.ThDepth` | `40.0` (float!) - near/far threshold in units of the baseline |
| `ORBextractor.*` | `nFeatures 2000`, `scaleFactor 1.2`, `nLevels 8`, FAST 20/7 |
| `IMU.*` | EuRoC defaults, unused in stereo mode |

`Stereo.T_c1_c2` is the metric anchor of the whole system: metric depth comes
from `z = fx * b / disparity` with `b = 5 cm`. ThDepth must be a float - OpenCV's
`FileStorage` rejects an integer there.

## `setup_orbslam3.sh`

Clones ORB-SLAM3 into `ORB_SLAM3/` (once), applies the two required source
patches and builds inside the CPU docker image. The image ships no binaries and
the build needs no network.

### Run

```bash
scaradatum/setup_orbslam3.sh              # clone if missing, patch, build
scaradatum/setup_orbslam3.sh --rebuild    # recompile without re-cloning
```

### Patches (idempotent `sed` edits)

| File | Change | Why |
|---|---|---|
| `src/Tracking.cc` | `if (!mFastInit && ...)` -> `if (false && ...)` | The initialization gate demands a >0.5 m/s^2 acceleration change between frames. At 0.06-0.21 m/s it never opens and the map stays empty. |
| `Examples/Stereo/stereo_euroc.cc` | viewer `true` -> `false` | No display inside the container; Pangolin would abort. |
| `build.sh` | `make -j` -> `make -j4` | Avoids OOM on a laptop. |

`IMU.fastInit: 1` in the YAML does **not** help: the `Settings` loader used for
`File.version: "1.0"` never reads that key, hence the source patch.

### Environment variables

| Variable | Default |
|---|---|
| `ORB_IMAGE` | `jahaniam/orbslam3:ubuntu20_noetic_cpu` |

## `run_orbslam3.sh`

Runs ORB-SLAM3 on one or more sequences inside docker.

### Run

```bash
scaradatum/run_orbslam3.sh seq01 --stereo      # pure stereo (what was used)
scaradatum/run_orbslam3.sh seq01 --uniform-imu # stereo-inertial (see notes)
```

### Flags

| Flag | Description |
|---|---|
| `--stereo` | Use `Examples/Stereo/stereo_euroc` (left-camera poses, metric from the baseline). |
| `--uniform-imu` | Use the resampled IMU tree from `orbslam3_data/<seq>/mav0`. |
| `seq ...` | One or more sequence names. |

### Outputs

```text
outputs/orbslam3/<seq>[-stereo][-uniform]/f_<name>.txt    one pose per frame, TUM, ns
outputs/orbslam3/<seq>[-stereo][-uniform]/kf_<name>.txt   keyframes only
```

A run takes ~1.5-2 min per sequence on CPU. Useful lines in the log:

| Line | Meaning |
|---|---|
| `New Map created with N points` | initialization succeeded |
| `There are 1 maps in the atlas` | tracking never got lost |
| `There are 3 maps in the atlas` | tracking failed and restarted; expect gaps |

The example takes a single settings file, so a multi-sequence run in one process
uses the first sequence's intrinsics. Run one sequence per invocation.

## `orbslam3_to_tum.py`

Converts ORB-SLAM3 output into the deliverable format.

### Run

```bash
python3 scaradatum/orbslam3_to_tum.py outputs/orbslam3/seq11-stereo/f_seq11-stereo.txt deliveries/seq11.txt
python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 seq12 seq13
```

### Flags

| Flag | Default | Description |
|---|---|---|
| `input` | — | ORB-SLAM3 `f_*.txt` (positional, optional with `--batch`). |
| `output` | — | Target TUM file. |
| `--batch` | off | Convert `outputs/orbslam3/<seq>-stereo/f_<seq>-stereo.txt` for every sequence in `--seqs`. |
| `--seqs` | `seq11 ... seq20` | Sequences for `--batch`. |
| `--src` | `outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt` | Batch input template. |
| `--dst` | `deliveries/{seq}.txt` | Batch output template. |

### Conversion

| Property | ORB-SLAM3 `f_*.txt` | Deliverable |
|---|---|---|
| timestamp | nanoseconds | milliseconds (`%.3f`) |
| order | `t tx ty tz qx qy qz qw` | same |
| quaternion | either hemisphere | normalized to `qw >= 0` |
| pose | left camera | left camera |

## `eval_traj.py` and `eval_all.py`

Measure how good an estimate is. Both use the Python standard library only.

### Run

```bash
python3 scaradatum/eval_traj.py \
    outputs/orbslam3/seq01-stereo/f_seq01-stereo.txt \
    dataset_extracted/seq01/trajectory.txt --anchor 2

python3 scaradatum/eval_all.py \
    --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
```

### `eval_traj.py` flags

| Flag | Default | Description |
|---|---|---|
| `estimate` | — | TUM file to evaluate (positional). |
| `truth` | — | Ground truth: ZED TUM (`ms`) or EuRoC `state_groundtruth_estimate0/data.csv`; both are auto-detected. |
| `--anchor SECONDS` | `0` | If `> 0`, additionally align on the first `SECONDS` seconds only and report that drift. |
| `--max-diff SECONDS` | `0.02` | Association tolerance after unit detection. |

Timestamp units are derived from the **median sample spacing**, not from the
absolute values, because the recordings use device uptime (a few hundred
seconds), not Unix time.

### `eval_all.py` flags

| Flag | Default | Description |
|---|---|---|
| `--est` | required | Estimate path template containing `{seq}`. |
| `--gt` | required | Ground-truth path template containing `{seq}`. |
| `--seqs` | `seq01 ... seq10` | Sequences to evaluate. |
| `--anchor` | `0` | Passed to the drift computation. |
| `--max-diff` | `0.02` | Association tolerance. |

Missing estimates are reported as `(missing)` instead of aborting, so the table
can be produced while a batch is still running.

### Output columns

| Column | Meaning |
|---|---|
| `poses` | number of associated poses |
| `rmse[mm]` | ATE RMSE after a rigid SE(3) alignment over the whole sequence |
| `max[mm]` | worst aligned error |
| `last[mm]` | error at the last pose |
| `drift[mm]` | error when aligning **only** on the first `--anchor` seconds |

The full alignment is free to spread the error, which can hide drift. `seq03` is
the example: `rmse` 1.24 mm but `drift` 34.38 mm - correct shape, rotated over
time. Use the `drift` column when drift matters.

## Results

Stereo ORB-SLAM3, ATE against the ZED ground truth (SE(3), no scale). The GT
noise floor itself is 0.27-0.83 mm.

```text
seq      poses  rmse[mm]  max[mm]  last[mm]  drift[mm]
seq01      601     1.800    5.755     2.232      4.747
seq02      600     2.032    4.131     2.481      2.948
seq03      601     1.238    6.181     0.496     34.380
seq04      602     1.527    3.623     2.031      3.415
seq05      602     1.337    3.275     1.495      2.747
seq06      601     1.249    2.983     0.927      4.415
seq07      602     1.118    2.956     2.088      3.635
seq08      602     1.723    5.066     1.999      3.553
seq09      602     2.004    4.928     0.902      9.502
seq10      601     8.896   18.256    10.499     20.381
mean        -       2.292
```

`seq10` (fastest motion, 4.2 m path) is the only outlier. Raising
`ORBextractor.nFeatures` to 3000 did not change it (9.09 vs 8.94 mm), so it is
not a feature shortage. For comparison, Basalt VIO reaches 3.24 mm on `seq01`
and 40.9 mm on `seq10`.

COLMAP, global SfM over all 1202 images with the metric scale recovered from the
stereo baseline (mapping 135-530 s on 16 CPU cores; 17k-25k points; 0.89-1.02 px
mean reprojection error):

```text
seq      poses  rmse[mm]  max[mm]  last[mm]  drift[mm]  notes
seq01      601     1.733    5.826     2.017      5.064
seq03      601     1.454    5.736     1.959     39.461  --skip-retriangulation
seq10      601     8.294   16.204     7.777     20.457
```

On `seq01` COLMAP is level with stereo ORB-SLAM3 (1.73 vs 1.81 mm RMSE) while
being independent in front end (SIFT), optimiser (global BA over every frame)
and failure mode. That makes it a useful third estimate for a consensus rather
than a replacement. `seq10` stays at 8.29 mm (ORB-SLAM3 7.99-8.90 mm across
runs): the fastest sequence is limited by motion blur at 0.21 m/s and 30 fps,
not by the optimiser. `seq03` is the degenerate case: the global BA reported
non-positive-definite linear systems and its retriangulation stage did not
finish in the test budget, so the row above uses `--skip-retriangulation`; it is
still level with ORB-SLAM3 (1.45 vs 1.24 mm RMSE, 39.5 vs 34.4 mm drift). COLMAP
is also non-causal and takes minutes per sequence, so it is not a drop-in online
tracker.

The numbers move by a few percent between runs (e.g. `seq01` between 1.80 and
1.89 mm) because ORB-SLAM3's tracking, local mapping and loop closing threads are
not deterministic. Treat differences below ~0.1 mm as noise.

### Measured and rejected

| Change | Effect on ATE |
|---|---|
| Savitzky-Golay smoothing of the estimate | 1.841 -> 1.820 mm (frame-to-frame jitter is only 0.2-0.6 mm) |
| Free scale fit | 0.06-0.54 mm, but only if the scoring allows Sim(3) |
| Median of 5 forward runs (+ 5 mirrored runs) | 1.841 -> 1.809 mm (~2 %) |
| Stereo-inertial (`--uniform-imu`) | does not run: 20 poses, 3 map resets |
| Global BA before saving | no effect, every value inside the run-to-run spread |

Stereo-inertial fails because these recordings have almost no rotational excitation
(10-20 deg roll, 2-11 deg net yaw) and no standstill, so gyro bias, gravity and
scale are not observable. The IMU itself is fine (200 Hz, max gap 20-25 ms).

## COLMAP pipeline

Offline Structure-from-Motion / bundle adjustment with COLMAP 4.x. Unlike
ORB-SLAM3 and Basalt, it uses **all frames and both cameras** (1202 images for a
601-frame sequence) in one global bundle adjustment. The purpose is an
independent estimate with a different front end (SIFT) and a different optimiser
(global BA), not a lower error floor: on `seq01` it is level with ORB-SLAM3
(1.73 vs 1.81 mm ATE). The price is that it is non-causal (minutes per sequence).

COLMAP is scale-free, so the metric scale is fixed by the ZED stereo baseline:
for every registered frame the distance between the `camera0` and `camera1`
centres is measured, and the model is scaled by
`baseline_m / median(distance)`. The left-camera trajectory is then written in
TUM format.

### Run

```bash
scaradatum/setup_colmap.sh                      # once: .venv-colmap + pycolmap
python3 scaradatum/convert_to_colmap.py seq01   # symlink frames + calibration
scaradatum/run_colmap.sh seq01                  # incremental mapper
scaradatum/run_colmap.sh seq01 --method global  # GLOMAP, ~9 min on 16 cores
python3 scaradatum/eval_traj.py \
    outputs/colmap/seq01/trajectory.txt \
    dataset_extracted/seq01/trajectory.txt --anchor 2
```

Batch:

```bash
python3 scaradatum/convert_to_colmap.py --all
scaradatum/run_colmap.sh --all --method global
python3 scaradatum/eval_all.py \
    --est 'outputs/colmap/{seq}/trajectory.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
```

### `convert_to_colmap.py`

- Links `euroc_data/<seq>/mav0/cam{0,1}/data/*.png` into
  `colmap_data/<seq>/images/rig1/camera{0,1}/`. Symlinks, no copies.
- Writes `colmap_data/<seq>/calibration.json` with the PINHOLE parameters and
  the 5 cm baseline.
- `--stride N` keeps every Nth frame (quick experiments; the default is 1).
- `--overwrite` rebuilds the tree.

### `run_colmap.py` / `run_colmap.sh`

`run_colmap.sh` runs the Python script inside `.venv-colmap/`.

| Flag | Default | Description |
|---|---|---|
| `seq ...` | — | Sequence names. |
| `--all` | off | Every prepared `colmap_data/seq*`. |
| `--method` | `incremental` | `incremental` (COLMAP mapper) or `global` (GLOMAP). |
| `--max-features` | `6000` | SIFT features per image. |
| `--overlap` | `15` | Sequential matching overlap (frames). |
| `--vocab-tree` | off | COLMAP-4 faiss vocabulary tree for loop detection. |
| `--min-matches` | `15` | Minimum verified matches per pair. |
| `--init-min-tri-angle` | `4.0` | Init triangulation angle in degrees; the COLMAP default of 16 does not work for this close, slow scene. |
| `--threads` | all cores | Worker threads. |
| `--overwrite` | off | Delete the database and previous model. |
| `--rematch` | off | Rerun matching, keep features. |
| `--remap` | off | Rerun mapping, keep features/matches. |
| `--skip-retriangulation` | off | `global` only: stop after rotation averaging, global positioning and BA. Faster, but the model keeps more outliers; use it when the retriangulation stage stalls on a degenerate sequence. |

The stages:

1. **Features** — SIFT, `PER_FOLDER`, fixed PINHOLE intrinsics. Intrinsics are
   not refined.
2. **Matching** — sequential (`overlap` frames, quadratic overlap) plus
   explicit pairs: every stereo pair (`camera0`/`camera1`, same timestamp) and
   long-range pairs at 1, 2, 4, 8, 16 and 32 × overlap. The long-range pairs
   replace vocabulary-tree loop detection: the trees published by COLMAP are
   still flann-based while COLMAP 4.x requires a faiss index (it aborts with
   `Failed to read faiss index`). Pass `--vocab-tree` with a COLMAP-4 tree to
   enable retrieval instead.
3. **Mapping** — incremental SfM (`mapper`) or global SfM (`global_mapper`),
   `init_min_tri_angle=4`, fixed intrinsics. The largest model is kept.
4. **Metric scale** — `median(||c_camera0 - c_camera1||)` over the registered
   frames gives the scale; `baseline_relative_mad` in `stats.json` reports the
   consistency of that estimate.
5. **Export** — `colmap_to_tum.py` writes the metric left-camera TUM file.

### Outputs

```text
outputs/colmap/seq01/
├── model/             # binary model used for the export
├── sparse/            # raw mapper output (incremental runs only)
├── trajectory.txt     # timestamp_ms tx ty tz qx qy qz qw, metres
└── stats.json         # registered images, points, reprojection error, scale
```

The TUM file is already in the deliverable format; copy it to
`deliveries/<seq>.txt` when COLMAP is used for the submission.

`colmap_to_tum.py` can be run on its own:

```bash
scaradatum/.venv-colmap/bin/python scaradatum/colmap_to_tum.py \
    outputs/colmap/seq01/model --seq seq01 \
    --out outputs/colmap/seq01/trajectory.txt \
    --stats outputs/colmap/seq01/stats.json
```

The script also accepts the raw ZED calibration via `--calib` and an explicit
`--baseline`, and can export `camera1` with `--camera camera1`.

### Notes

- No CUDA needed: SIFT, matching and SfM run on CPU. On 16 cores a full
  1202-image sequence takes about 5-9 minutes with `--method global` (GLOMAP),
  depending on the sequence; the incremental mapper is slower (well over
  10 minutes). Use `convert_to_colmap.py --stride 2` for quick experiments.
- macOS: use `setup_colmap.sh` with `uv` (or Python >= 3.10). `pycolmap` 4.2.1
  ships macOS 14+ Apple Silicon wheels; Intel Macs must build COLMAP and
  pycolmap from source.
- The reconstruction is non-causal; it cannot drive a live system, but it can
  produce the deliverable and act as an accuracy reference for ORB-SLAM3 and
  Basalt.
- The scale assumes the ZED baseline is correct. A 0.1 % baseline error is
  2.6 mm on a 2.6 m path; `stats.json` reports the per-frame baseline spread.
- If only a subset of images is registered, check `stats.json` and try
  `--method global`, a larger `--overlap` or `--init-min-tri-angle 2`.
- COLMAP's camera-rig constraints were evaluated first and rejected for the
  scale step: with a 5 cm rig the stereo offset is tiny relative to the scene,
  so the mapper still converges to a monocular (arbitrary) scale and rejects
  the stereo matches as outliers. The post-hoc baseline scaling above is the
  reliable route.

## `convert_basalt_trajectory.py`

*Optional.* Kept for the Basalt path; the ORB-SLAM3 pipeline does not need it.

Converts Basalt's `trajectory.csv` (IMU pose `T_W_I`) into TUM-style text files.

### Run

```bash
python3 scaradatum/convert_basalt_trajectory.py
```

### Positional argument and flags

| Argument | Default | Description |
|---|---|---|
| `csv` | `results/seq01/trajectory.csv` | Basalt trajectory CSV (positional, optional). |
| `--calib` | `euroc_data/seq01/basalt_calib.json` | Basalt calibration JSON containing `value0.T_imu_cam[0]` (camera → IMU). |
| `--cam-out` | `<csv stem>.txt` | Camera trajectory output. With the default CSV: `results/seq01/trajectory.txt`. |
| `--raw-out` | `<csv stem>_raw.txt` | Raw IMU trajectory output. With the default CSV: `results/seq01/trajectory_raw.txt`. |
| `-h`, `--help` | — | Show help and exit. |

Relative paths are resolved against the project root.

### Input CSV format

Basalt's `trajectory.csv` has eight columns:

```text
#timestamp [ns],p_x [m],p_y [m],p_z [m],q_w [],q_x [],q_y [],q_z []
```

- Comments (`#...`) and blank lines are ignored.
- Each data row must have exactly eight columns.
- Timestamps are in nanoseconds.
- Quaternion order is `qw, qx, qy, qz`.

### Output format

Both outputs use TUM layout:

```text
timestamp_ms tx ty tz qx qy qz qw
```

- `timestamp_ms` is written with 3 decimal places.
- Positions and quaternions are written with 7 decimal places.
- Quaternions are normalized.
- Camera quaternions are kept in the `qw >= 0` hemisphere.

| Output | Meaning |
|---|---|
| `trajectory.txt` | Left-camera pose expressed in the first-camera frame. Directly comparable to the ZED ground-truth `trajectory.txt`. |
| `trajectory_raw.txt` | Raw Basalt IMU pose. Values are unchanged apart from the timestamp unit (ns → ms) and quaternion order (`wxyz` → `xyzw`). |

`trajectory_raw.txt` is a diagnostic IMU-frame trajectory. The local web demo
does not display it as a comparison layer.

### Transform details

The camera pose is computed from the IMU pose and the camera-to-IMU transform:

```text
T_W_C  = T_W_I * T_i_c0
T_C0_C = inv(T_W_C0) * T_W_C
```

`T_i_c0` is read from `basalt_calib.json` at `value0.T_imu_cam[0]` and represents the **camera → IMU** transform.

### Defaults and `CURRENT_SEQ`

The constants at the top of the script are:

```python
CURRENT_SEQ = "seq01"
CSV_PATH = PROJECT_ROOT / "results" / CURRENT_SEQ / "trajectory.csv"
CALIB_PATH = PROJECT_ROOT / "euroc_data" / CURRENT_SEQ / "basalt_calib.json"
```

Change `CURRENT_SEQ` to process another sequence, or pass explicit paths on the command line. The outputs are written next to the CSV unless `--cam-out` / `--raw-out` are given.

### Examples

```bash
# Default: results/seq01/trajectory.csv + euroc_data/seq01/basalt_calib.json
python3 scaradatum/convert_basalt_trajectory.py

# Explicit paths
python3 scaradatum/convert_basalt_trajectory.py \
  results/seq01/trajectory.csv \
  --calib euroc_data/seq01/basalt_calib.json \
  --cam-out results/seq01/trajectory.txt \
  --raw-out results/seq01/trajectory_raw.txt
```

## `visualize_trajectory.py`

Compares one reference trajectory with one or more estimated trajectories, aligns them, computes the challenge position/orientation metrics, and plots the results.

### Environment

```bash
conda activate hackatum
```

Requires `numpy`, `scipy`, and `matplotlib`.

### Run

```bash
python3 scaradatum/visualize_trajectory.py
```

### Input format

All trajectories are TUM-style text files:

```text
timestamp_ms tx ty tz qx qy qz qw
```

- At least 8 columns are required; extra columns are ignored.
- Lines starting with `#` and blank lines are ignored.
- Rows are sorted by timestamp.
- Quaternions are normalized; a zero-norm quaternion is an error.
- At least 3 matched frames are required for the position alignment.

### Flags

| Flag | Default | Description |
|---|---|---|
| `--ref PATH` | `dataset_extracted/seq01/trajectory.txt` | Reference (ground-truth) trajectory. |
| `--est [PATH ...]` | `results/seq01/trajectory.txt`, `results/seq01/trajectory_raw.txt` | One or more estimated trajectories. With no values (`--est`), only the reference is plotted. |
| `--labels [NAME ...]` | file stems | One label per `--est` file. A count mismatch is an error. |
| `--max-dt-ms MS` | `20.0` | Maximum allowed absolute timestamp difference when matching an estimate frame to the nearest reference frame. |
| `--plot-align {position,raw}` | `position` | 3D plot mode: `position` transforms estimates into the reference frame using the fitted position alignment; `raw` keeps the original frames. |
| `--show-axes` | off | Draw camera forward (+Z) axes every ~25 frames. |
| `--axis-scale M` | `0.05` | Length of the camera axes in meters. |
| `--hist` | off | Add a separate figure with position/orientation error histograms. |
| `--metrics [NAME ...]` | empty | Show selected metrics in a text box in the 3D plot. Choices listed below. |
| `--save PATH` | none | Save the main figure. If `PATH` has no suffix, `.png` is appended. |
| `--no-show` | off | Do not open interactive windows. Use with `--save` for headless runs. |
| `--save-errors DIR` | none | Write per-frame error CSVs into `DIR`, one per estimate. |
| `--title TEXT` | none | Override the 3D plot title. |
| `--verbose` | off | Print the fitted transforms `R_pos`, `t_pos`, and `R_ori`. |
| `-h`, `--help` | — | Show help and exit. |

### Metrics choices for `--metrics`

| Metric | Unit | Meaning |
|---|---|---|
| `pos_mse` | m² | Mean squared position error. |
| `pos_rmse` | m | Root mean squared position error. |
| `pos_mean` | m | Mean position error. |
| `pos_median` | m | Median position error. |
| `pos_std` | m | Standard deviation of position error. |
| `pos_min` | m | Minimum position error. |
| `pos_max` | m | Maximum position error. |
| `pos_p95` | m | 95th percentile position error. |
| `pos_final` | m | Position error at the last matched frame. |
| `ori_mse` | deg² | Mean squared orientation error. |
| `ori_rmse` | deg | Root mean squared orientation error. |
| `ori_mean` | deg | Mean orientation error. |
| `ori_median` | deg | Median orientation error. |
| `ori_std` | deg | Standard deviation of orientation error. |
| `ori_min` | deg | Minimum orientation error. |
| `ori_max` | deg | Maximum orientation error. |
| `ori_p95` | deg | 95th percentile orientation error. |
| `ori_final` | deg | Orientation error at the last matched frame. |

`--metrics` is opt-in. Without it, no metrics text box is drawn; the console table and detailed stats are always printed.

### Console output

For each estimate, the script prints:

- number of frames in the estimate,
- number of matched frames,
- maximum absolute timestamp difference,
- a compact table with `pos_rmse`, `pos_min`, `pos_max`, `pos_p95`, `ori_rmse`, `ori_min`, `ori_max`, `ori_p95`,
- a detailed block with MSE, RMSE, mean, median, std, min, max, p95, and final error for both position and orientation.

With `--verbose`, it also prints `R_pos`, `t_pos`, and `R_ori`.

### Plots

- **3D comparison** (left):
  - reference in black,
  - estimates in distinct colors,
  - start/end markers for the reference and start markers for estimates,
  - position-aligned by default; `--plot-align raw` shows the original frames,
  - optional camera axes (`--show-axes`) and metrics text box (`--metrics`).
- **Position error vs time** (top right): per-frame position error in meters after alignment.
- **Orientation error vs time** (bottom right): per-frame orientation error in degrees after alignment.
- **Histograms** (`--hist`): separate figure with position and orientation error distributions.

The error plots always use the aligned metrics; `--plot-align` only changes the 3D view.

### Saving

- `--save PATH` saves the main figure. If `PATH` has no suffix, `.png` is appended.
- With `--hist`, the histogram figure is saved as `<stem>_hist<suffix>`.
- `--no-show` closes the figures; combine it with `--save` for headless runs.

### Examples

```bash
# Default comparison: GT vs. camera and raw IMU trajectories
python3 scaradatum/visualize_trajectory.py

# Named estimates, selected metrics, histograms, saved output
python3 scaradatum/visualize_trajectory.py \
  --ref dataset_extracted/seq01/trajectory.txt \
  --est results/seq01/trajectory.txt results/seq01/trajectory_raw.txt \
  --labels camera raw_imu \
  --metrics pos_rmse pos_max ori_rmse ori_max \
  --hist \
  --save results/seq01/trajectory_comparison.png

# Reference only
python3 scaradatum/visualize_trajectory.py --est

# Headless run with per-frame error CSVs
python3 scaradatum/visualize_trajectory.py \
  --est results/seq01/trajectory.txt \
  --labels camera \
  --save results/seq01/comparison.png \
  --save-errors results/seq01/errors \
  --no-show
```

## Metric definitions

### Absolute trajectory error (ATE) - `eval_traj.py`, `eval_all.py`

Both trajectories are metric, so a single rigid transform without scale is
fitted by Horn's quaternion method over the whole sequence:

```text
minimize  Σ_i || R * p_i^est + t - p_i^gt ||²     with R ∈ SO(3), scale = 1
e_i       = || R * p_i^est + t - p_i^gt ||
```

`rmse` is `sqrt(mean(e_i²))`, `max` the largest `e_i`, `last` the error at the
final pose. With `--anchor S`, a second alignment is fitted on the first `S`
seconds only and applied to the whole trajectory; that value (`drift`) shows the
error growth that the full-sequence fit hides.

A scale fit is deliberately **not** performed: both systems are metric, and
fitting a scale would hide exactly the error we care about.

### Position metric

A single rigid transform `(R, t)` with `R ∈ SO(3)` is fitted to all matched positions by least squares:

```text
minimize  Σ_i || R * p_i^est + t - p_i^ref ||²
```

- Scale is fixed to 1.
- Reflections are rejected.
- The per-frame position error is:

  ```text
  e_i^pos = || R * p_i^est + t - p_i^ref ||
  ```

  in meters.

### Orientation metric

A single constant rotation `R_ori` is fitted to all matched orientations by least squares:

```text
minimize  Σ_i || R_ori * R_i^est - R_i^ref ||_F²
```

The per-frame orientation error is the geodesic angle of the remaining relative rotation:

```text
e_i^ori = arccos( ( trace( (R_i^ref)^T * R_ori * R_i^est ) - 1 ) / 2 )
```

in degrees. The orientation alignment is independent of the position alignment.

### Statistics

For both error sequences, the script reports:

| Statistic | Definition |
|---|---|
| `mse` | Mean of squared errors. |
| `rmse` | Square root of MSE. |
| `mean` | Arithmetic mean. |
| `median` | Median. |
| `std` | Standard deviation. |
| `min` | Minimum. |
| `max` | Maximum. |
| `p95` | 95th percentile. |
| `final` | Error at the last matched frame. |

## Error CSV format

With `--save-errors DIR`, one CSV is written per estimate:

```text
DIR/errors_<label>.csv
```

Columns:

```text
ref_timestamp_ms,est_timestamp_ms,dt_ms,pos_err_m,ori_err_deg
```

- `ref_timestamp_ms`: matched reference timestamp.
- `est_timestamp_ms`: estimate timestamp.
- `dt_ms`: `ref_timestamp_ms - est_timestamp_ms`.
- `pos_err_m`: aligned position error in meters.
- `ori_err_deg`: orientation error in degrees.

The label is sanitized for use in the filename.

## Troubleshooting

| Problem | Likely cause / fix |
|---|---|
| `ModuleNotFoundError: numpy/scipy/matplotlib` | Activate the `hackatum` conda environment. |
| `ffmpeg was not found on PATH` | Install `ffmpeg` or add it to `PATH`. |
| `trajectory file not found` | Check `--ref`/`--est` paths. Relative paths are resolved against the project root. |
| `trajectory CSV not found` | Run Basalt VIO first or pass the correct positional `csv` path. |
| `calibration file not found` | Run `convert_to_euroc.py` or pass `--calib`. |
| `only N matched frames within ... ms` | Timestamps differ too much or use different units. Check that timestamps are in milliseconds, or increase `--max-dt-ms`. |
| `--labels must have one name per --est file` | Provide exactly one label per estimate, or omit `--labels` to use file stems. |
| `zero-norm quaternion` | The input trajectory contains an invalid quaternion. |
| `expected at least 8 columns` | The input is not in TUM format. |
| `mav0 already exists` | Set `OVERWRITE=True` in `convert_to_euroc.py`, or remove `euroc_data/<seq>/mav0`. |
| `extracted N frames but timestamps.csv has M` | The video frame count does not match `timestamps.csv`. |
| `unexpected calibration layout` | `basalt_calib.json` is missing `value0.T_imu_cam[0]`. |
| `no poses found` | The Basalt CSV is empty or contains only comments. |
| `need at least 3 matched frames` | Too few frames matched between reference and estimate. |
| `Failed to load image ...` (ORB-SLAM3) | The line in `times.txt` does not match a file name in `mav0/cam0/data`, or the images are `.jpg`. |
| ORB-SLAM3 writes only a handful of poses | Initialization failed (patch missing?) or tracking was lost. Check `There are N maps in the atlas` in the log. |
| `Not enough motion for initializing` | You started the **stereo-inertial** example. Use `run_orbslam3.sh <seq> --stereo`. |
| ORB-SLAM3 aborts right after `Loading images` | The viewer is still enabled (no display in the container). Re-run `setup_orbslam3.sh`. |
| opencv exception about `ThDepth` | The YAML has an integer instead of a float; regenerate it with `generate_orbslam3_config.py`. |
| ATE is huge / the trajectory is mirrored | Wrong intrinsics in the YAML, or the estimate is an IMU pose compared against camera GT. |
| `only N matched frames within ... ms` with ORB output | ORB-SLAM3 writes **ns**; convert with `orbslam3_to_tum.py` before comparing in `visualize_trajectory.py`. |
| `--uniform-imu` writes 20 poses and logs `Not enough motion for initializing` | Expected: the inertial mode needs rotational excitation, which these recordings do not have. Use `--stereo`. |
| `seq10` differs by up to 1 mm between runs | Expected: 7.99-9.36 mm over four runs (91-94 keyframes). Compare `seq10` only against `seq10`. |

## Using another sequence

- `convert_to_euroc.py`: edit `SEQ_DIR` and `OUT_DIR` at the top of the script.
- `generate_orbslam3_config.py`: pass the sequence names, or `--all`.
- `run_orbslam3.sh`: pass the sequence name, e.g. `run_orbslam3.sh seq07 --stereo`.
- `orbslam3_to_tum.py`: `--batch --seqs seq11 ...` or pass `input`/`output`.
- `eval_traj.py` / `eval_all.py`: `--est`/`--gt` templates with `{seq}`, and `--seqs`.
- `convert_basalt_trajectory.py`: edit `CURRENT_SEQ`, or pass the positional CSV and `--calib`/`--cam-out`/`--raw-out`.
- `visualize_trajectory.py`: pass `--ref`, `--est`, and `--labels`.
- `export_web_data.py`: pass `--sequence seq07`; rerun it after adding or changing trajectories.

For a full rebuild of the generated data:

```bash
python3 scaradatum/generate_orbslam3_config.py --all
for s in seq01 seq02 seq03 seq04 seq05; do scaradatum/run_orbslam3.sh "$s" --stereo; done
python3 scaradatum/eval_all.py \
    --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
    --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2
```

## External Basalt VIO step

`basalt_vio` is not part of this repository. After `convert_to_euroc.py`, run Basalt with:

```bash
basalt_vio \
  --dataset-path euroc_data/seq01 \
  --dataset-type euroc \
  --cam-calib euroc_data/seq01/basalt_calib.json \
  --config-path ~/.local/etc/basalt/euroc_config.json
```

- `--dataset-path` must point to the folder **containing** `mav0`, i.e. `euroc_data/seq01`, not `euroc_data/seq01/mav0`.
- `--cam-calib` points to the generated `basalt_calib.json`.
- `--config-path` depends on your Basalt installation; the example uses the local EuRoC config.
- See `basalt_vio --help` for output options (`--result-path`, `--save-trajectory`, etc.).

The VIO output used by the converter is `results/seq01/trajectory.csv`; adjust the path if your Basalt run writes it elsewhere.

## Trajectory fusion

`fusion_traj.py` performs late fusion of the camera-frame trajectories. All
estimates are aligned to **COLMAP** first, because the three methods use
unrelated world frames; the fused TUM file therefore remains in the COLMAP frame
and `eval_traj.py` / the web exporter align it to the configured reference.

Two modes are available:

- `weighted` — weighted average of COLMAP and ORB-SLAM3. The default weights are
  COLMAP 0.35 / ORB-SLAM3 0.65, the best fixed pair over `seq01`-`seq10`.
- `robust-pair` — three-way consensus. If all methods agree, use a weighted
  average; if two agree and the third is far away, average the closest pair;
  otherwise use a medoid fallback. Defaults: 4 mm agreement threshold, 2.5
  max/min distance ratio, equal closest-pair weighting, medoid fallback, and
  COLMAP 0.50 / ORB-SLAM3 0.50 / Basalt 0.0 in the all-agree branch.

Run from the repository root:

```bash
conda run -n hackatum python3 fusion_traj.py seq01 seq11 --mode both
```

The equal-weight comparison is:

```bash
conda run -n hackatum python3 fusion_traj.py seq01 seq11 \
    --mode weighted --weights colmap=0.50,orbslam3=0.50 --tag equal
```

Outputs:

```text
outputs/fusion/<sequence>/
├── weighted.txt
├── weighted_stats.json
├── robust_pair.txt
└── robust_pair_stats.json
```

Each stats file records the input paths, weights or thresholds, branch counts,
and position/orientation metrics against the reference. For `seq11`, ORB-SLAM3
is both an input and the reference, so its fusion metrics are circular; use
`seq01`-`seq10` for accuracy decisions. Generated fusion files are not committed.

## Submission export

`export_submission.py` prepares the Task 1 deliverables from the robust-fusion
outputs. It validates every trajectory against
`dataset_extracted/<sequence>/timestamps.csv` (exact frame count and timestamp
order), applies a rigid first-pose normalization, and writes TUM files with
metric translations and unit `xyzw` quaternions. The first pose becomes
`0 0 0 0 0 0 1`; use `--no-normalize-first` for the raw COLMAP frame. Run from
the `scaradatum/` repository root:

```bash
conda run -n hackatum python3 export_submission.py
```

It writes the ten committed files under
`submission_task1_scaradatum/seq11.txt` ... `seq20.txt`, plus
`submission_task1_scaradatum.zip` at the project root. The zip contains only the
ten `.txt` files, with no subdirectories. A `submission_manifest.json` records
frame counts, checksums and fusion branch diagnostics.

## Local web demo

`webapp/` contains a local Next.js viewer that plays the sequence video while
drawing the reference and estimated trajectories in 3D. It also compares
per-frame position/orientation errors and aligned metrics. The aligned metrics
table reports mean and RMSE errors for position and orientation, worst-case
errors, and frame coverage per trajectory; expanding a row shows the full error
distribution (MSE, median, standard deviation, min, p95, and final error).

The demo shows **reference-aligned camera-frame trajectories**. For `seq01` the
reference is the ZED ground truth and Basalt, ORB-SLAM3, COLMAP and the two
fusion layers are compared against it. For `seq11` (no ground truth) ORB-SLAM3 is
the reference and Basalt, COLMAP and the fusion layers are compared against it.
The Aligned/Raw toggle has been removed, and
`results/<sequence>/trajectory_raw.txt` remains a diagnostic artifact rather
than a comparison layer in the web UI. The 3D scene, error charts, and metrics
all use the exporter's `poses_aligned` data.

The viewer reads generated JSON, not raw trajectory text. Generate the data
first:

```bash
conda activate hackatum
python3 scaradatum/fusion_traj.py seq01 seq11 --mode both
python3 scaradatum/export_web_data.py --config scaradatum/webapp/demo.config.json
python3 scaradatum/export_web_data.py --config scaradatum/webapp/demo.seq11.config.json
```

Then start the app:

```bash
cd webapp
npm install
npm run dev
```

Open `http://localhost:3000`.

The exporter reuses `visualize_trajectory.py` for timestamp matching, alignment,
and metrics, so the webapp reports the same numbers as the CLI. It also creates
a compressed `left_web_h264.mp4` proxy and a poster image. The proxy is encoded
as H.264 `yuv420p` (4:2:0) because browsers do not reliably decode the source's
4:4:4 profile.

The app also exposes `/stats`, a cross-sequence leaderboard for every
implementation in `webapp/stats.config.json`. `export_stats.py` writes a compact
metrics-only `webapp/public/demo/stats.json` (no videos or per-frame poses):

```bash
python3 scaradatum/export_stats.py --config scaradatum/webapp/stats.config.json
```

The page shows the overall best implementation per metric using the common
sequences where every implementation has a value, a wins matrix per sequence,
and per-sequence results with the best value highlighted. The default config
ranks Basalt, ORB-SLAM3, COLMAP, and both fusion variants. A comparison-set
control toggles implementations; common-sequence means, wins, and highlights are
recomputed for the selected methods only. Add an implementation or sequence to
`stats.config.json` and rerun the exporter; the page discovers it
automatically. Missing trajectories are skipped and reported instead of failing
the export.

To add another estimator or fusion variant:

1. Convert the estimate to TUM format. For ORB-SLAM3, use
   `python3 scaradatum/orbslam3_to_tum.py` (the result lives in
   `deliveries/<sequence>.txt`). COLMAP already writes TUM to
   `outputs/colmap/<sequence>/trajectory.txt`; `fusion_traj.py` writes
   `outputs/fusion/<sequence>/weighted.txt` and `robust_pair.txt`.
2. Add a camera-frame entry to the sequence config, for example
   `webapp/demo.config.json` with path `deliveries/{sequence}.txt` (this is how
   the ORB-SLAM3 layer of `seq01` is configured),
   `outputs/colmap/{sequence}/trajectory.txt` (the COLMAP layer), or
   `outputs/fusion/{sequence}/weighted.txt` (the weighted fusion layer, already
   present in both sequence configs). To rank it on `/stats`, add the same entry
   to `webapp/stats.config.json`.
3. Rerun the viewer and stats exporters with those configs.

All configured trajectories are aligned to the configured reference
automatically. For sequences without ground truth, point `reference` at another
estimate and set `reference_label`/`reference_color`;
`webapp/demo.seq11.config.json` (Basalt compared against ORB-SLAM3) is the
example. See `webapp/README.md` for the configuration shape and keyboard
shortcuts. Generated demo assets under `webapp/public/demo/` are intentionally
gitignored and must be regenerated locally.
