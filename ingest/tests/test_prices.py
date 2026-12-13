from __future__ import annotations

import gzip
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
import respx

from ingest import eds, job, prices

DAP: list[dict[str, Any]] = [
    {
        "TimeUTC": "2025-10-01T00:15:00",
        "TimeDK": "2025-10-01T02:15:00",
        "PriceArea": "DK2",
        "DayAheadPriceEUR": 84.88,
        "DayAheadPriceDKK": 633.71,
    },
    {
        "TimeUTC": "2025-10-01T00:00:00",
        "TimeDK": "2025-10-01T02:00:00",
        "PriceArea": "DK2",
        "DayAheadPriceEUR": 85.29,
        "DayAheadPriceDKK": 636.77,
    },
]
SPOT: list[dict[str, Any]] = [
    {
        "HourUTC": "2025-09-30T21:00:00",
        "HourDK": "2025-09-30T23:00:00",
        "PriceArea": "DK1",
        "SpotPriceDKK": 690.7,
        "SpotPriceEUR": 92.54,
    },
    {
        "HourUTC": "1999-07-01T00:00:00",
        "HourDK": "1999-07-01T02:00:00",
        "PriceArea": "DK2",
        "SpotPriceDKK": None,
        "SpotPriceEUR": None,
    },
]


def test_months_split_on_calendar_and_cutover() -> None:
    ms = list(job.months(date(2025, 9, 20), date(2025, 10, 2)))
    assert [m.label for m in ms] == ["2025-09", "2025-10"]
    sep, oct_ = ms
    assert prices.segments(sep.start, sep.end) == [
        ("Elspotprices", sep.start, prices.CUTOVER),
        ("DayAheadPrices", prices.CUTOVER, sep.end),
    ]
    assert prices.segments(oct_.start, oct_.end) == [("DayAheadPrices", oct_.start, oct_.end)]
    assert datetime(2025, 9, 30, 22, tzinfo=UTC) == prices.CUTOVER


def test_months_cross_year() -> None:
    assert [m.label for m in job.months(date(2025, 12, 31), date(2026, 1, 2))] == [
        "2025-12",
        "2026-01",
    ]


def test_months_end_is_exclusive() -> None:
    assert [m.label for m in job.months(date(2026, 1, 5), date(2026, 2, 1))] == ["2026-01"]


def test_normalise_day_ahead() -> None:
    df = prices.normalise(DAP, "DayAheadPrices")
    assert df.schema == prices.SCHEMA
    assert df["ts_utc"].to_list() == [
        datetime(2025, 10, 1, 0, 0, tzinfo=UTC),
        datetime(2025, 10, 1, 0, 15, tzinfo=UTC),
    ]
    assert df["resolution_min"].unique().to_list() == [15]


def test_normalise_elspot_drops_empty_prices() -> None:
    df = prices.normalise(SPOT, "Elspotprices")
    assert df.height == 1
    assert df.row(0, named=True)["price_eur_mwh"] == 92.54
    assert df.row(0, named=True)["resolution_min"] == 60


def test_normalise_empty() -> None:
    assert prices.normalise([], "DayAheadPrices").is_empty()


def test_validate_rejects_duplicates() -> None:
    df = prices.normalise(DAP + DAP[:1], "DayAheadPrices")
    month = next(job.months(date(2025, 10, 1), date(2025, 10, 2)))
    with pytest.raises(ValueError, match="duplicate"):
        prices.validate(df, month)


def test_validate_rejects_rows_outside_month() -> None:
    df = prices.normalise(DAP, "DayAheadPrices")
    month = next(job.months(date(2025, 11, 1), date(2025, 11, 2)))
    with pytest.raises(ValueError, match="outside the month"):
        prices.validate(df, month)


@respx.mock
def test_fetch_waits_on_rate_limit_then_succeeds() -> None:
    route = respx.get(f"{eds.BASE_URL}/DayAheadPrices").mock(
        side_effect=[
            httpx.Response(
                429,
                json={
                    "statusCode": 429,
                    "message": "Rate limit is exceeded. Try again in 37 seconds.",
                },
            ),
            httpx.Response(200, json={"records": DAP}),
        ]
    )
    waits: list[float] = []
    out = eds.fetch(
        "DayAheadPrices",
        datetime(2025, 10, 1, tzinfo=UTC),
        datetime(2025, 11, 1, tzinfo=UTC),
        sleep=waits.append,
    )
    assert out == DAP
    assert waits == [39]
    params = route.calls.last.request.url.params
    assert params["start"] == "2025-10-01T00:00"
    assert params["timezone"] == "UTC"
    assert params["limit"] == "0"


@respx.mock
def test_fetch_gives_up() -> None:
    respx.get(f"{eds.BASE_URL}/DayAheadPrices").mock(return_value=httpx.Response(503))
    with pytest.raises(eds.EDSError):
        eds.fetch(
            "DayAheadPrices",
            datetime(2025, 10, 1, tzinfo=UTC),
            datetime(2025, 11, 1, tzinfo=UTC),
            max_attempts=3,
            sleep=lambda _: None,
        )


def test_fetch_rejects_naive_datetimes() -> None:
    with pytest.raises(ValueError):
        eds.fetch("DayAheadPrices", datetime(2025, 10, 1), datetime(2025, 11, 1, tzinfo=UTC))


@respx.mock
def test_run_writes_raw_and_curated(tmp_path: Path) -> None:
    cutover_quarter = {
        "TimeUTC": "2025-09-30T22:00:00",
        "TimeDK": "2025-10-01T00:00:00",
        "PriceArea": "DK2",
        "DayAheadPriceEUR": 80.0,
        "DayAheadPriceDKK": 597.0,
    }
    data = {"Elspotprices": SPOT[:1], "DayAheadPrices": [*DAP, cutover_quarter]}
    time_col = {"Elspotprices": "HourUTC", "DayAheadPrices": "TimeUTC"}

    def handler(request: httpx.Request) -> httpx.Response:
        # Behave like the API: return only records with start <= time < end.
        name = request.url.path.rsplit("/", 1)[1]
        lo, hi = request.url.params["start"], request.url.params["end"]
        recs = [r for r in data[name] if lo <= r[time_col[name]][:16] < hi]
        return httpx.Response(200, json={"records": recs})

    respx.get(url__startswith=eds.BASE_URL).mock(side_effect=handler)
    files = job.run(prices.run_batch, date(2025, 9, 1), date(2025, 10, 2), tmp_path)

    assert {f.relative_to(tmp_path).as_posix() for f in files} == {
        "raw/prices/Elspotprices/2025-09.json.gz",
        "raw/prices/DayAheadPrices/2025-09.json.gz",
        "curated/prices/month=2025-09/prices.parquet",
        "raw/prices/DayAheadPrices/2025-10.json.gz",
        "curated/prices/month=2025-10/prices.parquet",
    }
    raw = json.loads(
        gzip.decompress((tmp_path / "raw/prices/DayAheadPrices/2025-10.json.gz").read_bytes())
    )
    assert raw == DAP
    df = pl.read_parquet(tmp_path / "curated/prices/month=2025-10/prices.parquet")
    assert df.height == 2
    sep = pl.read_parquet(tmp_path / "curated/prices/month=2025-09/prices.parquet")
    assert sep["source"].to_list() == ["Elspotprices", "DayAheadPrices"]
    assert sep["resolution_min"].to_list() == [60, 15]


@respx.mock
def test_run_skips_empty_future_month(tmp_path: Path) -> None:
    respx.get(url__startswith=eds.BASE_URL).mock(
        return_value=httpx.Response(200, json={"records": []})
    )
    assert job.run(prices.run_batch, date(2030, 1, 1), date(2030, 1, 2), tmp_path) == []


@respx.mock
def test_batch_makes_one_request_per_dataset(tmp_path: Path) -> None:
    route = respx.get(f"{eds.BASE_URL}/DayAheadPrices").mock(
        return_value=httpx.Response(200, json={"records": DAP})
    )
    # Six months in one batch: a single request, split locally.
    files = job.run(prices.run_batch, date(2025, 10, 1), date(2026, 4, 1), tmp_path, batch=6)
    assert route.call_count == 1
    assert route.calls.last.request.url.params["end"] == "2026-04-01T00:00"
    assert [f.relative_to(tmp_path).as_posix() for f in files if f.suffix == ".parquet"] == [
        "curated/prices/month=2025-10/prices.parquet"
    ]


def test_by_month_groups_on_utc_label() -> None:
    grouped = job.by_month(DAP, "TimeUTC")
    assert list(grouped) == ["2025-10"]
    assert len(grouped["2025-10"]) == 2
