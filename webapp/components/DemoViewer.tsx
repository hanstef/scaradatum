"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Loader2,
  Maximize2,
  Minimize2,
  MonitorPlay,
  RotateCcw,
  Terminal,
} from "lucide-react";
import ErrorCharts from "./ErrorCharts";
import MetricsPanel from "./MetricsPanel";
import TrajectorySelector from "./TrajectorySelector";
import VideoPane from "./VideoPane";
import { loadDemo, loadDemoIndex } from "@/lib/data";
import type { AlignMode, DemoData, DemoIndex } from "@/lib/types";

const TrajectoryScene = dynamic(() => import("./TrajectoryScene"), {
  ssr: false,
  loading: () => (
    <section className="panel scene-panel">
      <div className="scene-loading">
        <Loader2 className="h-5 w-5 animate-spin text-sky-400" />
        Loading 3D scene…
      </div>
    </section>
  ),
});

export default function DemoViewer() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [data, setData] = useState<DemoData | null>(null);
  const [sequences, setSequences] = useState<DemoIndex["sequences"]>([]);
  const [metaUrl, setMetaUrl] = useState("/demo/seq01/meta.json");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [alignMode, setAlignMode] = useState<AlignMode>("aligned");
  const [relativeTimeMs, setRelativeTimeMs] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [loop, setLoop] = useState(true);
  const [presentation, setPresentation] = useState(false);

  useEffect(() => {
    let cancelled = false;
    loadDemoIndex()
      .then((index) => {
        if (cancelled) {
          return;
        }
        setSequences(index.sequences);
        if (index.sequences.length > 0) {
          setMetaUrl(index.sequences[0].meta);
        }
      })
      .catch(() => {
        // The index is optional; the default sequence still works.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    loadDemo(metaUrl)
      .then((next) => {
        if (cancelled) {
          return;
        }
        setData(next);
        setSelectedIds(new Set(next.trajectories.map((trajectory) => trajectory.id)));
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setLoadError(error instanceof Error ? error.message : String(error));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [metaUrl]);

  useEffect(() => {
    let frame = 0;
    let last = 0;
    const tick = (now: number) => {
      if (now - last > 80) {
        const video = videoRef.current;
        if (video) {
          setRelativeTimeMs(video.currentTime * 1000);
        }
        last = now;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, []);

  const selected = useMemo(
    () =>
      data?.trajectories.filter((trajectory) => selectedIds.has(trajectory.id)) ??
      [],
    [data, selectedIds],
  );

  const togglePlay = useCallback(() => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    if (video.paused) {
      void video.play().catch(() => {
        setIsPlaying(false);
      });
    } else {
      video.pause();
    }
  }, []);

  const seekTo = useCallback((milliseconds: number) => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    const durationMs = Number.isFinite(video.duration)
      ? video.duration * 1000
      : Math.max(0, milliseconds);
    const clamped = Math.max(0, Math.min(milliseconds, durationMs));
    video.currentTime = clamped / 1000;
    setRelativeTimeMs(clamped);
  }, []);

  const changeRate = useCallback((nextRate: number) => {
    setRate(nextRate);
    if (videoRef.current) {
      videoRef.current.playbackRate = nextRate;
    }
  }, []);

  const changeLoop = useCallback((nextLoop: boolean) => {
    setLoop(nextLoop);
    if (videoRef.current) {
      videoRef.current.loop = nextLoop;
    }
  }, []);

  const toggleSelected = useCallback((id: string) => {
    setSelectedIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }, []);

  const selectAll = useCallback(() => {
    if (data) {
      setSelectedIds(new Set(data.trajectories.map((trajectory) => trajectory.id)));
    }
  }, [data]);

  const selectNone = useCallback(() => {
    setSelectedIds(new Set());
  }, []);

  const solo = useCallback((id: string) => {
    setSelectedIds(new Set([id]));
  }, []);

  const changeSequence = useCallback((nextMetaUrl: string) => {
    setData(null);
    setLoadError(null);
    setMetaUrl(nextMetaUrl);
  }, []);

  const toggleFullscreen = useCallback(() => {
    if (document.fullscreenElement) {
      void document.exitFullscreen();
    } else {
      void document.documentElement.requestFullscreen().catch(() => undefined);
    }
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(target.tagName)
      ) {
        return;
      }

      if (event.code === "Space") {
        event.preventDefault();
        togglePlay();
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        seekTo(relativeTimeMs + 100);
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        seekTo(relativeTimeMs - 100);
      } else if (event.key.toLowerCase() === "f") {
        event.preventDefault();
        toggleFullscreen();
      } else if (event.key === "Escape") {
        setPresentation(false);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [relativeTimeMs, seekTo, toggleFullscreen, togglePlay]);

  return (
    <div className={`demo-shell ${presentation ? "is-presenting" : ""}`}>
      <header className="demo-header">
        <div className="brand">
          <div className="brand-mark">S</div>
          <div>
            <h1>ScaraDatum</h1>
            <p>Trajectory comparison studio</p>
          </div>
        </div>

        <div className="header-actions">
          {sequences.length > 1 ? (
            <select
              className="sequence-select"
              value={metaUrl}
              onChange={(event) => changeSequence(event.target.value)}
              aria-label="Sequence"
            >
              {sequences.map((sequence) => (
                <option key={sequence.id} value={sequence.meta}>
                  {sequence.label}
                </option>
              ))}
            </select>
          ) : (
            <span className="sequence-badge">
              {data?.meta.sequence ?? "seq01"}
            </span>
          )}
          <span className="local-badge">local demo</span>
          <button
            type="button"
            className="presentation-button"
            onClick={() => setPresentation((value) => !value)}
          >
            {presentation ? (
              <Minimize2 className="h-4 w-4" />
            ) : (
              <MonitorPlay className="h-4 w-4" />
            )}
            {presentation ? "Exit" : "Present"}
          </button>
        </div>
      </header>

      {loadError ? (
        <ErrorCard message={loadError} />
      ) : !data ? (
        <LoadingCard />
      ) : (
        <main className="demo-grid">
          <VideoPane
            meta={data.meta}
            videoRef={videoRef}
            trajectories={selected}
            startMs={data.meta.video.start_ms}
            isPlaying={isPlaying}
            rate={rate}
            loop={loop}
            currentTimeMs={relativeTimeMs}
            onTogglePlay={togglePlay}
            onSeek={seekTo}
            onRateChange={changeRate}
            onLoopChange={changeLoop}
            onPlayStateChange={setIsPlaying}
          />

          <TrajectoryScene
            reference={data.reference}
            trajectories={data.trajectories}
            selectedIds={selectedIds}
            alignMode={alignMode}
            startMs={data.meta.video.start_ms}
            videoRef={videoRef}
          />

          <TrajectorySelector
            trajectories={data.trajectories}
            selectedIds={selectedIds}
            alignMode={alignMode}
            onToggle={toggleSelected}
            onSelectAll={selectAll}
            onSelectNone={selectNone}
            onSolo={solo}
            onAlignMode={setAlignMode}
          />

          <ErrorCharts
            trajectories={selected}
            startMs={data.meta.video.start_ms}
            durationMs={data.meta.video.duration_s * 1000}
            currentTimeMs={relativeTimeMs}
            onSeek={seekTo}
          />

          <MetricsPanel trajectories={selected} />

          {presentation ? (
            <div className="presentation-strip">
              <span>{data.meta.title}</span>
              <span>{(relativeTimeMs / 1000).toFixed(2)} s</span>
              <span>
                {selected.length} trajectory{selected.length === 1 ? "" : "ies"}{" "}
                visible
              </span>
              <button type="button" onClick={toggleFullscreen}>
                <Maximize2 className="h-3.5 w-3.5" />
                Fullscreen
              </button>
            </div>
          ) : null}
        </main>
      )}
    </div>
  );
}

function LoadingCard() {
  return (
    <main className="loading-card">
      <Loader2 className="h-5 w-5 animate-spin text-sky-400" />
      <div>
        <h2>Loading trajectory data</h2>
        <p>Reading the generated demo JSON and video assets.</p>
      </div>
    </main>
  );
}

function ErrorCard({ message }: { message: string }) {
  return (
    <main className="error-card">
      <div className="error-icon">
        <AlertTriangle className="h-5 w-5" />
      </div>
      <div>
        <h2>Demo data not available</h2>
        <p>{message}</p>
        <div className="command-box">
          <Terminal className="h-4 w-4" />
          <code>conda activate hackatum</code>
        </div>
        <div className="command-box">
          <RotateCcw className="h-4 w-4" />
          <code>python3 export_web_data.py --sequence seq01</code>
        </div>
        <p className="error-hint">
          Run the exporter from the repository root, then reload this page.
        </p>
      </div>
    </main>
  );
}
