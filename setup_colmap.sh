#!/usr/bin/env bash
# Create the pycolmap environment used by run_colmap.py.
#
# Usage:
#   scaradatum/setup_colmap.sh
#
# The venv lives next to the scripts (.venv-colmap/) and is ignored by git. No
# CUDA is needed: pycolmap wheels run SIFT extraction, matching and SfM on CPU.
#
# The wheels require Python >= 3.10. With uv (recommended, especially on macOS)
# the script downloads a matching Python 3.12 if needed; without uv it falls
# back to `python3 -m venv` and checks the version.
#
# Loop detection is disabled by default: the vocabulary trees linked from the
# COLMAP website are still flann-based, while COLMAP 4.x expects a faiss index
# (it aborts with "Failed to read faiss index"). run_colmap.py therefore matches
# long-range image pairs instead, which covers the loop closures in these short
# 20 s sequences. Pass --vocab-tree with a COLMAP-4 tree to enable retrieval.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$SCRIPT_DIR/.venv-colmap"
PYTHON_VERSION="${PYTHON_VERSION:-3.12}"
PYTHON="${PYTHON:-python3}"

if [ ! -x "$VENV/bin/python" ]; then
  echo "creating $VENV"
  if command -v uv >/dev/null 2>&1; then
    uv venv --python "$PYTHON_VERSION" "$VENV"
  else
    if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
      echo "error: $("$PYTHON" -V 2>&1) is too old; pycolmap needs Python >= 3.10" >&2
      echo "       install uv (brew install uv) or python@3.12," >&2
      echo "       or run: PYTHON=python3.12 $0" >&2
      exit 1
    fi
    "$PYTHON" -m venv "$VENV"
  fi
fi

echo "installing pycolmap"
if command -v uv >/dev/null 2>&1; then
  uv pip install --python "$VENV/bin/python" pycolmap
else
  "$VENV/bin/python" -m pip install --upgrade pip pycolmap
fi

"$VENV/bin/python" - <<'PY'
import platform
import sys

import pycolmap

print(f"pycolmap {pycolmap.__version__} ready "
      f"(Python {sys.version.split()[0]}, {platform.machine()})")
PY
echo
echo "next:"
echo "  python3 $SCRIPT_DIR/convert_to_colmap.py seq01"
echo "  $SCRIPT_DIR/run_colmap.sh seq01 --method global"
