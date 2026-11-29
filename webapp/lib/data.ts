import type {
  DemoData,
  DemoIndex,
  LoadedTrajectory,
  ReferenceData,
  SequenceMeta,
  StatsData,
  TrajectoryData,
} from "./types";

const RETRY_DELAYS_MS = [500, 1500];

export class DemoDataError extends Error {
  readonly retryable: boolean;

  constructor(message: string, retryable: boolean) {
    super(message);
    this.name = "DemoDataError";
    this.retryable = retryable;
  }
}

export function isAbortError(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    (error as { name?: unknown }).name === "AbortError"
  );
}

function describeError(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function abortError(): Error {
  const error = new Error("The request was aborted");
  error.name = "AbortError";
  return error;
}

async function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    throw abortError();
  }

  await new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      reject(abortError());
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);

    signal?.addEventListener("abort", onAbort, { once: true });
    if (signal?.aborted) {
      onAbort();
    }
  });
}

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { cache: "no-store", signal });
  } catch (error) {
    if (isAbortError(error)) {
      throw error;
    }
    throw new DemoDataError(
      `Could not reach ${url}: ${describeError(error)}`,
      true,
    );
  }

  if (!response.ok) {
    const retryable =
      response.status >= 500 ||
      response.status === 408 ||
      response.status === 429;
    throw new DemoDataError(
      `Could not load ${url} (HTTP ${response.status})`,
      retryable,
    );
  }

  try {
    return (await response.json()) as T;
  } catch (error) {
    throw new DemoDataError(
      `Invalid JSON in ${url}: ${describeError(error)}`,
      false,
    );
  }
}

export async function loadDemoIndex(signal?: AbortSignal): Promise<DemoIndex> {
  return withRetry(
    () => fetchJson<DemoIndex>("/demo/index.json", signal),
    signal,
  );
}

export async function loadDemo(
  metaUrl = "/demo/seq01/meta.json",
  signal?: AbortSignal,
): Promise<DemoData> {
  const meta = await fetchJson<SequenceMeta>(metaUrl, signal);
  if (meta.schema_version !== 1) {
    throw new DemoDataError(
      `Unsupported demo schema version: ${meta.schema_version}`,
      false,
    );
  }

  const baseUrl = metaUrl.slice(0, metaUrl.lastIndexOf("/") + 1);
  const [reference, trajectories] = await Promise.all([
    fetchJson<ReferenceData>(`${baseUrl}${meta.reference.file}`, signal),
    Promise.all(
      meta.trajectories.map(async (entry) => {
        const trajectory = await fetchJson<TrajectoryData>(
          `${baseUrl}${entry.file}`,
          signal,
        );
        return { ...trajectory, color: entry.color } satisfies LoadedTrajectory;
      }),
    ),
  ]);

  return { meta, reference, trajectories };
}

/**
 * Retry transient network/5xx failures a couple of times. A dev server can
 * briefly restart when files are written to `public/` or when the checked-out
 * branch changes; those failures should not leave the viewer stuck.
 */
async function withRetry<T>(
  operation: () => Promise<T>,
  signal?: AbortSignal,
): Promise<T> {
  let attempt = 0;

  for (;;) {
    try {
      return await operation();
    } catch (error) {
      const canRetry =
        error instanceof DemoDataError &&
        error.retryable &&
        attempt < RETRY_DELAYS_MS.length &&
        !signal?.aborted;

      if (!canRetry) {
        throw error;
      }

      await sleep(RETRY_DELAYS_MS[attempt], signal);
      attempt += 1;
    }
  }
}

/**
 * Load one demo, retrying transient network/5xx failures a couple of times.
 */
export async function loadDemoWithRetry(
  metaUrl = "/demo/seq01/meta.json",
  signal?: AbortSignal,
): Promise<DemoData> {
  return withRetry(() => loadDemo(metaUrl, signal), signal);
}

/**
 * Load the generated cross-sequence stats summary.
 */
export async function loadStats(signal?: AbortSignal): Promise<StatsData> {
  const stats = await withRetry(
    () => fetchJson<StatsData>("/demo/stats.json", signal),
    signal,
  );
  if (stats.schema_version !== 1) {
    throw new DemoDataError(
      `Unsupported stats schema version: ${stats.schema_version}`,
      false,
    );
  }
  if (!Array.isArray(stats.sequences)) {
    throw new DemoDataError(
      "Invalid stats data: expected a sequences array",
      false,
    );
  }
  return stats;
}
