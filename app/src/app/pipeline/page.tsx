import type { Metadata } from "next";
import { getJobSummaries, REPO, type JobSummary } from "@/lib/github";

export const revalidate = 3600;
export const metadata: Metadata = { title: "Pipeline" };

const SCHEDULES: Record<string, string> = {
  "ingest-prices": "4 times a day, around the 13:00 price release",
  "ingest-co2": "hourly",
  "ingest-tariffs": "daily",
  "ingest-production": "hourly",
  "ingest-weather": "every 3 hours",
  build: "hourly: dbt models, tests, JSON exports",
  squash: "weekly",
  ci: "on every push",
};

const SERVICES = [
  ["GitHub Actions", "Runs every job on a schedule. Free with no minute limit for public repos."],
  ["Hugging Face", "Stores raw JSON and Parquet: a public dataset, plus a private one for prices."],
  ["Vercel", "Serves this site on the free tier, rebuilt at most once an hour."],
];

function status(c: string) {
  if (c === "success") return <span className="ok">Passed</span>;
  if (c === "failure") return <span className="bad">Failed</span>;
  if (c === "in_progress" || c === "queued") return <span className="warn">Running</span>;
  return <span>{c.replace("_", " ")}</span>;
}

function ago(iso: string) {
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (min < 60) return `${min} min ago`;
  if (min < 48 * 60) return `${Math.round(min / 60)} h ago`;
  return `${Math.round(min / 1440)} days ago`;
}

export default async function PipelinePage() {
  let jobs: JobSummary[] | null = null;
  try {
    jobs = await getJobSummaries();
  } catch (err) {
    console.error("GitHub API failed", err);
  }
  const failing = jobs?.filter((j) => j.last.conclusion === "failure") ?? [];
  const title = !jobs
    ? "Pipeline status"
    : failing.length
      ? `${failing.length} job${failing.length > 1 ? "s" : ""} failed on the last run`
      : "Every job passed on its last run";

  return (
    <section className="band">
      <div className="wrap">
        <h1>{title}</h1>
        <p className="sub">
          Each data source has its own job on GitHub Actions. A failed run emails the owner, and the next scheduled run
          tries again.
        </p>
        <div className="split" style={{ marginTop: 20 }}>
          <div className="card">
            <h2>Jobs</h2>
            {jobs ? (
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Job</th><th>Schedule</th><th>Last run</th><th className="n">Took</th><th>Result</th>
                      <th className="n">Recent runs</th><th className="n">Failed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((j) => (
                      <tr key={j.name}>
                        <td><a href={j.last.url}>{j.name}</a></td>
                        <td>{SCHEDULES[j.name] ?? "–"}</td>
                        <td>{ago(j.last.startedAt)}</td>
                        <td className="n">{j.last.minutes} min</td>
                        <td>{status(j.last.conclusion)}</td>
                        <td className="n">{j.runs}</td>
                        <td className="n">{j.failed}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty" role="status">GitHub&apos;s API didn&apos;t answer. The page tries again within the hour.</p>
            )}
            <p className="note">
              From the <a href={`https://github.com/${REPO}/actions`}>public Actions log</a>, refreshed hourly. Recent
              runs means the last 100 across all jobs. Per-source freshness limits arrive with the daily status file.
            </p>
          </div>
          <div className="card">
            <h2>Running cost</h2>
            <div className="big" style={{ fontSize: 40, fontWeight: 800 }}>$0</div>
            <p className="lbl">Free tiers only, no payment card on file</p>
            <ul className="plain">
              {SERVICES.map(([name, what]) => (
                <li key={name}><strong>{name}.</strong> {what}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
