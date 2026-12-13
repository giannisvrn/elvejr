import type { Co2Day, Co2Hour } from "./energinet";
import { addDays, dkDate } from "./time";

// Small JSON files the hourly `build` workflow writes to the public dataset.
const BASE =
  process.env.ELVEJR_EXPORTS_URL ?? "https://huggingface.co/datasets/giannisvrn/elvejr/resolve/main/exports";
export const EXPORT_REVALIDATE_SECONDS = 900;
const MAX_AGE_MS = 3 * 60 * 60 * 1000;

type Co2Export = {
  generated_at: string;
  hours: { key: string; ts_utc: string; g: number | null; measured: boolean }[];
};

/** Today and tomorrow's CO2 for DK2 from the pipeline's export. Returns null
 *  when the export is missing or more than 3 hours old, so the caller can fall
 *  back to asking Energinet directly. */
export async function getCo2FromExport(now: Date = new Date()): Promise<Co2Day | null> {
  const res = await fetch(`${BASE}/co2_dk2.json`, {
    next: { revalidate: EXPORT_REVALIDATE_SECONDS },
    headers: { "User-Agent": "elvejr-app" },
  });
  if (!res.ok) return null;
  const data = (await res.json()) as Co2Export;
  if (now.getTime() - Date.parse(data.generated_at) > MAX_AGE_MS) return null;

  // On the October night the clocks go back, one Danish hour key appears twice;
  // the first (summer time) one is kept, as in the direct Energinet path.
  const byKey = new Map<string, Co2Hour>();
  for (const h of data.hours) {
    if (!byKey.has(h.key)) byKey.set(h.key, { key: h.key, g: h.g, measured: h.measured });
  }
  const today = dkDate(now);
  const tomorrow = addDays(today, 1);
  const hours: Co2Hour[] = [];
  for (const day of [today, tomorrow]) {
    for (let h = 0; h < 24; h++) {
      const key = `${day}T${String(h).padStart(2, "0")}`;
      hours.push(byKey.get(key) ?? { key, g: null, measured: false });
    }
  }
  // Without today's hours the export is no use; let the caller fall back.
  if (!hours.slice(0, 24).some((h) => h.g != null)) return null;
  return { today, tomorrow, hours, fetchedAt: data.generated_at };
}
