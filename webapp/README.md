# ScaraDatum web demo

Local Next.js viewer for comparing predicted trajectories against a reference
(ground truth, or another estimate when no GT is available). The video is the
master clock: the 3D scene draws the traveled path and current pose while the
video plays.

The app also has a `/stats` page that ranks every configured implementation
(Basalt, ORB-SLAM3, COLMAP, and future additions) across the validation
sequences.

## Quick start

From the `scaradatum/` repository root:

The default configs also include COLMAP and fused layers, so generate
`outputs/colmap/<sequence>/trajectory.txt`,
`outputs/fusion/<sequence>/weighted.txt`, and
`outputs/fusion/<sequence>/robust_pair.txt` first with the top-level COLMAP and
fusion quick starts (or remove those entries temporarily).

```bash
conda activate hackatum
python3 export_web_data.py --config webapp/demo.config.json
python3 export_web_data.py --config webapp/demo.seq11.config.json
python3 export_stats.py --config webapp/stats.config.json

cd webapp
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) for the viewer and
[http://localhost:3000/stats](http://localhost:3000/stats) for the
implementation leaderboard.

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
`seq01` the reference is the ZED ground truth (Basalt, ORB-SLAM3, COLMAP and the
two fusion layers are all compared against it); for `seq11`, which has no ground
truth, ORB-SLAM3 is the reference and Basalt, COLMAP and the fusion layers are
compared against it. The demo does not expose an unaligned/source-frame view;
raw files such as `results/<sequence>/trajectory_raw.txt` remain available as
diagnostic data but are not comparison layers.

The raw TUM files remain the source of truth. Re-run the exporter whenever a
trajectory changes:

```bash
# from webapp/
npm run export:data
```

Generated demo assets are intentionally ignored by git. The original videos are
never copied into the repository.

## Stats page

`/stats` compares every implementation in `webapp/stats.config.json` across the
validation sequences. It shows:

- a head-to-head summary per implementation (metrics led, metric wins,
  mean position RMSE, and sequence availability);
- the overall best implementation per metric, using the **common sequences**
  where every compared implementation has a value;
- a wins matrix with the number of sequences where each implementation had the
  best value per metric;
- per-sequence results with the best value per metric highlighted.

The page reads `webapp/public/demo/stats.json`, a compact metrics-only file
written by `export_stats.py` (no per-frame poses or error arrays). Refresh it
with:

```bash
# from webapp/, with the hackatum conda environment active
npm run export:stats
```

`npm run export:data` also regenerates it alongside the viewer assets. The
default `stats.config.json` covers `seq01`–`seq10` against the ground truth and
includes Basalt, ORB-SLAM3, and COLMAP. `seq11` is intentionally excluded: it
has no ground truth, so `demo.seq11.config.json` uses ORB-SLAM3 as the viewer
reference, and comparing ORB-SLAM3 against itself on `/stats` would not be
meaningful. To add it anyway, give the sequence its own `reference` and
`reference_label` override as shown below — but expect the reference
implementation to win every metric with zero error.

Fusion layers are not part of the default `stats.config.json` even though the
demo configs include them. If you generate
`outputs/fusion/{sequence}/weighted.txt` and `robust_pair.txt` for the
validation sequences and want them ranked, add matching entries to the stats
config and rerun the exporter.

To add an implementation, append an entry to `webapp/stats.config.json` and
rerun the exporter. The page groups implementations by `algorithm` and
`variant` automatically; no component changes are required. When one algorithm
has a single variant it is shown under its short name (for example `Basalt`);
multiple variants are disambiguated (`Basalt · IMU frame`).

Sequences can be plain strings or objects with per-sequence overrides:

```json
{
  "sequences": [
    "seq01",
    {
      "id": "seq11",
      "reference": "deliveries/{sequence}.txt",
      "reference_label": "ORB-SLAM3 (reference)"
    }
  ]
}
```

A missing trajectory file is skipped with a warning and listed under the
sequence as **Missing** on the stats page, so a partial dataset still produces
useful stats. Use `--replace` to drop sequences from an existing `stats.json`
that are not part of the current run.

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
algorithm-agnostic, so no component changes are required. To include the same
implementation on `/stats`, add the entry to `webapp/stats.config.json` and run
`npm run export:stats`.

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

### Fusion layers

The two fused trajectories are generated by `fusion_traj.py`:

```bash
conda run -n hackatum python3 fusion_traj.py seq01 seq11 --mode both
```

The default weighted layer fuses COLMAP 0.35 / ORB-SLAM3 0.65, the best fixed
pair over `seq01`-`seq10`. The robust layer uses a 4 mm agreement threshold,
a 2.5 pairwise distance ratio, equal closest-pair averaging, and a medoid
fallback. Generate the equal-weight comparison with:

```bash
conda run -n hackatum python3 fusion_traj.py seq01 seq11 \
    --mode weighted --weights colmap=0.50,orbslam3=0.50 --tag equal
```

The configs include:

```json
{
  "id": "fusion_weighted",
  "label": "Fusion weighted",
  "algorithm": "Fusion",
  "variant": "COLMAP + ORB-SLAM3",
  "path": "outputs/fusion/{sequence}/weighted.txt",
  "color": "#22c55e"
},
{
  "id": "fusion_robust",
  "label": "Fusion robust pair",
  "algorithm": "Fusion",
  "variant": "3-way consensus",
  "path": "outputs/fusion/{sequence}/robust_pair.txt",
  "color": "#ef4444"
}
```

On `seq11`, ORB-SLAM3 is both a fusion input and the reference, so the fusion
metrics there are circular; the layers remain useful for visual comparison but
not as independent accuracy evidence. The generated `outputs/fusion/` files are
not committed.

### Sequences without ground truth

`seq11` has no GT, so `webapp/demo.seq11.config.json` uses ORB-SLAM3 as the
reference, with Basalt, COLMAP and the two fusion layers as the estimates to
compare:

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
    },
    {
      "id": "fusion_weighted",
      "label": "Fusion weighted",
      "algorithm": "Fusion",
      "variant": "COLMAP + ORB-SLAM3",
      "path": "outputs/fusion/{sequence}/weighted.txt",
      "color": "#22c55e"
    },
    {
      "id": "fusion_robust",
      "label": "Fusion robust pair",
      "algorithm": "Fusion",
      "variant": "3-way consensus",
      "path": "outputs/fusion/{sequence}/robust_pair.txt",
      "color": "#ef4444"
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
- On `/stats`, **Stats data not available** means
  `webapp/public/demo/stats.json` is missing. Run `npm run export:stats` from
  `webapp/` and reload. `npm run export:data` also creates it.

## Structure

- `app/stats/page.tsx` — stats route and page metadata
- `components/DemoViewer.tsx` — page state, data loading, keyboard shortcuts
- `components/StatsView.tsx` — implementation leaderboards and per-sequence results
- `components/DataStateCards.tsx` — shared loading and error cards
- `components/TrajectoryScene.tsx` — React Three Fiber scene and animated trails
- `components/VideoPane.tsx` — video and playback controls
- `components/ErrorCharts.tsx` — synchronized position/orientation error charts
- `components/MetricsPanel.tsx` — aligned comparison table
- `components/TrajectorySelector.tsx` — reference-aligned trajectory layer controls
- `demo.config.json` — seq01 (GT reference: Basalt + ORB-SLAM3 + COLMAP + fusion)
- `demo.seq11.config.json` — seq11 (no GT: ORB-SLAM3 reference, Basalt + COLMAP + fusion)
- `stats.config.json` — seq01–seq10 implementations included on `/stats`
- `lib/metrics.ts` — shared metric definitions and formatting
- `lib/stats.ts` — stats aggregation (wins, common-sequence means, leads)
- `lib/playback.ts` — timestamp interpolation and binary search
- `lib/quaternion.ts` — quaternion normalization and slerp
