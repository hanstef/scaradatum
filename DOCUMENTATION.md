# Script Documentation

This repository contains three scripts for the EuRoC/Basalt trajectory workflow:

| Script | Purpose |
|---|---|
| `convert_to_euroc.py` | Convert a ZED stereo sequence into the EuRoC layout expected by Basalt. |
| `convert_basalt_trajectory.py` | Convert Basalt's `trajectory.csv` into TUM-style camera and raw-IMU trajectories. |
| `visualize_trajectory.py` | Compare trajectories against a reference, compute position/orientation errors, and plot the results. |

The scripts live in `scaradatum/`. The data folders (`dataset_extracted/`, `euroc_data/`, `results/`) live at the project root, i.e. the parent directory of `scaradatum/`. The scripts resolve relative paths against that project root, so they can be run from either the project root or `scaradatum/`.

## Table of contents

- [Project layout](#project-layout)
- [Prerequisites](#prerequisites)
- [End-to-end workflow](#end-to-end-workflow)
- [convert_to_euroc.py](#convert_to_eurocpy)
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
│       └── trajectory.txt      # optional ground truth
├── euroc_data/
│   └── seq01/                  # EuRoC layout for Basalt
│       ├── basalt_calib.json
│       └── mav0/
│           ├── cam0/{data.csv,data/*.png}
│           ├── cam1/{data.csv,data/*.png}
│           ├── imu0/data.csv
│           └── state_groundtruth_estimate0/data.csv
├── results/
│   └── seq01/
│       ├── trajectory.csv      # Basalt VIO output
│       ├── trajectory.txt      # converted camera trajectory
│       └── trajectory_raw.txt  # converted raw IMU trajectory
└── scaradatum/                 # git repository
    ├── README.md
    ├── DOCUMENTATION.md
    ├── convert_to_euroc.py
    ├── convert_basalt_trajectory.py
    ├── visualize_trajectory.py
    ├── export_web_data.py
    └── webapp/                 # local Next.js trajectory viewer
```

The `euroc_data` folder is the EuRoC-layout dataset consumed by Basalt. The calibration file is still called `basalt_calib.json` because it is Basalt's calibration format; only the parent folder is named `euroc_data`.

## Prerequisites

- Python 3.10+.
- `convert_to_euroc.py`: Python standard library only, plus `ffmpeg` on `PATH`.
- `convert_basalt_trajectory.py`: Python standard library only.
- `visualize_trajectory.py`: `numpy`, `scipy`, `matplotlib`. The project uses the `hackatum` conda environment:

  ```bash
  conda activate hackatum
  ```

- `webapp/`: Node.js 20+ and npm.
- External Basalt VIO binary (`basalt_vio`) for the VIO step; it is not part of this repository.

## End-to-end workflow

```text
dataset_extracted/seq01
      │
      │  python3 scaradatum/convert_to_euroc.py
      ▼
euroc_data/seq01  (mav0/ + basalt_calib.json)
      │
      │  basalt_vio (external)
      ▼
results/seq01/trajectory.csv
      │
      │  python3 scaradatum/convert_basalt_trajectory.py
      ▼
results/seq01/trajectory.txt
results/seq01/trajectory_raw.txt
      │
      │  python3 scaradatum/visualize_trajectory.py
      ▼
3D comparison, error plots, optional metrics/histograms/CSVs
```

## `convert_to_euroc.py`

Converts a ZED stereo sequence into the EuRoC layout expected by Basalt.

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

## `convert_basalt_trajectory.py`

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

## Using another sequence

- `convert_to_euroc.py`: edit `SEQ_DIR` and `OUT_DIR` at the top of the script.
- `convert_basalt_trajectory.py`: edit `CURRENT_SEQ`, or pass the positional CSV and `--calib`/`--cam-out`/`--raw-out`.
- `visualize_trajectory.py`: pass `--ref`, `--est`, and `--labels`.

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

## Local web demo

`webapp/` contains a local Next.js viewer that plays the sequence video while
drawing the reference and estimated trajectories in 3D. It also compares
per-frame position/orientation errors and aligned metrics.

The viewer reads generated JSON, not raw trajectory text. Generate the data
first:

```bash
conda activate hackatum
python3 export_web_data.py --sequence seq01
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

To add ORB-SLAM3 or fusion later, add a TUM trajectory entry to
`webapp/demo.config.json` and rerun the exporter. See `webapp/README.md` for the
configuration shape and keyboard shortcuts.
