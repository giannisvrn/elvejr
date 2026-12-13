from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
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


def _rows(area: str, start: datetime, values: list[float]) -> list[dict[str, Any]]:
    return [
        {
            "Minutes5UTC": (start + timedelta(minutes=5 * i)).strftime("%Y-%m-%dT%H:%M:%S"),
            "PriceArea": area,
            "CO2Emission": v,
        }
        for i, v in enumerate(values)
    ]


def test_drops_a_small_glitch() -> None:
    # 12 negative values (one hour, like the 2026-03-29 DST glitch) among 1200 good ones.
    good = _rows("DK2", datetime(2026, 12, 1, tzinfo=UTC), [150.0] * 1200)
    glitch = _rows("DK1", datetime(2026, 12, 2, tzinfo=UTC), [-150.0] * 12)
    df = co2.normalise(good + glitch, "CO2Emis")
    out = co2.drop_out_of_range(df, DEC)
    assert out.height == 1200
    assert out["co2_g_kwh"].min() == 150.0


def test_fails_when_many_values_are_bad() -> None:
    start = datetime(2026, 12, 1, tzinfo=UTC)
    rows = _rows("DK1", start, [150.0] * 10) + _rows("DK2", start, [5000.0] * 2)
    with pytest.raises(ValueError, match="sanity"):
        co2.drop_out_of_range(co2.normalise(rows, "CO2Emis"), DEC)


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
