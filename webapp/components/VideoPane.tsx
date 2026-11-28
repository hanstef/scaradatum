"use client";

import { useMemo, useRef, useState, type RefObject } from "react";
import {
  AlertTriangle,
  Clock3,
  Maximize2,
  Pause,
  Play,
  Repeat2,
} from "lucide-react";
import { formatSeconds } from "@/lib/playback";
import type { LoadedTrajectory, SequenceMeta } from "@/lib/types";

type Props = {
  meta: SequenceMeta;
  videoRef: RefObject<HTMLVideoElement | null>;
  trajectories: LoadedTrajectory[];
  startMs: number;
  isPlaying: boolean;
  rate: number;
  loop: boolean;
  currentTimeMs: number;
  onTogglePlay: () => void;
  onSeek: (relativeMs: number) => void;
  onRateChange: (rate: number) => void;
  onLoopChange: (loop: boolean) => void;
  onPlayStateChange: (playing: boolean) => void;
};

export default function VideoPane({
  meta,
  videoRef,
  trajectories,
  startMs,
  isPlaying,
  rate,
  loop,
  currentTimeMs,
  onTogglePlay,
  onSeek,
  onRateChange,
  onLoopChange,
  onPlayStateChange,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [videoError, setVideoError] = useState<string | null>(null);
  const durationMs = Math.max(1, meta.video.duration_s * 1000);
  const currentSeconds = currentTimeMs / 1000;
  const currentErrors = useMemo(() => {
    const target = startMs + currentTimeMs;
    return trajectories.map((trajectory) => {
      let bestIndex = 0;
      let bestDelta = Number.POSITIVE_INFINITY;
      for (let index = 0; index < trajectory.errors.t_ms.length; index += 1) {
        const delta = Math.abs(trajectory.errors.t_ms[index] - target);
        if (delta < bestDelta) {
          bestDelta = delta;
          bestIndex = index;
        }
      }
      return {
        id: trajectory.id,
        label: trajectory.label,
        color: trajectory.color,
        pos: trajectory.errors.pos_m[bestIndex] ?? 0,
        ori: trajectory.errors.ori_deg[bestIndex] ?? 0,
      };
    });
  }, [trajectories, startMs, currentTimeMs]);

  const requestFullscreen = () => {
    const element = containerRef.current;
    if (!element) {
      return;
    }
    if (document.fullscreenElement) {
      void document.exitFullscreen();
    } else {
      void element.requestFullscreen();
    }
  };

  return (
    <section ref={containerRef} className="panel video-panel">
      <div className="video-frame">
        <video
          ref={videoRef}
          className="demo-video"
          src={meta.video.src}
          poster={meta.video.poster ?? undefined}
          preload="auto"
          playsInline
          muted
          loop={loop}
          onClick={onTogglePlay}
          onLoadedData={() => setVideoError(null)}
          onPlay={() => onPlayStateChange(true)}
          onPause={() => onPlayStateChange(false)}
          onEnded={() => onPlayStateChange(false)}
          onError={() => {
            const mediaError = videoRef.current?.error;
            setVideoError(
              mediaError
                ? `Media error ${mediaError.code}${mediaError.message ? `: ${mediaError.message}` : ""}`
                : "The browser could not decode this video.",
            );
            onPlayStateChange(false);
          }}
        />

        {videoError ? (
          <div className="video-error-message" role="alert">
            <AlertTriangle className="h-4 w-4" />
            <div>
              <strong>Video unavailable</strong>
              <span>{videoError}</span>
            </div>
          </div>
        ) : null}

        <div className="video-hud">
          <div className={`live-badge ${isPlaying ? "is-live" : ""}`}>
            <span className="live-dot" />
            {isPlaying ? "Playing" : "Paused"}
          </div>
          <div className="video-time">
            <Clock3 className="h-3.5 w-3.5" />
            {formatSeconds(currentSeconds)}
          </div>
        </div>

        <div className="video-error-hud">
          {currentErrors.map((error) => (
            <div key={error.id} className="video-error-row">
              <i style={{ backgroundColor: error.color }} />
              <span>{error.label}</span>
              <strong>{error.pos.toFixed(3)} m</strong>
              <span>{error.ori.toFixed(2)}°</span>
            </div>
          ))}
        </div>

        <div className="video-caption">
          <span>{meta.title}</span>
          <span>{meta.sequence} · {meta.video.fps.toFixed(0)} fps</span>
        </div>
      </div>

      <div className="video-controls">
        <button
          type="button"
          className="play-button"
          onClick={onTogglePlay}
          aria-label={isPlaying ? "Pause video" : "Play video"}
        >
          {isPlaying ? (
            <Pause className="h-4 w-4" />
          ) : (
            <Play className="ml-0.5 h-4 w-4" />
          )}
        </button>

        <input
          className="timeline"
          type="range"
          min={0}
          max={durationMs}
          step={10}
          value={Math.min(currentTimeMs, durationMs)}
          onChange={(event) => onSeek(Number(event.target.value))}
          aria-label="Video timeline"
        />

        <span className="time-readout">
          {formatSeconds(currentSeconds)} / {formatSeconds(durationMs / 1000)}
        </span>

        <select
          className="speed-select"
          value={rate}
          onChange={(event) => onRateChange(Number(event.target.value))}
          aria-label="Playback speed"
        >
          <option value={0.25}>0.25×</option>
          <option value={0.5}>0.5×</option>
          <option value={1}>1×</option>
          <option value={1.5}>1.5×</option>
          <option value={2}>2×</option>
        </select>

        <button
          type="button"
          className={`icon-button ${loop ? "is-active" : ""}`}
          onClick={() => onLoopChange(!loop)}
          title="Loop playback"
          aria-label="Toggle loop"
        >
          <Repeat2 className="h-4 w-4" />
        </button>

        <button
          type="button"
          className="icon-button"
          onClick={requestFullscreen}
          title="Fullscreen"
          aria-label="Fullscreen"
        >
          <Maximize2 className="h-4 w-4" />
        </button>
      </div>
    </section>
  );
}
