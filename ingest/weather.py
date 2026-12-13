"""Ingest weather forecasts (Open-Meteo) and observations (DMI).

Both are CC BY 4.0 and go to the public dataset repo in HF_PUBLIC_REPO.

Forecasts come from Open-Meteo's previous-runs API at four points that move
the Danish price: Copenhagen (demand, sun), west Jutland (onshore wind) and the
Horns Rev and Kriegers Flak offshore wind areas. For every hour it gives the
latest forecast (lead_days 0) and what the forecast said 1 to 7 days earlier.
The price forecast trains on the lead it will have in use, so the backtest
never sees weather it couldn't have known. The archive starts 2024-03-12.

Observations are DMI's 10-minute readings at Copenhagen Airport (station
06180). Output layout:

    raw/weather_forecast/open-meteo/<YYYY-MM>.json.gz
    curated/weather_forecast/month=<YYYY-MM>/weather_forecast.parquet
    raw/weather_obs/dmi/<YYYY-MM>.json.gz
    curated/weather_obs/month=<YYYY-MM>/weather_obs.parquet

    python -m ingest.weather                              # recent months, local only
    python -m ingest.weather --start 2024-03-01 --upload  # backfill and push
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from ingest import http, job, storage
from ingest.job import Month

log = logging.getLogger("ingest.weather")

OPEN_METEO = "https://previous-runs-api.open-meteo.com/v1/forecast"
DMI = "https://opendataapi.dmi.dk/v2/metObs/collections/observation/items"

POINTS = {  # name: (latitude, longitude)
    "copenhagen": (55.676, 12.568),
    "west_jutland": (56.0, 8.2),
    "horns_rev": (55.53, 7.91),
    "kriegers_flak": (55.05, 12.95),
}
VARIABLES = ["temperature_2m", "wind_speed_100m", "shortwave_radiation", "cloud_cover"]
LEADS = range(8)  # days before the hour the forecast was made; 0 is the latest run
HORIZON = timedelta(days=14)  # Open-Meteo refuses end dates much past 15 days ahead

STATION = "06180"  # Copenhagen Airport, Kastrup
OBS_PARAMS = ["temp_dry", "wind_speed", "wind_dir", "cloud_cover", "humidity",
              "pressure_at_sea", "precip_past10min"]  # fmt: skip
DMI_LIMIT = 300_000

FORECAST_SCHEMA = pl.Schema(
    {"ts_utc": pl.Datetime("us", "UTC"), "point": pl.String(), "variable": pl.String(),
     "lead_days": pl.Int8(), "value": pl.Float64()}
)  # fmt: skip
OBS_SCHEMA = pl.Schema(
    {"ts_utc": pl.Datetime("us", "UTC"), "station": pl.String(), "parameter": pl.String(),
     "value": pl.Float64()}
)  # fmt: skip


def _column(variable: str, lead: int) -> str:
    return variable if lead == 0 else f"{variable}_previous_day{lead}"


def fetch_forecast(start: datetime, end: datetime, client: httpx.Client | None) -> list[Any]:
    lats, lons = zip(*POINTS.values(), strict=True)
    data = http.get_json(
        OPEN_METEO,
        {
            "latitude": ",".join(map(str, lats)),
            "longitude": ",".join(map(str, lons)),
            "hourly": ",".join(_column(v, n) for v in VARIABLES for n in LEADS),
            "start_date": start.date().isoformat(),
            "end_date": (min(end, datetime.now(UTC) + HORIZON) - timedelta(days=1))
            .date()
            .isoformat(),
            "timezone": "GMT",
            "wind_speed_unit": "ms",
        },
        client=client,
    )
    locations = data if isinstance(data, list) else [data]
    if len(locations) != len(POINTS):
        raise ValueError(f"Open-Meteo returned {len(locations)} locations, expected {len(POINTS)}")
    return locations


def normalise_forecast(locations: list[Any]) -> pl.DataFrame:
    frames = []
    for name, loc in zip(POINTS, locations, strict=True):
        hourly = loc["hourly"]
        for variable in VARIABLES:
            for lead in LEADS:
                frames.append(
                    pl.DataFrame(
                        {"ts": hourly["time"], "value": hourly.get(_column(variable, lead))},
                        schema={"ts": pl.String, "value": pl.Float64},
                    ).with_columns(
                        point=pl.lit(name),
                        variable=pl.lit(variable),
                        lead_days=pl.lit(lead, pl.Int8),
                    )  # fmt: skip
                )
    if not frames:
        return pl.DataFrame(schema=FORECAST_SCHEMA)
    return (
        pl.concat(frames)
        .drop_nulls("value")
        .with_columns(ts_utc=pl.col("ts").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"))
        .select(FORECAST_SCHEMA.names())
        .cast(FORECAST_SCHEMA)
        .sort("ts_utc", "point", "variable", "lead_days")
    )


def fetch_obs(start: datetime, end: datetime, client: httpx.Client | None) -> list[Any]:
    span = f"{start:%Y-%m-%dT%H:%M:%SZ}/{end - timedelta(seconds=1):%Y-%m-%dT%H:%M:%SZ}"
    props: list[Any] = []
    for parameter in OBS_PARAMS:
        data = http.get_json(
            DMI,
            {"stationId": STATION, "parameterId": parameter, "datetime": span,
             "limit": DMI_LIMIT},
            client=client,
        )  # fmt: skip
        features = data.get("features", [])
        if len(features) >= DMI_LIMIT:
            raise ValueError(f"DMI {parameter}: hit the {DMI_LIMIT} row limit, fetch less")
        props += [f["properties"] for f in features]
    return props


def normalise_obs(records: list[Any]) -> pl.DataFrame:
    if not records:
        return pl.DataFrame(schema=OBS_SCHEMA)
    return (
        pl.DataFrame(
            [
                {
                    "ts": r["observed"],
                    "station": r["stationId"],
                    "parameter": r["parameterId"],
                    "value": r["value"],
                }
                for r in records
            ],
            schema={
                "ts": pl.String,
                "station": pl.String,
                "parameter": pl.String,
                "value": pl.Float64,
            },
        )  # fmt: skip
        .drop_nulls("value")
        .with_columns(ts_utc=pl.col("ts").str.to_datetime("%Y-%m-%dT%H:%M:%SZ", time_zone="UTC"))
        .select(OBS_SCHEMA.names())
        # DMI sometimes sends a reading twice; keep one.
        .unique(["ts_utc", "station", "parameter"], keep="last", maintain_order=True)
        .sort("ts_utc", "parameter")
    )


def validate(df: pl.DataFrame, key: list[str], month: Month, what: str) -> None:
    dupes = df.group_by(key).len().filter(pl.col("len") > 1)
    if not dupes.is_empty():
        raise ValueError(f"{what} {month.label}: {dupes.height} duplicate rows")
    outside = df.filter((pl.col("ts_utc") < month.start) | (pl.col("ts_utc") >= month.end))
    if not outside.is_empty():
        raise ValueError(f"{what} {month.label}: {outside.height} rows outside the month")


def _in_month(df: pl.DataFrame, month: Month) -> pl.DataFrame:
    return df.filter((pl.col("ts_utc") >= month.start) & (pl.col("ts_utc") < month.end))


def run_batch(group: list[Month], out: Path, client: httpx.Client | None = None) -> list[Path]:
    start, end = group[0].start, group[-1].end
    written: list[Path] = []

    locations = fetch_forecast(start, end, client)
    forecast = normalise_forecast(locations)
    obs_raw = fetch_obs(start, end, client)
    obs = normalise_obs(obs_raw)
    log.info("%s to %s: %d forecast rows, %d observations", start.date(), end.date(),
             forecast.height, obs.height)  # fmt: skip

    for month in group:
        f = _in_month(forecast, month)
        if not f.is_empty():
            validate(f, ["ts_utc", "point", "variable", "lead_days"], month, "forecast")
            # Raw: Open-Meteo's response cut to the month, per point.
            first, last = f"{month.start:%Y-%m-%dT%H:%M}", f"{month.end:%Y-%m-%dT%H:%M}"
            raw = [
                {**loc, "hourly": {k: [x for t, x in zip(loc["hourly"]["time"], v, strict=True)
                                       if first <= t < last]
                                   for k, v in loc["hourly"].items()}}
                for loc in locations
            ]  # fmt: skip
            paths = (
                out / "raw" / "weather_forecast" / "open-meteo" / f"{month.label}.json.gz",
                out / "curated" / "weather_forecast" / f"month={month.label}"
                / "weather_forecast.parquet",
            )  # fmt: skip
            storage.write_json_gz(paths[0], raw)
            storage.write_parquet(paths[1], f)
            written += paths
        o = _in_month(obs, month)
        if not o.is_empty():
            validate(o, ["ts_utc", "station", "parameter"], month, "observations")
            recs = [r for r in obs_raw if r["observed"][:7] == month.label]
            paths = (
                out / "raw" / "weather_obs" / "dmi" / f"{month.label}.json.gz",
                out / "curated" / "weather_obs" / f"month={month.label}" / "weather_obs.parquet",
            )
            storage.write_json_gz(paths[0], recs)
            storage.write_parquet(paths[1], o)
            written += paths
    return written


if __name__ == "__main__":
    job.main("weather", __doc__, "HF_PUBLIC_REPO", run_batch)
