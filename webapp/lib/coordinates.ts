import type { Pose } from "./types";

// The trajectory data is expressed in the first ZED camera frame:
// x right, y down, z forward. The 3D scene keeps that convention and derives
// its default camera basis from the first reference pose, so positions and
// quaternions can be used directly.
export function posePosition(pose: Pose): [number, number, number] {
  return [pose[1], pose[2], pose[3]];
}

export function poseOrientation(pose: Pose): [number, number, number, number] {
  return [pose[4], pose[5], pose[6], pose[7]];
}

export function posePoints(poses: Pose[]): [number, number, number][] {
  return poses.map(posePosition);
}
