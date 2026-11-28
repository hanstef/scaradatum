# scaradatum

Stereo trajectory estimation for the ZED X Mini dataset with ORB-SLAM3.

Sequences `seq01`-`seq10` ship a ground-truth `trajectory.txt` and are used for
validation only. `seq11`-`seq20` have no ground truth; their trajectories are the
deliverable (TUM, `timestamp_ms tx ty tz qx qy qz qw`, left-camera pose).

Basalt VIO was evaluated as an alternative and as a fusion partner. For these
recordings stereo ORB-SLAM3 is stronger on every sequence (1.1-2.0 mm versus
3.2-41 mm), so the Basalt half of the pipeline was dropped; the old code is
preserved in the tag `with-basalt-fusion`.

## Data layout

Input (per sequence, in `dataset_extracted/<seq>/`):

    calibration.json   timestamps.csv   left.mp4   right.mp4
    trajectory.txt (validation only)    imu.csv (unused in stereo mode)

## Pipeline

1. **Convert to EuRoC** - this produces the image tree ORB-SLAM3 reads:

       python3 scaradatum/convert_to_euroc.py     # edit SEQ_DIR / OUT_DIR
       # -> basalt_data/<seq>/mav0/{cam0,cam1}/data/<ts_ns>.png
       #    basalt_data/<seq>/mav0/{imu0,state_groundtruth_estimate0}

   Images must stay **PNG** and the file names must equal the timestamps in
   `times.txt`: ORB-SLAM3 hardcodes the `.png` extension and builds the path
   itself. `ffmpeg` must be on `PATH`.

2. **Generate the settings** (YAML + timestamp list):

       python3 scaradatum/generate_orbslam3_config.py --all
       # -> orbslam3_data/<seq>/ZEDX.yaml, times.txt

   `times.txt` holds one nanosecond timestamp per line and **no header** -
   ORB-SLAM3 uses the raw line as the image file name.

3. **Build ORB-SLAM3 once** (the docker image ships no binaries). The script
   clones into `../ORB_SLAM3`, applies the two required source patches and builds
   inside the container:

       chmod +x scaradatum/setup_orbslam3.sh scaradatum/run_orbslam3.sh
       scaradatum/setup_orbslam3.sh

4. **Run**:

       scaradatum/run_orbslam3.sh seq01 --stereo
       # -> outputs/orbslam3/seq01-stereo/f_seq01-stereo.txt   (every frame, TUM, ns)
       #    outputs/orbslam3/seq01-stereo/kf_seq01-stereo.txt  (keyframes)

5. **Evaluate** (ATE, rigid SE(3) alignment without scale):

       python3 scaradatum/eval_traj.py \
           outputs/orbslam3/seq01-stereo/f_seq01-stereo.txt \
           dataset_extracted/seq01/trajectory.txt --anchor 2

       python3 scaradatum/eval_all.py \
           --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
           --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2

6. **Export the deliverable** (TUM, ms timestamps, left-camera pose):

       python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 seq12
       # -> deliveries/<seq>.txt

## What ORB-SLAM3 needs at run time

Only five things:

| input | provided by |
|---|---|
| binary `Examples/Stereo/stereo_euroc` | `setup_orbslam3.sh` |
| vocabulary `Vocabulary/ORBvoc.txt` | the clone (DBoW2 bag of words, ~145 MB text) |
| settings `orbslam3_data/<seq>/ZEDX.yaml` | `generate_orbslam3_config.py` |
| `orbslam3_data/<seq>/times.txt` | `generate_orbslam3_config.py` |
| `basalt_data/<seq>/mav0/cam{0,1}/data/<ts>.png` | `convert_to_euroc.py` |

The EuRoC folder layout is not cosmetic: the example assembles the image path as
`<dataset>/mav0/cam0/data/<line from times.txt>.png`. A renamed folder or a
mismatched timestamp gives `Failed to load image`.

The IMU is not used in stereo mode, so `mav0/imu0/` and the `IMU.*` keys in the
YAML are inert leftovers (the generator used to serve the inertial mode too).

## The settings file

    Camera1.fx/fy/cx/cy         per sequence intrinsics from calibration.json
    Camera1.k1..k3, p1, p2      0 - the ZED images are already rectified
    Camera.width/height/fps     960x600 @ 30
    Stereo.T_c1_c2              right camera w.r.t. left, tx = 0.049958 m
    Stereo.ThDepth: 40.0        points beyond 40 x baseline (~2 m) count as far
    ORBextractor.*              2000 features, 8 levels, 1.2 scale, FAST 20/7

`Stereo.T_c1_c2` is the metric anchor of the whole system: metre-scale depth
comes from `z = fx * b / disparity` with `b = 5 cm`. `ThDepth` and the ORB
extractor are the two knobs that were tuned on `seq01`-`seq10`.

## How it works (stereo)

Three threads plus a multi-map `Atlas`:

1. **Tracking** (main thread, every frame). ORB features in both images (FAST +
   Harris, octree distribution over 8 pyramid levels, orientation by intensity
   centroid, 256-bit rotated BRIEF). Stereo matching along the epipolar line
   yields disparity and hence metric depth, so `StereoInitialization()` can build
   the first map directly - no monocular-style initialisation. Afterwards:
   constant-velocity prediction, matching against the reference keyframe,
   EPnP + RANSAC, motion-only bundle adjustment. On failure: relocalisation via
   DBoW2 place recognition.
2. **LocalMapping**. Keyframe insertion (>20 frames since the last one, or less
   than 90 % of the points tracked), map point culling, new triangulations, then
   **local bundle adjustment (g2o)** over the covisibility window and keyframe
   culling. This is why the final trajectory is better than the online estimate:
   the poses of all frames are corrected afterwards.
3. **LoopClosing**. DBoW2 query against all keyframes, candidate -> **Sim3**
   (Horn + RANSAC) -> consistency check -> loop correction and duplicate point
   fusion -> **essential-graph optimisation**, which spreads the error globally.

The output is `T_w_c` of the **left camera** for every frame, therefore directly
comparable to the ZED `trajectory.txt`. (The stereo-inertial example writes
body/IMU poses instead.)

## Source patches applied by setup_orbslam3.sh

1. `src/Tracking.cc`: the "mean acceleration must change by >0.5 m/s^2 between
   frames" gate is compiled out (`if (false && ...)`). At 0.06-0.21 m/s the gate
   never opens and the map stays empty.
2. `Examples/Stereo/stereo_euroc.cc`: viewer `true -> false` (no display in the
   container).

Both are idempotent `sed` edits, so re-running the script is safe;
`setup_orbslam3.sh --rebuild` recompiles without re-cloning.

## Why no fusion

Basalt VIO reaches 3.24 mm on `seq01` and 40.9 mm on `seq10`, ORB-SLAM3 1.80 mm
and 8.90 mm. Averaging the two does not help: the errors are systematic, not
independent, so a weighted mean only interpolates between them. The evaluated
fusion (interpolate, rigidly align, low-pass the residual, apply it to Basalt)
and its converters were removed - see the tag `with-basalt-fusion`.

## Validation results (seq01-seq10, stereo ORB-SLAM3)

ATE against the ZED ground truth after a rigid SE(3) alignment (no scale);
`drift` aligns on the first 2 s only. The GT noise itself is 0.27-0.83 mm.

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

`seq10` (fastest motion, 4.2 m path) is the only outlier. 3000 instead of 2000
features did not change it (9.09 vs 8.94 mm), so it is not a feature shortage.

## Notes

- **Why pure stereo.** Stereo-inertial never initialises on this data:
  `LocalMapping::InitializeIMU()` reports `Not enough motion for initializing`
  and the run yields a handful of poses. `IMU.fastInit: 1` does not help because
  the `Settings` loader used for `File.version: "1.0"` never reads that key -
  hence the source patch. Pure stereo tracks every frame and takes its metric
  scale from the baseline, which is all we need here.
- **Docker DNS.** With NordVPN active DNS fails inside the container;
  `--dns 1.1.1.1` fixes it, `--network host` does not. The build needs no network
  (clone on the host, build with `--network none`).
- **IMU gaps.** The recordings have 10-29 ms gaps in a nominally 200 Hz stream.
  `generate_orbslam3_config.py --uniform-imu` resamples them onto a gap-free grid
  and `run_orbslam3.sh --uniform-imu` uses that tree; irrelevant for stereo.
- The euroc example takes one settings file, so a multi-sequence run in a single
  process uses the first sequence's intrinsics. The numbers above come from one
  `--stereo` run per sequence.
