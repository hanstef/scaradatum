# scaradatum

Stereo-inertial trajectory estimation for the ZED X Mini dataset: Basalt (VIO)
fused with ORB-SLAM3 (global/loop-closure consistency).

Sequences `seq01`-`seq10` ship a ground-truth `trajectory.txt` and are used for
validation only. `seq11`-`seq20` have no ground truth; their trajectories are the
deliverable (TUM, `timestamp_ms tx ty tz qx qy qz qw`, left-camera pose).

## Data layout

Input (per sequence, in `dataset_extracted/<seq>/`):

    calibration.json   imu.csv (gyro in deg/s)   timestamps.csv
    left.mp4           right.mp4                 trajectory.txt (optional GT)

## Pipeline

1. **Convert to EuRoC** (shared by Basalt and ORB-SLAM3):

       python3 scaradatum/convert_to_euroc.py     # edit SEQ_DIR / OUT_DIR
       # -> basalt_data/<seq>/mav0/{cam0,cam1,imu0,state_groundtruth_estimate0}
       #    basalt_data/<seq>/basalt_calib.json

   Images must stay **PNG**: ORB-SLAM3 hardcodes the `.png` extension.

2. **Run Basalt** (teammate), then convert its output:

       python3 scaradatum/convert_basalt_trajectory.py

3. **Generate the ORB-SLAM3 settings** (YAML + timestamp list):

       python3 scaradatum/generate_orbslam3_config.py --all --uniform-imu
       # -> orbslam3_data/<seq>/ZEDX.yaml, times.txt, mav0/ (gap-free IMU)

4. **Build ORB-SLAM3 once** (the docker image ships no binaries):

       mkdir -p ORB_SLAM3
       git clone --depth 1 -b add_euroc_example.sh \
           https://github.com/jahaniam/ORB_SLAM3.git ORB_SLAM3
       docker run --rm --network none -u "$(id -u):$(id -g)" -e HOME=/tmp \
           -v "$PWD/ORB_SLAM3:/ORB_SLAM3" \
           jahaniam/orbslam3:ubuntu20_noetic_cpu \
           bash -c 'cd /ORB_SLAM3 && ./build.sh'
       chmod +x scaradatum/run_orbslam3.sh

5. **Run ORB-SLAM3** (pure stereo; see the note below on inertial mode):

       scaradatum/run_orbslam3.sh seq01 --stereo
       # -> outputs/orbslam3/seq01-stereo/f_seq01-stereo.txt  (left-camera pose, TUM, ns)
       #    outputs/orbslam3/seq01-stereo/kf_seq01-stereo.txt (keyframes)
       #
       # scaradatum/run_orbslam3.sh seq01               (stereo-inertial, see notes)

6. **Evaluate** (ATE, SE(3) alignment without scale):

       python3 scaradatum/eval_traj.py \
           outputs/orbslam3/seq01-stereo/f_seq01-stereo.txt \
           dataset_extracted/seq01/trajectory.txt --anchor 2

       # table over the validation sequences
       python3 scaradatum/eval_all.py \
           --est 'outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt' \
           --gt  'dataset_extracted/{seq}/trajectory.txt' --anchor 2

   The stereo example writes **left-camera** poses, so it compares directly with
   the ZED `trajectory.txt`. The stereo-inertial example writes **IMU/body**
   poses and must be compared with
   `basalt_data/<seq>/mav0/state_groundtruth_estimate0/data.csv` (EuRoC CSV is
   detected automatically).

7. **Fuse Basalt and ORB-SLAM3**:

       python3 scaradatum/fuse_trajectories.py \
           --basalt results/seq01/trajectory_raw.txt \
           --orb outputs/orbslam3/seq01/f_seq01.txt \
           --out results/seq01/fused.txt \
           --calib basalt_data/seq01/basalt_calib.json --to-camera

8. **Export the deliverable** (TUM, ms timestamps, left-camera pose):

       python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 seq12
       # -> deliveries/<seq>.txt

## Notes

- **Why pure stereo.** With the slow ZED motion (0.06-0.21 m/s) the
  stereo-inertial pipeline never initialises: `Tracking::StereoInitialization()`
  demands a >0.5 m/s^2 change in mean acceleration between frames, and
  `LocalMapping::InitializeIMU()` then reports `Not enough motion for
  initializing`. The vendored source is patched (`if (false && ...)`) and
  `IMU.fastInit: 1` is written, but the gravity/scale estimate still fails, so
  stereo-inertial produces a handful of poses at best. The **stereo** example
  tracks all frames (and its viewer flag is patched to `false` for headless
  operation). It yields metric scale from the 5 cm baseline and loop closures.
- **Docker DNS.** Inside the container, DNS fails while NordVPN is active.
  `--network host` does not help; `--dns 1.1.1.1` does. The build itself needs
  no network (clone on the host, build with `--network none`).
- **IMU gaps.** The recordings have 10-29 ms gaps in a nominally 200 Hz stream.
  `--uniform-imu` resamples to a gap-free 200 Hz grid.
- Parameters (`Stereo.ThDepth`, `ORBextractor.nFeatures`, `IMU.Noise*`) are
  tuned on `seq01`-`seq10` with leave-one-out and then applied unchanged.

## Validation results (seq01-seq10, stereo ORB-SLAM3)

ATE against the ZED ground truth after a rigid SE(3) alignment (no scale);
`drift` aligns only on the first 2 s. GT noise itself is ~0.3-0.8 mm.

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

`seq10` (fastest motion, 4.2 m path) is the only outlier. On `seq01` Basalt VIO
reaches 3.24 mm and fusion does not beat ORB-SLAM3 alone (3.24 -> 1.80 mm):
the two errors are systematic, not independent, so weighted averaging only
interpolates. Basalt on `seq10` is 40.9 mm. Conclusion: for this dataset the
stereo ORB-SLAM3 trajectory is the primary estimate; the fusion module remains
useful when Basalt is the stronger local odometry (e.g. with `basalt_opt`).
