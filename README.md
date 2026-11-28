# scaradatum

Stereo trajectory estimation for the ZED X Mini dataset with ORB-SLAM3.

Sequences `seq01`-`seq10` ship a ground-truth `trajectory.txt` and are used for
validation only. `seq11`-`seq20` have no ground truth; their trajectories are the
deliverable (TUM, `timestamp_ms tx ty tz qx qy qz qw`, left-camera pose).

See [DOCUMENTATION.md](DOCUMENTATION.md) for script usage, flags, and the end-to-end workflow.

For the local synchronized video + 3D trajectory comparison demo, see [webapp/README.md](webapp/README.md).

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
