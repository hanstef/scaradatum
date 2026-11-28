#!/usr/bin/env bash
# Run the COLMAP pipeline inside the local pycolmap environment.
#
# Usage:
#   scaradatum/run_colmap.sh seq01
#   scaradatum/run_colmap.sh seq01 seq03 seq10
#   scaradatum/run_colmap.sh --all --method global
#
# Prepare the images first (convert_to_colmap.py) and install the environment
# once (setup_colmap.sh). Trajectories are written to
# outputs/colmap/<seq>/trajectory.txt (TUM, ms, left camera, metres).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv-colmap"
PY="$VENV/bin/python"

if [ ! -x "$PY" ]; then
  echo "error: $PY is missing; run $SCRIPT_DIR/setup_colmap.sh first" >&2
  exit 1
fi

export PYTHONUNBUFFERED=1
exec "$PY" "$SCRIPT_DIR/run_colmap.py" "$@"
