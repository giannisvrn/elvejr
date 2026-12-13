"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { Co2Day, Co2Hour } from "@/lib/energinet";
import { dkHourKey, hourLabel, nextHourLabel } from "@/lib/time";

const APPLIANCES = {
  dish: { label: "Dishwasher", name: "dishwasher", hours: 3 },
  laundry: { label: "Laundry", name: "laundry", hours: 2 },
  car: { label: "Car charging", name: "car charging", hours: 5 },
} as const;
type ApplianceId = keyof typeof APPLIANCES;

// Clean (blue) to dirty (red), the same four stops as the brand mark.
const STOPS = [
  [59, 79, 216],
  [79, 193, 198],
  [247, 228, 99],
  [232, 69, 44],
];
function scale(t: number): string {
  const x = Math.max(0, Math.min(1, t)) * 3;
  const i = Math.min(2, Math.floor(x));
  const f = x - i;
  const [a, b] = [STOPS[i], STOPS[i + 1]];
  return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * f)).join(",")})`;
}

function bestBlock(hours: Co2Hour[], from: number, n: number): number | null {
  let best: number | null = null;
  let bestAvg = Infinity;
  for (let s = from; s + n <= hours.length; s++) {
    const slice = hours.slice(s, s + n);
    if (slice.some((h) => h.g == null)) continue;
    const avg = slice.reduce((t, h) => t + (h.g as number), 0) / n;
    if (avg < bestAvg) {
      bestAvg = avg;
      best = s;
    }
  }
  return best;
}

function mean(hs: Co2Hour[]): number | null {
  const v = hs.filter((h) => h.g != null).map((h) => h.g as number);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}

function indexOf(hours: Co2Hour[], key: string): number | null {
  const i = hours.findIndex((h) => h.key === key);
  return i >= 0 ? i : null;
}

export default function Co2Today({ data, renderedHour }: { data: Co2Day; renderedHour: string }) {
  const { hours, today } = data;
  const [app, setApp] = useState<ApplianceId>("dish");
  // Start from the hour the page was rendered in (the cached page can be up to
  // an hour old), then follow the browser's clock.
  const [nowIdx, setNowIdx] = useState<number | null>(() => indexOf(hours, renderedHour));
  const [sel, setSel] = useState<number | null>(null);

  useEffect(() => {
    const tick = () => setNowIdx(indexOf(hours, dkHourKey()));
    tick();
    const t = setInterval(tick, 60_000);
    return () => clearInterval(t);
  }, [hours]);

  const a = APPLIANCES[app];
  const from = nowIdx ?? 0;
  const best = useMemo(() => bestBlock(hours, from, a.hours), [hours, from, a.hours]);
  const selected = sel ?? best ?? from;

  const when = (i: number) => (hours[i].key.slice(0, 10) === today ? "today" : "tomorrow");
  const blockAvg = (s: number) => mean(hours.slice(s, s + a.hours));

  const known = hours.filter((h) => h.g != null).map((h) => h.g as number);
  const gMin = known.length ? Math.min(...known) : 0;
  const gMax = known.length ? Math.max(...known) : 0;
  const todayHours = hours.slice(0, 24);
  const tomorrowHours = hours.slice(24);
  const tomorrowKnown = tomorrowHours.filter((h) => h.g != null).length;
  const nowG = nowIdx != null ? hours[nowIdx].g : null;

  let title = `Cleanest time for the ${a.name}`;
  let sub = "Energinet hasn't published enough of its CO₂ forecast yet to find a block.";
  if (best != null) {
    title = `Cleanest time for the ${a.name}: ${when(best)} ${hourLabel(hours[best].key)} to ${nextHourLabel(hours[best + a.hours - 1].key)}`;
    const bAvg = blockAvg(best) as number;
    const nAvg = nowIdx != null ? blockAvg(nowIdx) : null;
    if (nowIdx === best) sub = `Right now is the cleanest window. Power in DK2 is averaging ${Math.round(bAvg)} g CO₂ per kWh.`;
    else if (nAvg != null && nAvg > bAvg)
      sub = `Starting then means ${Math.round((1 - bAvg / nAvg) * 100)}% less CO₂ per kWh than starting now (${Math.round(bAvg)} g against ${Math.round(nAvg)} g), based on a ${a.hours}-hour run.`;
    else sub = `It averages ${Math.round(bAvg)} g CO₂ per kWh over a ${a.hours}-hour run.`;
  }

  return (
    <>
      <h1>{title}</h1>
      <p className="sub" aria-live="polite">{sub}</p>

      <div className="figs">
        <Fig label="CO₂ now" value={nowG != null ? `${nowG} g` : "–"} small="per kWh, DK2" />
        <Fig
          label="Today"
          value={todayHours.some((h) => h.g != null) ? `${Math.min(...todayHours.filter((h) => h.g != null).map((h) => h.g as number))}–${Math.max(...todayHours.filter((h) => h.g != null).map((h) => h.g as number))}` : "–"}
          small="g per kWh, lowest to highest"
        />
        <Fig
          label="Tomorrow"
          value={tomorrowKnown >= 12 ? `${Math.round(mean(tomorrowHours) as number)} g` : "Not yet"}
          small={tomorrowKnown >= 12 ? `average of ${tomorrowKnown} forecast hours` : "Energinet's forecast reaches tomorrow later today"}
        />
      </div>

      <div className="ctrl">
        <div className="seg" role="group" aria-label="Appliance">
          {(Object.keys(APPLIANCES) as ApplianceId[]).map((id) => (
            <button key={id} type="button" aria-pressed={id === app} onClick={() => { setApp(id); setSel(null); }}>
              {APPLIANCES[id].label}
            </button>
          ))}
        </div>
        <span className="lbl">{a.hours}-hour run</span>
      </div>

      <div className="split">
        <div className="card">
          <h2>CO₂ intensity by hour, DK2 (Copenhagen)</h2>
          <Chart hours={hours} gMin={gMin} gMax={gMax} nowIdx={nowIdx} best={best} span={a.hours} sel={selected} onSelect={setSel} />
          <div className="legend">
            <span>Clean</span>
            <b />
            <span>Dirty</span>
            <span>Faded bars are measured, bright bars are Energinet&apos;s forecast.</span>
            <span>Select a bar for details.</span>
          </div>
        </div>
        <HourCard hours={hours} i={selected} today={today} gMin={gMin} gMax={gMax} onStep={(d) => setSel(Math.max(0, Math.min(hours.length - 1, selected + d)))} />
      </div>

      <details>
        <summary>All hours as a table</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr><th>Day</th><th>Hour</th><th className="n">g CO₂/kWh</th><th>Source</th></tr>
            </thead>
            <tbody>
              {hours.map((h, i) => (
                <tr key={h.key}>
                  <td>{when(i)}</td>
                  <td>{hourLabel(h.key)}–{nextHourLabel(h.key)}</td>
                  <td className="n">{h.g ?? "–"}</td>
                  <td>{h.g == null ? "not published yet" : h.measured ? "measured" : "forecast"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

function Fig({ label, value, small }: { label: string; value: string; small: string }) {
  return (
    <div className="fg">
      <span>{label}</span>
      <div className="big">{value}</div>
      <small>{small}</small>
    </div>
  );
}

function HourCard({ hours, i, today, gMin, gMax, onStep }: { hours: Co2Hour[]; i: number; today: string; gMin: number; gMax: number; onStep: (d: number) => void }) {
  const h = hours[i];
  const day = h.key.slice(0, 10) === today ? "Today" : "Tomorrow";
  const avgToday = mean(hours.slice(0, 24));
  const rows: [string, number | null][] = [
    ["This hour", h.g],
    ["Today's average", avgToday != null ? Math.round(avgToday) : null],
    ["Cleanest hour", gMin],
    ["Dirtiest hour", gMax],
  ];
  return (
    <div className="card bd">
      <h2>{day} {hourLabel(h.key)}–{nextHourLabel(h.key)}</h2>
      <div className="big">
        {h.g ?? "–"} <span style={{ fontSize: 18 }}>g CO₂/kWh</span>
      </div>
      <p className="lbl" style={{ margin: "6px 0 14px" }}>
        {h.g == null ? "Not published yet" : h.measured ? "Measured by Energinet" : "Energinet's forecast"}
      </p>
      {rows.map(([name, v]) => (
        <div className="row" key={name}>
          <span>{name}</span>
          <i style={{ width: `${v != null && gMax > 0 ? Math.max(2, (v / gMax) * 100) : 0}%`, background: v != null ? scale((v - gMin) / Math.max(1, gMax - gMin)) : "transparent" }} />
          <em>{v ?? "–"}</em>
        </div>
      ))}
      <div className="step">
        <button type="button" className="btn" onClick={() => onStep(-1)} disabled={i === 0} aria-label="Previous hour">← Hour</button>
        <button type="button" className="btn" onClick={() => onStep(1)} disabled={i === hours.length - 1} aria-label="Next hour">Hour →</button>
      </div>
    </div>
  );
}

function Chart({ hours, gMin, gMax, nowIdx, best, span, sel, onSelect }: {
  hours: Co2Hour[]; gMin: number; gMax: number; nowIdx: number | null; best: number | null; span: number; sel: number; onSelect: (i: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const { w: W, h: H } = size;
  const L = 44, R = 8, T = 24, B = 48;
  const ch = H - T - B;
  const n = hours.length;
  const bw = (W - L - R) / n;
  const ymax = Math.max(50, Math.ceil(gMax / 50) * 50);
  const y = (v: number) => T + ch - (v / ymax) * ch;
  const ticks = Array.from({ length: ymax / 50 + 1 }, (_, k) => k * 50).filter((v, _, all) => all.length <= 7 || v % 100 === 0);
  const labelStep = W < 520 ? 12 : W < 760 ? 6 : 3;
  const nowX = nowIdx != null ? L + nowIdx * bw + bw / 2 : null;

  const summary = `Hourly CO₂ intensity for DK2, today and tomorrow, from ${gMin} to ${gMax} g per kWh.`;

  return (
    <div className="fig" ref={ref}>
      {W > 0 && (
        <svg role="img" aria-label={summary}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line)" />
              <text x={L - 8} y={y(v) + 4} textAnchor="end">{v}</text>
            </g>
          ))}
          {best != null && (
            <rect x={L + best * bw} y={T - 6} width={span * bw} height={ch + 6} rx={6} fill="rgba(255,255,255,.07)" stroke="var(--ink)" strokeDasharray="4 3" />
          )}
          {hours.map((h, i) =>
            h.g == null ? null : (
              <rect
                key={h.key}
                className="bar"
                x={L + i * bw + Math.min(1.5, bw * 0.12)}
                y={y(h.g)}
                width={Math.max(1, bw - Math.min(3, bw * 0.24))}
                height={T + ch - y(h.g)}
                rx={2}
                fill={scale((h.g - gMin) / Math.max(1, gMax - gMin))}
                opacity={h.measured ? 0.45 : 1}
                stroke={i === sel ? "var(--ink)" : undefined}
                strokeWidth={i === sel ? 2 : undefined}
                onClick={() => onSelect(i)}
              >
                <title>{`${hourLabel(h.key)}: ${h.g} g CO₂/kWh, ${h.measured ? "measured" : "forecast"}`}</title>
              </rect>
            ),
          )}
          {Array.from({ length: Math.ceil(n / labelStep) }, (_, k) => k * labelStep)
            // Leave room for the "Now" label.
            .filter((i) => nowX == null || Math.abs(L + i * bw + bw / 2 - nowX) > 40)
            .map((i) => (
              <text key={i} x={L + i * bw + bw / 2} y={H - 22} textAnchor="middle">{hourLabel(hours[i].key)}</text>
            ))}
          <line x1={L + 24 * bw} x2={L + 24 * bw} y1={T - 14} y2={T + ch + 8} stroke="var(--mute)" />
          <text x={L + 24 * bw + 4} y={T - 10}>Tomorrow</text>
          <text x={L + 4} y={T - 10}>Today</text>
          {nowIdx != null && (
            <g>
              <line x1={L + nowIdx * bw + bw / 2} x2={L + nowIdx * bw + bw / 2} y1={T - 2} y2={T + ch} stroke="var(--ink)" strokeWidth={1.5} />
              <text x={L + nowIdx * bw + bw / 2} y={H - 22} textAnchor="middle" style={{ fill: "var(--ink)" }}>Now</text>
            </g>
          )}
          {best != null && (
            <text x={Math.min(L + best * bw + 4, W - 40)} y={H - 4} style={{ fill: "var(--ink)" }}>Cleanest</text>
          )}
        </svg>
      )}
    </div>
  );
}
