"use client";

import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Grid, Line, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { findPoseIndex, interpolatePose, poseToPoint } from "@/lib/playback";
import type {
  AlignMode,
  LoadedTrajectory,
  ReferenceData,
} from "@/lib/types";

type SceneProps = {
  reference: ReferenceData;
  trajectories: LoadedTrajectory[];
  selectedIds: Set<string>;
  alignMode: AlignMode;
  startMs: number;
  videoRef: RefObject<HTMLVideoElement | null>;
};

type Bounds = {
  center: [number, number, number];
  min: [number, number, number];
  size: number;
  distance: number;
};

function computeBounds(
  reference: ReferenceData,
  trajectories: LoadedTrajectory[],
  alignMode: AlignMode,
): Bounds {
  const points: [number, number, number][] = reference.poses.map(poseToPoint);
  for (const trajectory of trajectories) {
    const poses =
      alignMode === "aligned" ? trajectory.poses_aligned : trajectory.poses_raw;
    points.push(...poses.map(poseToPoint));
  }

  if (points.length === 0) {
    return { center: [0, 0, 0], min: [0, 0, 0], size: 1, distance: 3 };
  }

  const min: [number, number, number] = [
    Math.min(...points.map((point) => point[0])),
    Math.min(...points.map((point) => point[1])),
    Math.min(...points.map((point) => point[2])),
  ];
  const max: [number, number, number] = [
    Math.max(...points.map((point) => point[0])),
    Math.max(...points.map((point) => point[1])),
    Math.max(...points.map((point) => point[2])),
  ];
  const center: [number, number, number] = [
    (min[0] + max[0]) / 2,
    (min[1] + max[1]) / 2,
    (min[2] + max[2]) / 2,
  ];
  const size = Math.max(
    0.2,
    Math.hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]),
  );
  return { center, min, size, distance: size * 2.8 };
}

function CameraSetup({
  center,
  distance,
}: {
  center: [number, number, number];
  distance: number;
}) {
  const { camera } = useThree();

  useEffect(() => {
    camera.up.set(0, 0, 1);
    const direction = new THREE.Vector3(0.8, -1, 0.7).normalize();
    camera.position.set(
      center[0] + direction.x * distance,
      center[1] + direction.y * distance,
      center[2] + direction.z * distance,
    );
    camera.lookAt(center[0], center[1], center[2]);
  }, [camera, center, distance]);

  return null;
}

function ReferenceLine({ reference }: { reference: ReferenceData }) {
  const points = useMemo(
    () => reference.poses.map(poseToPoint),
    [reference.poses],
  );
  if (points.length < 2) {
    return null;
  }
  return (
    <Line
      points={points}
      color={reference.color}
      lineWidth={1.4}
      transparent
      opacity={0.42}
    />
  );
}

function ReferenceMarker({
  reference,
  startMs,
  videoRef,
}: {
  reference: ReferenceData;
  startMs: number;
  videoRef: RefObject<HTMLVideoElement | null>;
}) {
  const group = useRef<THREE.Group>(null);

  useFrame(() => {
    const video = videoRef.current;
    if (!video || !group.current) {
      return;
    }
    const timeMs = startMs + video.currentTime * 1000;
    const pose = interpolatePose(reference.poses, timeMs);
    if (!pose) {
      return;
    }
    group.current.position.set(pose[1], pose[2], pose[3]);
    group.current.quaternion.set(pose[4], pose[5], pose[6], pose[7]);
  });

  return (
    <group ref={group}>
      <mesh>
        <sphereGeometry args={[0.006, 12, 12]} />
        <meshBasicMaterial color={reference.color} transparent opacity={0.75} />
      </mesh>
      <axesHelper args={[0.06]} />
    </group>
  );
}

function TrajectoryLine({
  trajectory,
  alignMode,
  startMs,
  videoRef,
}: {
  trajectory: LoadedTrajectory;
  alignMode: AlignMode;
  startMs: number;
  videoRef: RefObject<HTMLVideoElement | null>;
}) {
  const poses = alignMode === "aligned" ? trajectory.poses_aligned : trajectory.poses_raw;
  const points = useMemo(() => poses.map(poseToPoint), [poses]);
  const [traveledCount, setTraveledCount] = useState(1);
  const lastCount = useRef(-1);
  const group = useRef<THREE.Group>(null);

  useFrame(() => {
    const video = videoRef.current;
    const timeMs = startMs + (video?.currentTime ?? 0) * 1000;
    const index = findPoseIndex(poses, timeMs);
    const nextCount = Math.max(1, index + 1);

    if (nextCount !== lastCount.current) {
      lastCount.current = nextCount;
      setTraveledCount(nextCount);
    }

    if (group.current) {
      const pose = interpolatePose(poses, timeMs);
      if (pose) {
        group.current.position.set(pose[1], pose[2], pose[3]);
        group.current.quaternion.set(pose[4], pose[5], pose[6], pose[7]);
      }
    }
  });

  if (points.length < 2) {
    return null;
  }

  const traveled = points.slice(
    0,
    Math.min(points.length, Math.max(1, traveledCount)),
  );

  return (
    <>
      <Line
        points={points}
        color={trajectory.color}
        lineWidth={1.2}
        transparent
        opacity={0.18}
      />
      {traveled.length >= 2 ? (
        <Line
          points={traveled}
          color={trajectory.color}
          lineWidth={2.6}
          transparent
          opacity={0.95}
        />
      ) : null}
      <group ref={group}>
        <mesh>
          <sphereGeometry args={[0.008, 12, 12]} />
          <meshBasicMaterial color={trajectory.color} />
        </mesh>
        <axesHelper args={[0.085]} />
      </group>
    </>
  );
}

export default function TrajectoryScene({
  reference,
  trajectories,
  selectedIds,
  alignMode,
  startMs,
  videoRef,
}: SceneProps) {
  const selected = useMemo(
    () => trajectories.filter((trajectory) => selectedIds.has(trajectory.id)),
    [trajectories, selectedIds],
  );
  const bounds = useMemo(
    () => computeBounds(reference, selected, alignMode),
    [reference, selected, alignMode],
  );
  const gridSize = Math.max(1, bounds.size * 3);
  const gridZ = bounds.min[2] - 0.01;

  return (
    <section className="panel scene-panel">
      <div className="panel-heading scene-heading">
        <div>
          <h2>3D trajectory</h2>
          <span className="panel-kicker">z-up · meters · orbit to inspect</span>
        </div>
        <div className="scene-legend">
          <span>
            <i style={{ backgroundColor: reference.color }} />
            {reference.label}
          </span>
          {selected.map((trajectory) => (
            <span key={trajectory.id}>
              <i style={{ backgroundColor: trajectory.color }} />
              {trajectory.label}
            </span>
          ))}
        </div>
      </div>

      <div className="scene-canvas">
        <Canvas
          dpr={[1, 2]}
          camera={{ fov: 42, near: 0.01, far: 100, position: [1, -1, 1] }}
          gl={{ antialias: true }}
          onCreated={({ camera }) => {
            camera.up.set(0, 0, 1);
          }}
        >
          <color attach="background" args={["#05070d"]} />
          <ambientLight intensity={1.3} />
          <directionalLight position={[2, -3, 4]} intensity={2.2} />
          <CameraSetup center={bounds.center} distance={bounds.distance} />

          <Grid
            args={[gridSize, gridSize]}
            position={[bounds.center[0], bounds.center[1], gridZ]}
            rotation={[Math.PI / 2, 0, 0]}
            cellSize={0.05}
            cellThickness={0.45}
            cellColor="#172033"
            sectionSize={0.25}
            sectionThickness={0.9}
            sectionColor="#273449"
            fadeDistance={Math.max(4, bounds.size * 10)}
            fadeStrength={1}
            infiniteGrid
          />

          <ReferenceLine reference={reference} />
          <ReferenceMarker
            reference={reference}
            startMs={startMs}
            videoRef={videoRef}
          />
          {selected.map((trajectory) => (
            <TrajectoryLine
              key={trajectory.id}
              trajectory={trajectory}
              alignMode={alignMode}
              startMs={startMs}
              videoRef={videoRef}
            />
          ))}

          <OrbitControls
            makeDefault
            enableDamping
            dampingFactor={0.08}
            target={bounds.center}
            minDistance={0.15}
            maxDistance={20}
          />
        </Canvas>

        {selected.length === 0 ? (
          <div className="scene-empty">
            Select a trajectory to draw it in 3D.
          </div>
        ) : null}
      </div>

      <div className="scene-footer">
        <span>Drag to orbit</span>
        <span>Scroll to zoom</span>
        <span>{alignMode === "aligned" ? "aligned view" : "raw view"}</span>
      </div>
    </section>
  );
}
