"""Ingest day-ahead electricity prices from Energi Data Service.

Prices live in two datasets: `Elspotprices` (hourly) and `DayAheadPrices`
(15-minute). The switch happened at Danish midnight on 1 October 2025, which is
22:00 UTC on 30 September, so September 2025 needs both datasets.

Like every job it rewrites whole months (see ingest/job.py). Output layout,
the same as in the dataset repo:

    raw/prices/<dataset>/<YYYY-MM>.json.gz         records as returned by the API
    curated/prices/month=<YYYY-MM>/prices.parquet  one row per (ts_utc, price_area)

Prices are not CC BY 4.0 (see docs/sources.md), so they go to the private
dataset repo named in HF_PRICES_REPO.

    python -m ingest.prices                                   # recent months, local only
    python -m ingest.prices --start 2024-01-01 --upload       # backfill and push
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import polars as pl

from ingest import eds, job, storage
from ingest.job import Month

log = logging.getLogger("ingest.prices")

# First 15-minute delivery period: 2025-10-01 00:00 Danish time.
CUTOVER = datetime(2025, 9, 30, 22, tzinfo=UTC)

# Sanity bounds in EUR/MWh. The SDAC harmonised limits are -500 and +4000;
# anything outside a wider band means the data or our parsing is broken.
PRICE_MIN, PRICE_MAX = -1000.0, 10000.0

SCHEMA = pl.Schema(
    {
        "ts_utc": pl.Datetime("us", "UTC"),
        "price_area": pl.String(),
        "resolution_min": pl.Int16(),
        "price_eur_mwh": pl.Float64(),
        "price_dkk_mwh": pl.Float64(),
        "source": pl.String(),
    }
)


TS_KEY = {"Elspotprices": "HourUTC", "DayAheadPrices": "TimeUTC"}


def segments(start: datetime, end: datetime) -> list[tuple[str, datetime, datetime]]:
    """(dataset, start, end) pieces that together cover [start, end)."""
    if end <= CUTOVER:
        return [("Elspotprices", start, end)]
    if start >= CUTOVER:
        return [("DayAheadPrices", start, end)]
    return [("Elspotprices", start, CUTOVER), ("DayAheadPrices", CUTOVER, end)]


def normalise(records: list[eds.Record], dataset: str) -> pl.DataFrame:
    if dataset == "DayAheadPrices":
        cols = {
            "TimeUTC": "ts_utc",
            "DayAheadPriceEUR": "price_eur_mwh",
            "DayAheadPriceDKK": "price_dkk_mwh",
            "PriceArea": "price_area",
        }
        resolution = 15
    elif dataset == "Elspotprices":
        cols = {
            "HourUTC": "ts_utc",
            "SpotPriceEUR": "price_eur_mwh",
            "SpotPriceDKK": "price_dkk_mwh",
            "PriceArea": "price_area",
        }
        resolution = 60
    else:
        raise ValueError(f"unknown price dataset {dataset}")

    if not records:
        return pl.DataFrame(schema=SCHEMA)

    df = (
        pl.DataFrame(records)
        .select([pl.col(src).alias(dst) for src, dst in cols.items()])
        .with_columns(
            pl.col("ts_utc").str.to_datetime("%Y-%m-%dT%H:%M:%S", time_zone="UTC"),
            pl.col("price_eur_mwh").cast(pl.Float64),
            pl.col("price_dkk_mwh").cast(pl.Float64),
            pl.lit(resolution, pl.Int16).alias("resolution_min"),
            pl.lit(dataset).alias("source"),
        )
        # Very old rows for some areas carry no price at all.
        .filter(pl.col("price_eur_mwh").is_not_null() | pl.col("price_dkk_mwh").is_not_null())
        .select(list(SCHEMA))
        .sort("ts_utc", "price_area")
    )
    return df.cast(SCHEMA)


def validate(df: pl.DataFrame, month: Month) -> None:
    if df.is_empty():
        return
    dupes = df.group_by("ts_utc", "price_area").len().filter(pl.col("len") > 1)
    if not dupes.is_empty():
        raise ValueError(f"{month.label}: {dupes.height} duplicate (ts_utc, price_area) rows")
    outside = df.filter((pl.col("ts_utc") < month.start) | (pl.col("ts_utc") >= month.end))
    if not outside.is_empty():
        raise ValueError(f"{month.label}: {outside.height} rows outside the month")
    bad = df.filter(~pl.col("price_eur_mwh").is_between(PRICE_MIN, PRICE_MAX))
    if not bad.is_empty():
        raise ValueError(f"{month.label}: {bad.height} prices outside sanity bounds")


def run_batch(group: list[Month], out: Path, client: httpx.Client | None = None) -> list[Path]:
    fetched: dict[str, dict[str, list[eds.Record]]] = {}
    for dataset, seg_start, seg_end in segments(group[0].start, group[-1].end):
        records = eds.fetch(dataset, seg_start, seg_end, client=client)
        log.info(
            "%s to %s: %d records from %s", seg_start.date(), seg_end.date(), len(records), dataset
        )
        fetched[dataset] = job.by_month(records, TS_KEY[dataset])

    written: list[Path] = []
    for month in group:
        frames: list[pl.DataFrame] = []
        for dataset, per_month in fetched.items():
            records = per_month.get(month.label, [])
            if not records:
                continue  # nothing published yet
            raw = out / "raw" / "prices" / dataset / f"{month.label}.json.gz"
            storage.write_json_gz(raw, records)
            written.append(raw)
            frames.append(normalise(records, dataset))
        if not frames:
            continue
        df = pl.concat(frames).sort("ts_utc", "price_area")
        validate(df, month)
        curated = out / "curated" / "prices" / f"month={month.label}" / "prices.parquet"
        storage.write_parquet(curated, df)
        written.append(curated)
        log.info("%s: %d rows", month.label, df.height)
    return written


if __name__ == "__main__":
    job.main("prices", __doc__, "HF_PRICES_REPO", run_batch)
