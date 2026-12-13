from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
import respx

from ingest import eds, job, production

DEC = next(job.months(date(2026, 12, 1), date(2026, 12, 2)))
REALTIME, SETTLEMENT, FORECAST = production.SOURCES

PRODEX: list[dict[str, Any]] = [
    {"Minutes5UTC": "2026-12-13T15:05:00", "Minutes5DK": "2026-12-13T16:05:00", "PriceArea": "DK2",
     "OffshoreWindPower": 410.5, "OnshoreWindPower": 120, "SolarPower": None,
     "ExchangeSweden": -300.0},
    {"Minutes5UTC": "2026-12-13T15:00:00", "Minutes5DK": "2026-12-13T16:00:00", "PriceArea": "DK2",
     "OffshoreWindPower": 400.0, "OnshoreWindPower": 118.2, "SolarPower": 0.0,
     "ExchangeSweden": -310.0},
]  # fmt: skip
FORECASTS: list[dict[str, Any]] = [
    {"HourUTC": "2026-12-13T22:00:00", "HourDK": "2026-12-13T23:00:00", "PriceArea": "DK1",
     "ForecastType": ft, "ForecastDayAhead": v, "ForecastIntraday": None, "Forecast5Hour": None,
     "Forecast1Hour": None, "ForecastCurrent": v, "TimestampUTC": "2026-12-13T15:00:22",
     "TimestampDK": "2026-12-13T16:00:22"}
    for ft, v in [("Offshore Wind", 158.9), ("Onshore Wind", 91), ("Solar", 0.0)]
]  # fmt: skip


def test_normalise_renames_time_and_casts_numbers() -> None:
    df = production.normalise(PRODEX, REALTIME)
    assert "Minutes5DK" not in df.columns
    assert df["ts_utc"].to_list() == [
        datetime(2026, 12, 13, 15, 0, tzinfo=UTC),
        datetime(2026, 12, 13, 15, 5, tzinfo=UTC),
    ]
    assert df.schema["OnshoreWindPower"] == pl.Float64
    assert df.schema["SolarPower"] == pl.Float64
    production.validate(df, REALTIME, DEC)


def test_forecast_rows_are_unique_per_type() -> None:
    df = production.normalise(FORECASTS, FORECAST)
    assert df.schema["ForecastType"] == pl.String
    assert df.schema["TimestampUTC"] == pl.String
    production.validate(df, FORECAST, DEC)
    with pytest.raises(ValueError, match="duplicate"):
        production.validate(
            production.normalise(FORECASTS + FORECASTS[:1], FORECAST), FORECAST, DEC
        )


@respx.mock
def test_run_batch_writes_each_source(tmp_path: Path) -> None:
    data = {"ElectricityProdex5MinRealtime": PRODEX, "ProductionConsumptionSettlement": [],
            "Forecasts_Hour": FORECASTS}  # fmt: skip

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"records": data[request.url.path.rsplit("/", 1)[1]]})

    respx.get(url__startswith=eds.BASE_URL).mock(side_effect=handler)
    files = production.run_batch([DEC], tmp_path)
    assert {f.relative_to(tmp_path).as_posix() for f in files} == {
        "raw/production_realtime/ElectricityProdex5MinRealtime/2026-12.json.gz",
        "curated/production_realtime/month=2026-12/production_realtime.parquet",
        "raw/wind_solar_forecast/Forecasts_Hour/2026-12.json.gz",
        "curated/wind_solar_forecast/month=2026-12/wind_solar_forecast.parquet",
    }
