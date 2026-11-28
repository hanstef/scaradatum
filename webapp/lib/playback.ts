import { slerp, type Quat } from "./quaternion";
import type { Pose } from "./types";

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function findPoseIndex(poses: Pose[], timeMs: number): number {
  if (poses.length === 0) {
    return -1;
  }
  if (timeMs <= poses[0][0]) {
    return 0;
  }
  if (timeMs >= poses[poses.length - 1][0]) {
    return poses.length - 1;
  }

  let low = 0;
  let high = poses.length - 1;
  while (low + 1 < high) {
    const mid = Math.floor((low + high) / 2);
    if (poses[mid][0] <= timeMs) {
      low = mid;
    } else {
      high = mid;
    }
  }
  return low;
}

export function interpolatePose(poses: Pose[], timeMs: number): Pose | null {
  if (poses.length === 0) {
    return null;
  }
  const index = findPoseIndex(poses, timeMs);
  if (index < 0) {
    return null;
  }
  if (index >= poses.length - 1) {
    return poses[poses.length - 1];
  }

  const a = poses[index];
  const b = poses[index + 1];
  const span = b[0] - a[0];
  const u = span > 0 ? clamp((timeMs - a[0]) / span, 0, 1) : 0;

  const qa: Quat = [a[4], a[5], a[6], a[7]];
  const qb: Quat = [b[4], b[5], b[6], b[7]];
  const q = slerp(qa, qb, u);

  return [
    timeMs,
    a[1] + (b[1] - a[1]) * u,
    a[2] + (b[2] - a[2]) * u,
    a[3] + (b[3] - a[3]) * u,
    q[0],
    q[1],
    q[2],
    q[3],
  ];
}

export function poseToPoint(pose: Pose): [number, number, number] {
  return [pose[1], pose[2], pose[3]];
}

export function poseQuaternion(pose: Pose): Quat {
  return [pose[4], pose[5], pose[6], pose[7]];
}

export function formatSeconds(seconds: number): string {
  const safe = Math.max(0, seconds);
  const minutes = Math.floor(safe / 60);
  const rest = safe - minutes * 60;
  return `${minutes}:${rest.toFixed(2).padStart(5, "0")}`;
}
