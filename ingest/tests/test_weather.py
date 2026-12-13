from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
import respx

from ingest import http, job, weather

DEC = next(job.months(date(2026, 12, 1), date(2026, 12, 2)))
TIMES = ["2026-11-30T23:00", "2026-12-01T00:00", "2026-12-01T01:00"]


def location(scale: float) -> dict[str, Any]:
    hourly: dict[str, Any] = {"time": TIMES}
    for v in weather.VARIABLES:
        for n in weather.LEADS:
            hourly[weather._column(v, n)] = [scale + n, None, scale - n]
    return {"latitude": 55.0, "longitude": 12.0, "hourly": hourly}


LOCATIONS = [location(10.0 * (i + 1)) for i in range(len(weather.POINTS))]
OBS: list[dict[str, Any]] = [
    {"observed": "2026-12-01T00:10:00Z", "stationId": "06180", "parameterId": "temp_dry",
     "value": 1.5},
    {"observed": "2026-12-01T00:00:00Z", "stationId": "06180", "parameterId": "temp_dry",
     "value": 1.2},
    {"observed": "2026-12-01T00:00:00Z", "stationId": "06180", "parameterId": "temp_dry",
     "value": 1.2},
]  # fmt: skip


def test_forecast_is_long_and_drops_missing_hours() -> None:
    df = weather.normalise_forecast(LOCATIONS)
    n = len(weather.POINTS) * len(weather.VARIABLES) * len(weather.LEADS)
    assert df.height == 2 * n
    row = df.filter(
        (pl.col("point") == "horns_rev")
        & (pl.col("variable") == "wind_speed_100m")
        & (pl.col("lead_days") == 3)
        & (pl.col("ts_utc") == datetime(2026, 12, 1, 1, tzinfo=UTC))
    )
    assert row["value"].to_list() == [27.0]


def test_obs_drops_repeated_readings() -> None:
    df = weather.normalise_obs(OBS)
    assert df["value"].to_list() == [1.2, 1.5]
    weather.validate(df, ["ts_utc", "station", "parameter"], DEC, "observations")


def test_validate_rejects_rows_outside_the_month() -> None:
    df = weather.normalise_forecast(LOCATIONS)
    with pytest.raises(ValueError, match="outside the month"):
        weather.validate(df, ["ts_utc", "point", "variable", "lead_days"], DEC, "forecast")


@respx.mock
def test_run_batch_writes_both_sources(tmp_path: Path) -> None:
    respx.get(weather.OPEN_METEO).mock(return_value=httpx.Response(200, json=LOCATIONS))
    respx.get(weather.DMI).mock(
        return_value=httpx.Response(200, json={"features": [{"properties": o} for o in OBS]})
    )
    files = weather.run_batch([DEC], tmp_path)
    assert {f.relative_to(tmp_path).as_posix() for f in files} == {
        "raw/weather_forecast/open-meteo/2026-12.json.gz",
        "curated/weather_forecast/month=2026-12/weather_forecast.parquet",
        "raw/weather_obs/dmi/2026-12.json.gz",
        "curated/weather_obs/month=2026-12/weather_obs.parquet",
    }
    f = pl.read_parquet(
        tmp_path / "curated/weather_forecast/month=2026-12/weather_forecast.parquet"
    )
    assert f["ts_utc"].min() == datetime(2026, 12, 1, 1, tzinfo=UTC)


@respx.mock
def test_get_json_honours_retry_after() -> None:
    route = respx.get("https://example.test/x")
    route.side_effect = [
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(503),
        httpx.Response(200, json={"ok": True}),
    ]
    waits: list[float] = []
    assert http.get_json("https://example.test/x", {}, sleep=waits.append) == {"ok": True}
    assert waits == [8.0, 4.0]


@respx.mock
def test_get_json_fails_fast_on_client_errors() -> None:
    respx.get("https://example.test/x").mock(return_value=httpx.Response(400, text="bad date"))
    with pytest.raises(http.HTTPError, match="400"):
        http.get_json("https://example.test/x", {}, sleep=lambda _: None)
