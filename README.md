# scaradatum

Stereo trajectory estimation for the ZED X Mini dataset with ORB-SLAM3, an
independent COLMAP bundle-adjustment pipeline, and late trajectory fusion.

Sequences `seq01`-`seq10` ship a ground-truth `trajectory.txt` and are used for
validation only. `seq11`-`seq20` have no ground truth; their trajectories are the
deliverable (TUM, `timestamp_ms tx ty tz qx qy qz qw`, left-camera pose).

## Pipelines

- **ORB-SLAM3 stereo** - the primary tracker. Metric depth comes from the 5 cm
  ZED baseline; runs on CPU inside Docker.
- **COLMAP 4.x** - offline global Structure-from-Motion over all frames and both
  cameras, with the metric scale recovered from the stereo baseline. Different
  front end (SIFT) and optimiser (global BA), so it is an independent estimate.
- **Basalt VIO** - *optional* visual-inertial pipeline, kept for comparison.
- **Trajectory fusion** - `fusion_traj.py` aligns COLMAP, ORB-SLAM3 and Basalt to
  COLMAP and writes weighted and robust-consensus estimates.
- **Submission export** - `export_submission.py` validates the robust-fusion
  trajectories against each sequence's `timestamps.csv` and writes the Task 1 TUM
  files and zip.
- **Evaluation and visualisation** - ATE/drift tables, 3D comparison plots, and a
  local Next.js web demo with a per-metric implementation leaderboard.

## Results

Stereo ORB-SLAM3 reaches 1.1-2.0 mm ATE on `seq01`-`seq10` (`seq10` is an outlier
at 8.9 mm). COLMAP reaches 1.73 mm on `seq01` and 8.29 mm on `seq10`; it is level
with ORB-SLAM3, not a lower error floor. Full tables in
[DOCUMENTATION.md](DOCUMENTATION.md#results).

## Documentation

- [Quick start](DOCUMENTATION.md#quick-start) - ORB-SLAM3, COLMAP, fusion and web demo setup.
- [Script reference and end-to-end workflow](DOCUMENTATION.md)
- [Results](DOCUMENTATION.md#results)
- [COLMAP pipeline](DOCUMENTATION.md#colmap-pipeline)
- [Trajectory fusion](DOCUMENTATION.md#trajectory-fusion)
- [Submission export](DOCUMENTATION.md#submission-export)
- [Web demo](webapp/README.md)
