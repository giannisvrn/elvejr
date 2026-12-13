"""Ingest production, cross-border exchange and wind/solar forecasts.

Three Energi Data Service datasets, all CC BY 4.0, so they go to the public
dataset repo in HF_PUBLIC_REPO:

    ElectricityProdex5MinRealtime    5-min production by type and flow on each
                                     interconnector, live (MW)
    ProductionConsumptionSettlement  hourly settled production, exchange and
                                     consumption (MWh), about 10 days behind
    Forecasts_Hour                   hourly wind and solar forecasts by type:
                                     day-ahead, intraday and latest (MWh/h)

Columns keep Energinet's names; only the UTC time column becomes ts_utc and the
Danish-time column is dropped. Settlement data arrives late, so the scheduled
run looks back 14 days instead of 2. Output layout:

    raw/<slug>/<dataset>/<YYYY-MM>.json.gz
    curated/<slug>/month=<YYYY-MM>/<slug>.parquet

    python -m ingest.production                              # recent months, local only
    python -m ingest.production --start 2024-01-01 --upload  # backfill and push
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import httpx
import polars as pl

from ingest import eds, job, storage
from ingest.job import Month

log = logging.getLogger("ingest.production")

AREAS = ["DK1", "DK2"]


@dataclass(frozen=True)
class Source:
    dataset: str
    slug: str
    time_col: str  # UTC time column
    drop: tuple[str, ...]  # Danish-time columns
    key: tuple[str, ...]  # unique per row, besides ts_utc
    text_cols: tuple[str, ...] = ("PriceArea",)


SOURCES = [
    Source("ElectricityProdex5MinRealtime", "production_realtime", "Minutes5UTC",
           ("Minutes5DK",), ("PriceArea",)),
    Source("ProductionConsumptionSettlement", "production_settlement", "HourUTC",
           ("HourDK",), ("PriceArea",)),
    Source("Forecasts_Hour", "wind_solar_forecast", "HourUTC",
           ("HourDK", "TimestampDK"), ("PriceArea", "ForecastType"),
           ("PriceArea", "ForecastType", "TimestampUTC")),
]  # fmt: skip


def normalise(records: list[eds.Record], src: Source) -> pl.DataFrame:
    if not records:
        return pl.DataFrame()
    df = pl.DataFrame(records, infer_schema_length=None).drop(src.drop, strict=False)
    numeric = [c for c in df.columns if c not in (src.time_col, *src.text_cols)]
    return (
        df.with_columns(
            pl.col(src.time_col)
            .str.to_datetime("%Y-%m-%dT%H:%M:%S", time_zone="UTC")
            .alias(src.time_col),
            *[pl.col(c).cast(pl.Float64) for c in numeric],
        )
        .rename({src.time_col: "ts_utc"})
        .sort("ts_utc", *src.key)
    )


def validate(df: pl.DataFrame, src: Source, month: Month) -> None:
    if df.is_empty():
        return
    dupes = df.group_by("ts_utc", *src.key).len().filter(pl.col("len") > 1)
    if not dupes.is_empty():
        raise ValueError(f"{src.slug} {month.label}: {dupes.height} duplicate rows")
    outside = df.filter((pl.col("ts_utc") < month.start) | (pl.col("ts_utc") >= month.end))
    if not outside.is_empty():
        raise ValueError(f"{src.slug} {month.label}: {outside.height} rows outside the month")


def run_batch(group: list[Month], out: Path, client: httpx.Client | None = None) -> list[Path]:
    start, end = group[0].start, group[-1].end
    written: list[Path] = []
    for src in SOURCES:
        records = eds.fetch(src.dataset, start, end, {"PriceArea": AREAS}, client=client)
        log.info(
            "%s to %s: %d records from %s", start.date(), end.date(), len(records), src.dataset
        )
        per_month = job.by_month(records, src.time_col)
        for month in group:
            recs = per_month.get(month.label, [])
            if not recs:
                continue
            df = normalise(recs, src)
            validate(df, src, month)
            raw = out / "raw" / src.slug / src.dataset / f"{month.label}.json.gz"
            curated = out / "curated" / src.slug / f"month={month.label}" / f"{src.slug}.parquet"
            storage.write_json_gz(raw, recs)
            storage.write_parquet(curated, df)
            written += [raw, curated]
    return written


if __name__ == "__main__":
    job.main("production", __doc__, "HF_PUBLIC_REPO", run_batch, lookback_days=14)
