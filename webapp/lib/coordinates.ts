import type { Pose } from "./types";

// The trajectory data is z-up. The 3D scene keeps that convention and sets
// camera.up to (0, 0, 1), so positions and quaternions can be used directly.
export function posePosition(pose: Pose): [number, number, number] {
  return [pose[1], pose[2], pose[3]];
}

export function poseOrientation(pose: Pose): [number, number, number, number] {
  return [pose[4], pose[5], pose[6], pose[7]];
}

export function posePoints(poses: Pose[]): [number, number, number][] {
  return poses.map(posePosition);
}
