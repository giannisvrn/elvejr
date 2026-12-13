export const REPO = "giannisvrn/elvejr";

type ApiRun = {
  name: string;
  event: string;
  status: string;
  conclusion: string | null;
  created_at: string;
  run_started_at: string;
  updated_at: string;
  html_url: string;
};

export type JobSummary = {
  name: string;
  last: { conclusion: string; startedAt: string; minutes: number; url: string };
  runs: number;
  failed: number;
};

/** Latest runs per workflow, from GitHub's public API (no token, cached for an hour). */
export async function getJobSummaries(): Promise<JobSummary[]> {
  const res = await fetch(`https://api.github.com/repos/${REPO}/actions/runs?per_page=100`, {
    next: { revalidate: 3600 },
    headers: { Accept: "application/vnd.github+json", "User-Agent": "elvejr-app" },
  });
  if (!res.ok) throw new Error(`GitHub API: HTTP ${res.status}`);
  const runs = ((await res.json()) as { workflow_runs: ApiRun[] }).workflow_runs;

  const byName = new Map<string, ApiRun[]>();
  for (const r of runs) byName.set(r.name, [...(byName.get(r.name) ?? []), r]);

  return [...byName].map(([name, rs]) => {
    const done = rs.filter((r) => r.status === "completed");
    const last = rs[0];
    const started = new Date(last.run_started_at ?? last.created_at).getTime();
    return {
      name,
      last: {
        conclusion: last.status === "completed" ? (last.conclusion ?? "unknown") : last.status,
        startedAt: last.run_started_at ?? last.created_at,
        minutes: Math.max(0, Math.round((new Date(last.updated_at).getTime() - started) / 60000)),
        url: last.html_url,
      },
      runs: done.length,
      failed: done.filter((r) => r.conclusion === "failure").length,
    };
  });
}
