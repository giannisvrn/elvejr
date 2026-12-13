import Co2Today from "@/components/Co2Today";
import { getCo2TodayTomorrow, type Co2Day } from "@/lib/energinet";
import { getCo2FromExport } from "@/lib/exports";
import { dkHourKey } from "@/lib/time";

// Rebuilt at most every 15 minutes; between rebuilds everyone gets the cached page.
export const revalidate = 900;

export default async function TodayPage() {
  let data: Co2Day | null = null;
  try {
    // The pipeline's own hourly export first; Energinet directly if it's missing or stale.
    data = await getCo2FromExport();
  } catch (err) {
    console.error("CO2 export failed", err);
  }
  if (!data) {
    try {
      data = await getCo2TodayTomorrow();
    } catch (err) {
      console.error("CO2 fetch failed", err);
    }
  }

  return (
    <section className="band">
      <div className="wrap">
        {data ? (
          <Co2Today data={data} renderedHour={dkHourKey()} />
        ) : (
          <>
            <h1>Cleanest time to use power in Copenhagen</h1>
            <div className="empty" role="status">
              <h2>Energinet didn&apos;t answer this time</h2>
              <p>The CO₂ data couldn&apos;t be loaded. The page tries again within the hour.</p>
            </div>
          </>
        )}
        <p className="note">
          CO₂ per kWh of electricity used in DK2, the eastern price area that covers Copenhagen. Hourly averages of
          Energinet&apos;s 5-minute measurements and forecast, from Energi Data Service (CC BY 4.0). The full
          household price per hour (spot price, Radius and Energinet tariffs, electricity tax and VAT) comes next.
        </p>
      </div>
    </section>
  );
}
