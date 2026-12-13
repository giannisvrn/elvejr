import { addDays, dkDate } from "./time";

const BASE = "https://api.energidataservice.dk/dataset";
export const REVALIDATE_SECONDS = 3600;

type Co2Record = { Minutes5DK: string; PriceArea: string; CO2Emission: number | null };

export type Co2Hour = {
  key: string; // Danish hour, "YYYY-MM-DDTHH"
  g: number | null; // g CO2 per kWh, hourly mean
  measured: boolean;
};

export type Co2Day = { today: string; tomorrow: string; hours: Co2Hour[]; fetchedAt: string };

async function fetchDataset(dataset: string, start: string, end: string): Promise<Co2Record[]> {
  const params = new URLSearchParams({
    start,
    end,
    filter: JSON.stringify({ PriceArea: ["DK2"] }),
    limit: "0",
  });
  const url = `${BASE}/${dataset}?${params}`;
  for (let attempt = 0; attempt < 2; attempt++) {
    const res = await fetch(url, {
      next: { revalidate: REVALIDATE_SECONDS },
      headers: { "User-Agent": "elvejr-app" },
    });
    if (res.status === 429 && attempt === 0) {
      // The API says how long to wait; only wait if it's short.
      const wait = Number((await res.text()).match(/(\d+) seconds/)?.[1] ?? 99);
      if (wait <= 20) {
        await new Promise((r) => setTimeout(r, (wait + 1) * 1000));
        continue;
      }
    }
    if (!res.ok) throw new Error(`${dataset}: HTTP ${res.status}`);
    return ((await res.json()) as { records: Co2Record[] }).records;
  }
  throw new Error(`${dataset}: rate limited`);
}

function hourlyMeans(records: Co2Record[]): Map<string, { mean: number; n: number }> {
  const sums = new Map<string, { sum: number; n: number }>();
  for (const r of records) {
    if (r.CO2Emission == null) continue;
    const key = r.Minutes5DK.slice(0, 13);
    const s = sums.get(key) ?? { sum: 0, n: 0 };
    s.sum += r.CO2Emission;
    s.n += 1;
    sums.set(key, s);
  }
  return new Map([...sums].map(([k, s]) => [k, { mean: s.sum / s.n, n: s.n }]));
}

/** CO2 intensity in DK2 (Copenhagen) for every hour of today and tomorrow, Danish time.
 *  A finished hour uses Energinet's measurement; the rest use its forecast. */
export async function getCo2TodayTomorrow(now: Date = new Date()): Promise<Co2Day> {
  const today = dkDate(now);
  const tomorrow = addDays(today, 1);
  const start = `${today}T00:00`;
  const end = `${addDays(today, 2)}T00:00`;
  const measured = hourlyMeans(await fetchDataset("CO2Emis", start, end));
  const forecast = hourlyMeans(await fetchDataset("CO2EmisProg", start, end));

  const hours: Co2Hour[] = [];
  for (const day of [today, tomorrow]) {
    for (let h = 0; h < 24; h++) {
      const key = `${day}T${String(h).padStart(2, "0")}`;
      const m = measured.get(key);
      const f = forecast.get(key);
      if (m && (m.n >= 12 || !f)) hours.push({ key, g: Math.round(m.mean), measured: true });
      else if (f) hours.push({ key, g: Math.round(f.mean), measured: false });
      else hours.push({ key, g: null, measured: false });
    }
  }
  return { today, tomorrow, hours, fetchedAt: now.toISOString() };
}
