export type Pose = [
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
];

export type TrajectoryMetrics = Record<string, number>;

export type TrajectoryData = {
  id: string;
  label: string;
  algorithm: string;
  variant: string;
  source: string;
  poses_raw: Pose[];
  poses_aligned: Pose[];
  errors: {
    t_ms: number[];
    pos_m: number[];
    ori_deg: number[];
    dt_ms: number[];
  };
  metrics: TrajectoryMetrics;
  matched_frames: number;
  reference_frames: number;
  estimate_frames: number;
  coverage: number;
  max_dt_ms: number;
};

export type LoadedTrajectory = TrajectoryData & {
  color: string;
};

export type ReferenceData = {
  label: string;
  color: string;
  source?: string;
  poses: Pose[];
};

export type TrajectoryEntry = {
  id: string;
  label: string;
  algorithm: string;
  variant: string;
  color: string;
  file: string;
  source: string;
};

export type SequenceMeta = {
  schema_version: number;
  sequence: string;
  title: string;
  video: {
    src: string;
    poster: string | null;
    start_ms: number;
    duration_s: number;
    fps: number;
  };
  reference: {
    label: string;
    color: string;
    file: string;
    source?: string;
  };
  trajectories: TrajectoryEntry[];
};

export type DemoIndex = {
  sequences: Array<{
    id: string;
    label: string;
    meta: string;
  }>;
};

export type DemoData = {
  meta: SequenceMeta;
  reference: ReferenceData;
  trajectories: LoadedTrajectory[];
};

export type StatsTrajectory = {
  id: string;
  label: string;
  algorithm: string;
  variant: string;
  color: string;
  source: string;
  metrics: TrajectoryMetrics;
  matched_frames: number;
  reference_frames: number;
  estimate_frames: number;
  coverage: number;
  max_dt_ms: number;
};

export type StatsSkippedTrajectory = {
  id: string;
  label: string;
  reason: string;
};

export type StatsSequence = {
  id: string;
  title: string;
  reference: {
    label: string;
    source?: string;
    frames: number;
  };
  trajectories: StatsTrajectory[];
  skipped?: StatsSkippedTrajectory[];
};

export type StatsData = {
  schema_version: number;
  title?: string;
  sequences: StatsSequence[];
};
