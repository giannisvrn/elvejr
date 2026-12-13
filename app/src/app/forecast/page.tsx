import type { Metadata } from "next";

export const metadata: Metadata = { title: "Forecast" };

export default function ForecastPage() {
  return (
    <section className="band">
      <div className="wrap">
        <h1>Price forecast for days 2 to 7</h1>
        <p className="sub">
          Tomorrow&apos;s prices are published around 13:00 each day, so a forecast only helps from the day after. This
          page shows it once the model has been tested.
        </p>
        <div className="grid2">
          <div className="empty">
            <h2>Not built yet</h2>
            <p>The forecast goes live only with its accuracy next to it. That means:</p>
            <ul className="plain">
              <li>A rolling backtest over at least a year, by day ahead (2 to 7)</li>
              <li>Error in kr/kWh, and how often it found the cheapest hours</li>
              <li>Two simple baselines to beat: same hour last week, and the four-week average</li>
            </ul>
          </div>
          <div className="empty">
            <h2>What feeds it</h2>
            <ul className="plain">
              <li>Hour, weekday and Danish holidays</li>
              <li>Energinet&apos;s wind and solar forecasts</li>
              <li>Weather forecasts from Open-Meteo</li>
              <li>Prices in neighbouring areas and the recent past</li>
            </ul>
          </div>
        </div>
      </div>
    </section>
  );
}
