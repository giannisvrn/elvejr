import type { Metadata } from "next";

export const metadata: Metadata = { title: "Explain" };

export default function ExplainPage() {
  return (
    <section className="band">
      <div className="wrap">
        <h1>Why prices moved this week</h1>
        <p className="sub">
          One chart per driver, each set against the hourly price in DK2 over the last seven days.
        </p>
        <div className="grid2">
          <div className="empty">
            <h2>Not built yet</h2>
            <p>This page needs the production and exchange data, which is the next ingest job. It will show:</p>
            <ul className="plain">
              <li>Wind production against price</li>
              <li>Imports from Sweden, Norway and Germany when the wind drops</li>
              <li>Demand through the day, and the evening peak</li>
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
