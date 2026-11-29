# ScaraDatum web demo

Local Next.js viewer for comparing predicted trajectories against a reference
(ground truth, or another estimate when no GT is available). The video is the
master clock: the 3D scene draws the traveled path and current pose while the
video plays.

## Quick start

From the `scaradatum/` repository root:

The default configs export a COLMAP layer as well, so generate
`outputs/colmap/<sequence>/trajectory.txt` first with the COLMAP quick start in
`../README.md` (or remove the `colmap_camera` entries temporarily).

```bash
conda activate hackatum
python3 export_web_data.py --config webapp/demo.config.json
python3 export_web_data.py --config webapp/demo.seq11.config.json

cd webapp
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

For a production build:

```bash
npm run build
npm start
```

## Data pipeline

The webapp never parses raw trajectory text at runtime. `export_web_data.py`
uses the alignment and metric functions from `visualize_trajectory.py` and
writes normalized JSON plus a compressed video proxy into
`webapp/public/demo/<sequence>/`.

The generated video proxy is H.264 `yuv420p` (4:2:0), which browsers can
decode; the source ZED videos are 4:4:4 and cannot be played reliably in a
browser. The exporter validates the proxy with `ffprobe` and fails if the pixel
format is wrong.

The 3D scene keeps the first ZED camera frame: **x right, y down, z forward**.
Its default view looks along the first reference pose's +Z axis with -Y as
screen-up, matching the video's starting orientation. **Reset view** restores
that view after orbiting.

All displayed trajectories use the exporter's **reference-aligned** poses. For
`seq01` the reference is the ZED ground truth (Basalt, ORB-SLAM3 and COLMAP are
all compared against it); for `seq11`, which has no ground truth, ORB-SLAM3 is
the reference and Basalt and COLMAP are compared against it. The demo does not
expose an unaligned/source-frame view; raw files such as
`results/<sequence>/trajectory_raw.txt` remain available as diagnostic data but
are not comparison layers.

The raw TUM files remain the source of truth. Re-run the exporter whenever a
trajectory changes:

```bash
# from webapp/
npm run export:data
```

Generated demo assets are intentionally ignored by git. The original videos are
never copied into the repository.

## Adding ORB-SLAM3, COLMAP or fusion

`seq01` already includes ORB-SLAM3 and COLMAP layers next to Basalt, all
compared against the ground truth. To add another algorithm, edit the sequence
config (`webapp/demo.config.json`) and add a trajectory entry:

```json
{
  "id": "orbslam3_camera",
  "label": "ORB-SLAM3",
  "algorithm": "ORB-SLAM3",
  "variant": "camera frame",
  "path": "deliveries/{sequence}.txt",
  "color": "#a78bfa"
}
```

The path must point to a TUM-style file:

```text
timestamp_ms tx ty tz qx qy qz qw
```

If the timestamps are in seconds, add `"time_scale": 1000.0` to that entry.
Then run `npm run export:data` and reload the page. The viewer is
algorithm-agnostic, so no component changes are required.

### COLMAP layer

`demo.config.json` and `demo.seq11.config.json` include the offline COLMAP
estimate from `outputs/colmap/{sequence}/trajectory.txt`:

```json
{
  "id": "colmap_camera",
  "label": "COLMAP",
  "algorithm": "COLMAP",
  "variant": "camera frame",
  "path": "outputs/colmap/{sequence}/trajectory.txt",
  "color": "#f59e0b"
}
```

Generate it once from the `scaradatum/` repository root with the top-level
COLMAP quick start:

```bash
./setup_colmap.sh
python3 convert_to_colmap.py seq01 seq11
./run_colmap.sh seq01 seq11 --method global
```

The result is already TUM (`timestamp_ms`, metres, left camera), so no
conversion is needed. Remove the `colmap_camera` entry if you do not want to run
COLMAP; otherwise `npm run export:data` fails when the trajectory is missing.

### Sequences without ground truth

`seq11` has no GT, so `webapp/demo.seq11.config.json` uses ORB-SLAM3 as the
reference, with Basalt and COLMAP as the estimates to compare:

```json
{
  "sequence": "seq11",
  "reference": "deliveries/{sequence}.txt",
  "reference_label": "ORB-SLAM3 (reference)",
  "reference_color": "#a78bfa",
  "trajectories": [
    {
      "id": "basalt_camera",
      "label": "Basalt camera",
      "algorithm": "Basalt",
      "variant": "camera frame",
      "path": "results/{sequence}/trajectory.txt",
      "color": "#38bdf8"
    },
    {
      "id": "colmap_camera",
      "label": "COLMAP",
      "algorithm": "COLMAP",
      "variant": "camera frame",
      "path": "outputs/colmap/{sequence}/trajectory.txt",
      "color": "#f59e0b"
    }
  ]
}
```

`reference_label` and `reference_color` default to `Ground truth` / `#9ca3af`
when omitted. The metrics table, error charts, and 3D legend all name the
configured reference, so a GT-less comparison is not mislabelled.

## Controls

- Space: play/pause
- Left/Right: seek by 100 ms
- F: fullscreen
- Esc: exit presentation mode
- Click the error charts to seek the video
- Use **Reset view** below the 3D scene to return to the video-aligned camera

On desktop, the video, 3D view, and error charts share one workspace row so
they can be watched together. The metrics table sits below that workspace and
reports mean and RMSE errors for position and orientation, worst-case errors,
and frame coverage for each trajectory. Expanding a row reveals the full error
distribution (MSE, median, standard deviation, min, p95, and final error).
Presentation mode shows only the video and 3D view.

## Troubleshooting

If the viewer shows **Demo data not available**:

- Transient network and 5xx failures are retried automatically twice. Use the
  **Retry** button if the dev server was restarting or you just switched
  branches.
- Confirm `webapp/public/demo/index.json` lists the sequence and that its
  `meta.json`, `reference.json`, and trajectory JSON files exist. The error
  message includes the URL that failed.
- If you generated demo data while `next dev` was running, reload the page or
  restart the dev server so it picks up the new files under `public/`.
- A 4xx response is not retried; run `npm run export:data` to create the
  missing asset.

## Structure

- `components/DemoViewer.tsx` — page state, data loading, keyboard shortcuts
- `components/TrajectoryScene.tsx` — React Three Fiber scene and animated trails
- `components/VideoPane.tsx` — video and playback controls
- `components/ErrorCharts.tsx` — synchronized position/orientation error charts
- `components/MetricsPanel.tsx` — aligned comparison table
- `components/TrajectorySelector.tsx` — reference-aligned trajectory layer controls
- `demo.config.json` — seq01 (GT reference: Basalt + ORB-SLAM3 + COLMAP)
- `demo.seq11.config.json` — seq11 (no GT: ORB-SLAM3 reference, Basalt + COLMAP)
- `lib/playback.ts` — timestamp interpolation and binary search
- `lib/quaternion.ts` — quaternion normalization and slerp
