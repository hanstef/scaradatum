# ScaraDatum web demo

Local Next.js viewer for comparing predicted trajectories against ground truth.
The video is the master clock: the 3D scene draws the traveled path and current
pose while the video plays.

## Quick start

From the repository root:

```bash
conda activate hackatum
python3 export_web_data.py --sequence seq01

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

All displayed trajectories use the exporter's **GT-aligned** poses. The demo
does not expose an unaligned/source-frame view; raw files such as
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

## Adding ORB-SLAM3 or fusion

Edit `webapp/demo.config.json` and add a trajectory entry:

```json
{
  "id": "orbslam3",
  "label": "ORB-SLAM3",
  "algorithm": "ORB-SLAM3",
  "variant": "camera frame",
  "path": "results/{sequence}/orbslam3.txt",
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

## Structure

- `components/DemoViewer.tsx` — page state, data loading, keyboard shortcuts
- `components/TrajectoryScene.tsx` — React Three Fiber scene and animated trails
- `components/VideoPane.tsx` — video and playback controls
- `components/ErrorCharts.tsx` — synchronized position/orientation error charts
- `components/MetricsPanel.tsx` — aligned comparison table
- `components/TrajectorySelector.tsx` — GT-aligned trajectory layer controls
- `lib/playback.ts` — timestamp interpolation and binary search
- `lib/quaternion.ts` — quaternion normalization and slerp
