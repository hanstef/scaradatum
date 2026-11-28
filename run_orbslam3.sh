#!/usr/bin/env bash
# Run ORB-SLAM3 stereo-inertial on ZED sequences inside the CPU docker image.
#
# Usage:
#   scaradatum/run_orbslam3.sh seq01
#   scaradatum/run_orbslam3.sh seq01 --uniform-imu
#   scaradatum/run_orbslam3.sh seq01 seq02 seq03     # one process, shared Atlas
#
# Results go to outputs/orbslam3/<name>/f_<name>.txt (every frame, TUM, IMU/body
# pose, timestamps in ns) and kf_<name>.txt (keyframes). The ORB_SLAM3 build
# must exist first: the docker image ships no binaries.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${ORB_IMAGE:-jahaniam/orbslam3:ubuntu20_noetic_cpu}"
BIN=/ORB_SLAM3/Examples/Stereo-Inertial/stereo_inertial_euroc
VOCAB=/ORB_SLAM3/Vocabulary/ORBvoc.txt

use_uniform=0
use_stereo=0
seqs=()
for arg in "$@"; do
  case "$arg" in
    --uniform-imu) use_uniform=1 ;;
    --stereo) use_stereo=1 ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) seqs+=("$arg") ;;
  esac
done

if [ "$use_stereo" -eq 1 ]; then
  BIN=/ORB_SLAM3/Examples/Stereo/stereo_euroc
else
  BIN=/ORB_SLAM3/Examples/Stereo-Inertial/stereo_inertial_euroc
fi

if [ "${#seqs[@]}" -eq 0 ]; then
  echo "usage: $0 <seq> [<seq> ...] [--uniform-imu] [--stereo]" >&2
  exit 2
fi
HOST_BIN="$ROOT$BIN"
if [ ! -x "$HOST_BIN" ]; then
  echo "error: $HOST_BIN is missing (build ORB-SLAM3 first)" >&2
  exit 1
fi
if [ ! -f "$ROOT/ORB_SLAM3/Vocabulary/ORBvoc.txt" ]; then
  echo "error: vocabulary missing at $ROOT/ORB_SLAM3/Vocabulary/ORBvoc.txt" >&2
  exit 1
fi

tag=""
if [ "$use_stereo" -eq 1 ]; then
  tag="-stereo"
fi
if [ "$use_uniform" -eq 1 ]; then
  tag="${tag}-uniform"
fi
name="$(IFS=-; echo "${seqs[*]}")$tag"
out="$ROOT/outputs/orbslam3/$name"
mkdir -p "$out"

args=()
for seq in "${seqs[@]}"; do
  if [ "$use_uniform" -eq 1 ]; then
    data="/data/orbslam3_data/$seq"   # mav0/ with gap-free IMU
  else
    data="/data/euroc_data/$seq"      # original EuRoC data
  fi
  if [ ! -f "$ROOT/orbslam3_data/$seq/times.txt" ]; then
    echo "error: run generate_orbslam3_config.py for $seq first" >&2
    exit 1
  fi
  args+=("$data" "/data/orbslam3_data/$seq/times.txt")
done

echo "running ORB-SLAM3 on: ${seqs[*]} (stereo=$use_stereo, uniform_imu=$use_uniform)"

# NOTE: the example takes a single settings file for all sequences, so in the
# multi-sequence case the first sequence's intrinsics are used for every one.
docker run --rm --dns 1.1.1.1 -u "$(id -u):$(id -g)" \
  -v "$ROOT/ORB_SLAM3:/ORB_SLAM3" \
  -v "$ROOT:/data" \
  -w "/data/outputs/orbslam3/$name" \
  "$IMAGE" "$BIN" "$VOCAB" \
  "/data/orbslam3_data/${seqs[0]}/ZEDX.yaml" \
  "${args[@]}" "$name"

echo
for f in "$out"/f_*.txt "$out"/kf_*.txt; do
  [ -f "$f" ] && echo "wrote $f ($(wc -l < "$f") poses)"
done
