from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
import respx

from ingest import co2, eds, job

ACTUAL: list[dict[str, Any]] = [
    {"Minutes5UTC": "2026-12-13T15:05:00", "Minutes5DK": "2026-12-13T16:05:00",
     "PriceArea": "DK2", "CO2Emission": 159.0},
    {"Minutes5UTC": "2026-12-13T15:00:00", "Minutes5DK": "2026-12-13T16:00:00",
     "PriceArea": "DK2", "CO2Emission": 158.0},
    {"Minutes5UTC": "2026-12-13T15:00:00", "Minutes5DK": "2026-12-13T16:00:00",
     "PriceArea": "DK1", "CO2Emission": None},
]  # fmt: skip
FORECAST: list[dict[str, Any]] = [
    {"Minutes5UTC": "2026-12-13T15:00:00", "Minutes5DK": "2026-12-13T16:00:00",
     "PriceArea": "DK2", "CO2Emission": 150.0},
]  # fmt: skip
DEC = next(job.months(date(2026, 12, 1), date(2026, 12, 2)))


def test_normalise_sorts_and_drops_nulls() -> None:
    df = co2.normalise(ACTUAL, "CO2Emis")
    assert df.schema == co2.SCHEMA
    assert df["ts_utc"].to_list() == [
        datetime(2026, 12, 13, 15, 0, tzinfo=UTC),
        datetime(2026, 12, 13, 15, 5, tzinfo=UTC),
    ]
    assert df["kind"].unique().to_list() == ["actual"]


def test_actual_and_forecast_share_a_timestamp() -> None:
    df = pl.concat([co2.normalise(ACTUAL, "CO2Emis"), co2.normalise(FORECAST, "CO2EmisProg")])
    co2.validate(df, DEC)  # same ts and area, different kind: not a duplicate


def test_validate_rejects_bad_values() -> None:
    bad = [{**FORECAST[0], "CO2Emission": 5000.0}]
    with pytest.raises(ValueError, match="sanity"):
        co2.validate(co2.normalise(bad, "CO2EmisProg"), DEC)


@respx.mock
def test_run_month_writes_files_and_filters_areas(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[1]
        return httpx.Response(
            200, json={"records": {"CO2Emis": ACTUAL, "CO2EmisProg": FORECAST}[name]}
        )

    route = respx.get(url__startswith=eds.BASE_URL).mock(side_effect=handler)
    files = co2.run_batch([DEC], tmp_path)

    assert {f.relative_to(tmp_path).as_posix() for f in files} == {
        "raw/co2/CO2Emis/2026-12.json.gz",
        "raw/co2/CO2EmisProg/2026-12.json.gz",
        "curated/co2/month=2026-12/co2.parquet",
    }
    assert route.calls.last.request.url.params["filter"] == '{"PriceArea": ["DK1", "DK2"]}'
    df = pl.read_parquet(tmp_path / "curated/co2/month=2026-12/co2.parquet")
    assert df.group_by("kind").len().sort("kind").rows() == [("actual", 2), ("forecast", 1)]
