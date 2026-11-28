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

5. **Run ORB-SLAM3**:

       scaradatum/run_orbslam3.sh seq01
       # -> outputs/orbslam3/seq01/f_seq01.txt (all frames, IMU pose, TUM)
       #    outputs/orbslam3/seq01/kf_seq01.txt (keyframes)

6. **Evaluate** (ATE, SE(3) alignment without scale):

       python3 scaradatum/eval_traj.py \
           outputs/orbslam3/seq01/f_seq01.txt \
           dataset_extracted/seq01/trajectory.txt --anchor 2

   ORB-SLAM3 writes IMU/body poses, so compare against the IMU ground truth
   `basalt_data/<seq>/mav0/state_groundtruth_estimate0/data.csv` (EuRoC CSV is
   detected automatically) when you want an extrinsics-free comparison.

7. **Fuse Basalt and ORB-SLAM3**:

       python3 scaradatum/fuse_trajectories.py \
           --basalt results/seq01/trajectory_raw.txt \
           --orb outputs/orbslam3/seq01/f_seq01.txt \
           --out results/seq01/fused.txt \
           --calib basalt_data/seq01/basalt_calib.json --to-camera

## Notes

- **ORB-SLAM3 and slow motion.** `Tracking::StereoInitialization()` requires the
  mean acceleration to change by more than 0.5 m/s^2 between frames. The ZED
  sequences move at 0.06-0.21 m/s and never pass this gate, so the map stays
  empty and the output trajectory is blank. The vendored source is patched
  (`mFastInit = true`) and rebuilt; `ZEDX.yaml` also sets `IMU.fastInit: 1`.
- **Docker DNS.** Inside the container, DNS fails while NordVPN is active.
  `--network host` does not help; `--dns 1.1.1.1` does. The build itself needs
  no network (clone on the host, build with `--network none`).
- **IMU gaps.** The recordings have 10-29 ms gaps in a nominally 200 Hz stream.
  `--uniform-imu` resamples to a gap-free 200 Hz grid.
- Parameters (`Stereo.ThDepth`, `ORBextractor.nFeatures`, `IMU.Noise*`) are
  tuned on `seq01`-`seq10` with leave-one-out and then applied unchanged.
