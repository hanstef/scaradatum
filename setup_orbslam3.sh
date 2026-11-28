#!/usr/bin/env bash
# Clone, patch and build ORB-SLAM3 for this dataset.
#
# The docker image ships no binaries, so ORB-SLAM3 is cloned into ../ORB_SLAM3
# and built inside the container (no network needed at build time). Two source
# patches are applied, both required for this data:
#
#   1. src/Tracking.cc     - disable the "acceleration must change by >0.5 m/s^2
#                            between frames" gate; the ZED sequences move at
#                            0.06-0.21 m/s and the map would stay empty.
#   2. Examples/Stereo/stereo_euroc.cc
#                          - start the stereo example without the Pangolin
#                            viewer (headless container).
#
# Usage:
#   scaradatum/setup_orbslam3.sh          # clone (once), patch, build
#   scaradatum/setup_orbslam3.sh --rebuild  # recompile after a patch change
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/ORB_SLAM3"
IMAGE="${ORB_IMAGE:-jahaniam/orbslam3:ubuntu20_noetic_cpu}"
BRANCH="add_euroc_example.sh"

if [ ! -d "$SRC/.git" ]; then
  echo "cloning ORB-SLAM3 ($BRANCH) into $SRC"
  git clone --depth 1 -b "$BRANCH" https://github.com/jahaniam/ORB_SLAM3.git "$SRC"
fi

# Patch 1: ignore the acceleration gate (idempotent).
sed -i 's/if (!mFastInit && (mCurrentFrame/if (false \&\& (mCurrentFrame/' \
  "$SRC/src/Tracking.cc"

# Patch 2: run the stereo example headless (idempotent).
sed -i 's/ORB_SLAM3::System::STEREO, true)/ORB_SLAM3::System::STEREO, false)/' \
  "$SRC/Examples/Stereo/stereo_euroc.cc"

# Limit parallelism so the build does not run out of memory.
sed -i 's/make -j$/make -j4/' "$SRC/build.sh"

if [ -d "$SRC/build" ]; then
  BUILD_CMD='cd /ORB_SLAM3/build && make -j4'
else
  BUILD_CMD='cd /ORB_SLAM3 && ./build.sh'
fi

if [ "${1:-}" = "--rebuild" ] && [ -d "$SRC/build" ]; then
  BUILD_CMD='cd /ORB_SLAM3/build && make -j4'
fi

docker run --rm --network none -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$SRC:/ORB_SLAM3" "$IMAGE" bash -c "$BUILD_CMD"

echo
echo "built:"
ls -l "$SRC/Examples/Stereo/stereo_euroc" \
      "$SRC/Examples/Stereo-Inertial/stereo_inertial_euroc" \
      "$SRC/Vocabulary/ORBvoc.txt"
