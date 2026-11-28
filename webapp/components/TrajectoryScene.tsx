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
  max: [number, number, number];
  size: number;
  distance: number;
};

type ViewSetup = {
  position: [number, number, number];
  target: [number, number, number];
  up: [number, number, number];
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
    return {
      center: [0, 0, 0],
      min: [0, 0, 0],
      max: [0, 0, 0],
      size: 1,
      distance: 3,
    };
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
  return { center, min, max, size, distance: size * 2.8 };
}

function computeView(reference: ReferenceData, bounds: Bounds): ViewSetup {
  const first = reference.poses[0];
  if (!first) {
    return {
      target: bounds.center,
      position: [
        bounds.center[0],
        bounds.center[1],
        bounds.center[2] - bounds.distance,
      ],
      up: [0, -1, 0],
    };
  }

  // TUM/Basalt poses here are camera-to-first-camera transforms.  The data
  // frame is the ZED camera frame: x right, y down, z forward.  The viewer
  // should therefore look along the initial camera's +Z axis with -Y up.
  const orientation = new THREE.Quaternion(
    first[4],
    first[5],
    first[6],
    first[7],
  ).normalize();
  const forward = new THREE.Vector3(0, 0, 1)
    .applyQuaternion(orientation)
    .normalize();
  const up = new THREE.Vector3(0, -1, 0)
    .applyQuaternion(orientation)
    .normalize();
  const target = new THREE.Vector3(...bounds.center);
  const position = target
    .clone()
    .addScaledVector(forward, -bounds.distance);

  return {
    position: position.toArray() as [number, number, number],
    target: target.toArray() as [number, number, number],
    up: up.toArray() as [number, number, number],
  };
}

function CameraSetup({ position, target, up }: ViewSetup) {
  const { camera } = useThree();

  useEffect(() => {
    camera.up.set(...up);
    camera.position.set(...position);
    camera.lookAt(...target);
  }, [camera, position, target, up]);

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
  const view = useMemo(() => computeView(reference, bounds), [reference, bounds]);
  const [viewNonce, setViewNonce] = useState(0);
  const gridSize = Math.max(1, bounds.size * 3);
  const gridY = bounds.max[1] + 0.01;

  return (
    <section className="panel scene-panel">
      <div className="panel-heading scene-heading">
        <div>
          <h2>3D trajectory</h2>
          <span className="panel-kicker">
            camera frame · x right · y down · z forward
          </span>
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
          camera={{
            fov: 42,
            near: 0.01,
            far: 100,
            position: view.position,
          }}
          gl={{ antialias: true }}
          onCreated={({ camera }) => {
            camera.up.set(...view.up);
          }}
        >
          <color attach="background" args={["#05070d"]} />
          <ambientLight intensity={1.3} />
          <directionalLight position={[2, -3, 4]} intensity={2.2} />
          <CameraSetup key={viewNonce} {...view} />

          <Grid
            args={[gridSize, gridSize]}
            position={[bounds.center[0], gridY, bounds.center[2]]}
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
            target={view.target}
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
        <button
          type="button"
          className="scene-reset"
          onClick={() => setViewNonce((value) => value + 1)}
        >
          Reset view
        </button>
        <span>{alignMode === "aligned" ? "aligned view" : "raw view"}</span>
      </div>
    </section>
  );
}
