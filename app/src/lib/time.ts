// Everything on the page is in Danish time. Energi Data Service also speaks
// Danish time when no timezone parameter is given, so hours are keyed by their
// Danish label ("2026-12-13T18") and never converted.

export const TZ = "Europe/Copenhagen";

export function dkDate(d: Date = new Date()): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: TZ }).format(d); // YYYY-MM-DD
}

export function dkHourKey(d: Date = new Date()): string {
  const hour = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", hourCycle: "h23" })
    .format(d)
    .padStart(2, "0");
  return `${dkDate(d)}T${hour}`;
}

export function addDays(isoDate: string, n: number): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

export function hourLabel(key: string): string {
  return `${key.slice(11, 13)}:00`;
}

export function nextHourLabel(key: string): string {
  return `${String((Number(key.slice(11, 13)) + 1) % 24).padStart(2, "0")}:00`;
}
