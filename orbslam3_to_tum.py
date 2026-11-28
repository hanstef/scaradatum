#!/usr/bin/env python3
"""Convert ORB-SLAM3 output to the deliverable TUM format.

ORB-SLAM3 writes ``f_*.txt`` with nanosecond timestamps::

    timestamp_ns tx ty tz qx qy qz qw

The deliverable uses the ZED ground-truth convention::

    timestamp_ms tx ty tz qx qy qz qw

For the stereo (non-inertial) example the saved pose is the left-camera pose,
which matches ``trajectory.txt`` of the dataset directly.

Run:
    python3 scaradatum/orbslam3_to_tum.py \
        outputs/orbslam3/seq11-stereo/f_seq11-stereo.txt deliveries/seq11.txt
    python3 scaradatum/orbslam3_to_tum.py --batch --seqs seq11 seq12

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from eval_traj import read_trajectory  # noqa: E402


def write_tum_ms(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for t, p, q in rows:
            if q[3] < 0.0:
                q = tuple(-v for v in q)
            handle.write(
                f"{t * 1000.0:.3f} "
                f"{p[0]:.7f} {p[1]:.7f} {p[2]:.7f} "
                f"{q[0]:.7f} {q[1]:.7f} {q[2]:.7f} {q[3]:.7f}\n"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", nargs="?", help="ORB-SLAM3 f_*.txt")
    parser.add_argument("output", nargs="?", help="deliverable TUM file")
    parser.add_argument(
        "--batch", action="store_true",
        help="convert outputs/orbslam3/<seq>-stereo/f_<seq>-stereo.txt for every seq",
    )
    parser.add_argument("--seqs", nargs="*", default=[f"seq{n:02d}" for n in range(11, 21)])
    parser.add_argument(
        "--src", default="outputs/orbslam3/{seq}-stereo/f_{seq}-stereo.txt",
        help="batch input template",
    )
    parser.add_argument(
        "--dst", default="deliveries/{seq}.txt", help="batch output template"
    )
    args = parser.parse_args()

    if args.batch:
        for seq in args.seqs:
            src = PROJECT_ROOT / args.src.format(seq=seq)
            if not src.is_file():
                print(f"{seq}: missing {src}", file=sys.stderr)
                continue
            dst = PROJECT_ROOT / args.dst.format(seq=seq)
            rows = read_trajectory(src)
            write_tum_ms(dst, rows)
            try:
                shown = dst.relative_to(PROJECT_ROOT)
            except ValueError:
                shown = dst
            print(f"{seq}: {len(rows)} poses -> {shown}")
        return

    if not args.input or not args.output:
        parser.error("give INPUT and OUTPUT, or use --batch")
    rows = read_trajectory(Path(args.input).expanduser())
    dst = Path(args.output).expanduser()
    write_tum_ms(dst, rows)
    print(f"{len(rows)} poses -> {dst}")


if __name__ == "__main__":
    main()
