import type {
  DemoData,
  DemoIndex,
  LoadedTrajectory,
  ReferenceData,
  SequenceMeta,
  TrajectoryData,
} from "./types";

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Could not load ${url} (${response.status})`);
  }
  return (await response.json()) as T;
}

export async function loadDemoIndex(): Promise<DemoIndex> {
  return fetchJson<DemoIndex>("/demo/index.json");
}

export async function loadDemo(
  metaUrl = "/demo/seq01/meta.json",
): Promise<DemoData> {
  const meta = await fetchJson<SequenceMeta>(metaUrl);
  if (meta.schema_version !== 1) {
    throw new Error(`Unsupported demo schema version: ${meta.schema_version}`);
  }

  const baseUrl = metaUrl.slice(0, metaUrl.lastIndexOf("/") + 1);
  const [reference, trajectories] = await Promise.all([
    fetchJson<ReferenceData>(`${baseUrl}${meta.reference.file}`),
    Promise.all(
      meta.trajectories.map(async (entry) => {
        const trajectory = await fetchJson<TrajectoryData>(
          `${baseUrl}${entry.file}`,
        );
        return { ...trajectory, color: entry.color } satisfies LoadedTrajectory;
      }),
    ),
  ]);

  return { meta, reference, trajectories };
}
