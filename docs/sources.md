# Data sources

Checked on 13 December 2026. Each endpoint below was called and returned data.

## Energi Data Service (Energinet)

Base URL: `https://api.energidataservice.dk/dataset/<name>`. No key needed.

| Dataset | What we use it for | Resolution | History | Licence |
|---|---|---|---|---|
| `DayAheadPrices` | Spot prices, DK1, DK2 and neighbours (DE, SE, NO) | 15 min | From 2025-10-01 | **Not CC BY 4.0** (see below) |
| `Elspotprices` | Spot prices before the switch to 15 minutes | 1 hour | 1999-07-01 to 2025-09-30 | **Not CC BY 4.0** |
| `CO2Emis` | Actual CO₂ intensity, g/kWh | 5 min | | CC BY 4.0 |
| `CO2EmisProg` | Energinet's CO₂ forecast | 5 min | | CC BY 4.0 |
| `ProductionConsumptionSettlement` | Production by type, exchange, consumption | 1 hour | About 10 days behind | CC BY 4.0 |
| `Forecasts_Hour` | Wind and solar forecasts (day-ahead, intraday) | 1 hour | | CC BY 4.0 |
| `ElectricityProdex5MinRealtime` | Live production by type and flow on each interconnector, MW | 5 min | From 2015 | CC BY 4.0 |
| `DatahubPricelist` | Grid tariffs: Radius (`Radius Elnet A/S`, `DT_*` codes) and Energinet (GLN `5790000432752`: `40000` transmission, `41000` system tariff) | Price1–Price24 by hour of day | | CC BY 4.0 |

Notes:

- Tomorrow's prices come in around 13:00 CET. Energinet suggests polling every few minutes between 13:00 and 14:00.
- The price history is in two datasets that use different column names (`HourUTC`/`SpotPriceDKK` and `TimeUTC`/`DayAheadPriceDKK`). The staging model has to join them.
- Energinet's DKK price is converted from EUR using Danmarks Nationalbank's rate, so it can differ a little from Danish prices shown elsewhere.
- Rate limit: there's no published number, but the API sends back a 429 after a few quick calls and asks you to wait 20 to 170 seconds. Ingest jobs have to back off when they get one, and should fetch whole months, not many small pages.
- The household tariffs for Copenhagen are Radius's C-customer tariff codes. The tariff job stores `DT_C_01` (hourly grid tariff, what households pay) and `DT_C_03` (rådighedstarif, ended 2026-01-01). The rådighedstarif is only charged to customers with their own production, such as rooftop solar, on power they use themselves ([Forsyningstilsynet](https://forsyningstilsynet.dk/Media/638369304828107359/Anmeldelse%20af%20metode%20for%20tarifering%20af%20lavsp%C3%A6ndingstilsluttede%20egenproducenter%20(004).pdf)), so the household price leaves it out.
- Credit line: "Source: Energinet (www.energidataservice.dk)".
- The production job (`ingest/production.py`) stores three datasets: `ElectricityProdex5MinRealtime` as `production_realtime`, `ProductionConsumptionSettlement` as `production_settlement` and `Forecasts_Hour` as `wind_solar_forecast`. Columns keep Energinet's names. Settlement data runs about 10 days behind, so the hourly run looks back 14 days. `Forecasts_Hour` keeps one row per hour and type (`Offshore Wind`, `Onshore Wind`, `Solar`), with the day-ahead, intraday, 5-hour, 1-hour and latest forecasts side by side. That's enough to backtest Energinet's own wind forecast against what was produced.
- Known glitch: `CO2Emis` reports negative values (about -150 to -320 g/kWh) for DK1 from 01:00 to 01:55 UTC on 29 March 2026, the hour Denmark moved to summer time. The CO₂ job drops values outside 0 to 1500 g/kWh from the curated table and logs them, and fails only if they're more than 1% of a month. The raw files keep the original values.

### Licence problem with prices

[Energinet's terms](https://www.energidataservice.dk/terms-and-conditions) put most datasets under CC BY 4.0, but list Day-Ahead Prices, Elspot Prices and Imbalance Price as exceptions. The page doesn't say what applies to them instead. These prices come from the Nord Pool / SDAC market coupling, and Nord Pool limits redistribution, so we can't assume republishing them on a public Hugging Face dataset is allowed. See the open question in `SPEC.md`.

## DMI

Base URL: `https://opendataapi.dmi.dk`. No key needed since 2 December 2025. CC BY 4.0 ([terms](https://www.dmi.dk/friedata/dokumentation/terms-of-use)).

- Observations: `/v2/metObs/collections/observation/items`. Copenhagen Airport (Kastrup) is station `06180`, observed every 10 minutes.
- Forecasts are open too: `/v1/forecastedr/collections` lists HARMONIE models (`harmonie_dini_sf` and others). HARMONIE only covers about 2.5 days ahead, so it can't feed the day 2 to 7 forecast on its own.
- No numeric rate limit is published, just fair use: ask only for what you need, cache results and don't poll more than necessary.

## Open-Meteo

CC BY 4.0 ([licence](https://open-meteo.com/en/licence)). Credit line: "Weather data by Open-Meteo.com", linked, next to the data.

- Forecast: `https://api.open-meteo.com/v1/forecast`, which covers 7 days and more.
- Historical forecasts: `https://historical-forecast-api.open-meteo.com/v1/forecast`. This matters for the backtest, because training on the forecasts that were available at the time avoids leaking future weather into the model.
- The free API is for non-commercial use only: under 10,000 calls a day, 5,000 an hour and 600 a minute. A public portfolio project with no ads or subscriptions counts as non-commercial.
- Some upstream models (ERA5, Copernicus) carry their own licences, which are listed on the licence page.

- Previous runs: `https://previous-runs-api.open-meteo.com/v1/forecast`. Asking for `wind_speed_100m_previous_day3` gives, for each hour, what the forecast said three days earlier. That's what a day-3 price forecast would have had to work with, so the backtest uses it. The archive starts on 2024-03-12 and runs up to about 15 days ahead; it refuses later end dates.
- A request for several points takes comma-separated latitudes and longitudes and returns a list.

What the weather job (`ingest/weather.py`) stores:

- `weather_forecast`: Open-Meteo previous runs at four points: Copenhagen (55.676, 12.568) for demand and sun, west Jutland (56.0, 8.2) for onshore wind, Horns Rev (55.53, 7.91) and Kriegers Flak (55.05, 12.95) for offshore wind. Variables `temperature_2m`, `wind_speed_100m` (m/s), `shortwave_radiation` and `cloud_cover`, each at lead 0 (the latest run) to 7 days. Long format: `ts_utc, point, variable, lead_days, value`.
- `weather_obs`: DMI 10-minute observations at Copenhagen Airport (`06180`): `temp_dry`, `wind_speed`, `wind_dir`, `cloud_cover`, `humidity`, `pressure_at_sea`, `precip_past10min`. One request per parameter. DMI sometimes sends the same reading twice, so duplicates are dropped.
- It runs every 3 hours, which keeps it far below both services' limits.

## Electricity tax and VAT

These come from a small config file in the repo, updated by hand from Skatteministeriet. VAT is 25 %. The elafgift rate goes in with the date it applies from.
