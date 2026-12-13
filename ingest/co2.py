"""Ingest CO2 intensity of Danish electricity from Energi Data Service.

Two datasets, both 5-minute resolution, both CC BY 4.0 (so they go to the
public dataset repo named in HF_PUBLIC_REPO):

    CO2Emis      measured intensity, g/kWh, per price area
    CO2EmisProg  Energinet's forecast, updated every 15 minutes, at least
                 9 hours ahead; only the latest forecast per timestamp is kept

Output layout, the same as in the dataset repo:

    raw/co2/<dataset>/<YYYY-MM>.json.gz
    curated/co2/month=<YYYY-MM>/co2.parquet   one row per (ts_utc, price_area, kind)

    python -m ingest.co2                              # recent months, local only
    python -m ingest.co2 --start 2024-01-01 --upload  # backfill and push
"""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
import polars as pl

from ingest import eds, job, storage
from ingest.job import Month

log = logging.getLogger("ingest.co2")

DATASETS = {"CO2Emis": "actual", "CO2EmisProg": "forecast"}
AREAS = ["DK1", "DK2"]

# g CO2/kWh. Danish values sit well under 500; above 1500 means broken data.
CO2_MIN, CO2_MAX = 0.0, 1500.0

# The source has known one-off glitches: on 2026-03-29, the switch to summer
# time, DK1 reports about -150 to -320 g/kWh for an hour. Rows outside the
# bounds are dropped from the curated table (the raw file keeps them), unless
# there are so many that our parsing is more likely to be wrong than the data.
MAX_BAD_SHARE = 0.01

SCHEMA = pl.Schema(
    {
        "ts_utc": pl.Datetime("us", "UTC"),
        "price_area": pl.String(),
        "kind": pl.String(),
        "co2_g_kwh": pl.Float64(),
    }
)


def normalise(records: list[eds.Record], dataset: str) -> pl.DataFrame:
    kind = DATASETS[dataset]
    if not records:
        return pl.DataFrame(schema=SCHEMA)
    df = (
        pl.DataFrame(records)
        .select(
            pl.col("Minutes5UTC")
            .str.to_datetime("%Y-%m-%dT%H:%M:%S", time_zone="UTC")
            .alias("ts_utc"),
            pl.col("PriceArea").alias("price_area"),
            pl.lit(kind).alias("kind"),
            pl.col("CO2Emission").cast(pl.Float64).alias("co2_g_kwh"),
        )
        .filter(pl.col("co2_g_kwh").is_not_null())
        .sort("ts_utc", "price_area")
    )
    return df.cast(SCHEMA)


def drop_out_of_range(df: pl.DataFrame, month: Month) -> pl.DataFrame:
    ok = pl.col("co2_g_kwh").is_between(CO2_MIN, CO2_MAX)
    bad = df.filter(~ok)
    if bad.is_empty():
        return df
    if bad.height > MAX_BAD_SHARE * df.height:
        raise ValueError(
            f"{month.label}: {bad.height} of {df.height} CO2 values outside sanity bounds"
        )
    spans = bad.group_by("price_area", "kind").agg(
        pl.len(), pl.col("ts_utc").min().alias("first"), pl.col("co2_g_kwh").min().alias("min")
    )
    for r in spans.iter_rows(named=True):
        log.warning(
            "%s: dropped %d out-of-range %s %s values from %s (min %.0f g/kWh)",
            month.label,
            r["len"],
            r["price_area"],
            r["kind"],
            r["first"],
            r["min"],
        )
    return df.filter(ok)


def validate(df: pl.DataFrame, month: Month) -> None:
    if df.is_empty():
        return
    dupes = df.group_by("ts_utc", "price_area", "kind").len().filter(pl.col("len") > 1)
    if not dupes.is_empty():
        raise ValueError(f"{month.label}: {dupes.height} duplicate rows")
    outside = df.filter((pl.col("ts_utc") < month.start) | (pl.col("ts_utc") >= month.end))
    if not outside.is_empty():
        raise ValueError(f"{month.label}: {outside.height} rows outside the month")


def run_batch(group: list[Month], out: Path, client: httpx.Client | None = None) -> list[Path]:
    start, end = group[0].start, group[-1].end
    fetched: dict[str, dict[str, list[eds.Record]]] = {}
    for dataset in DATASETS:
        records = eds.fetch(dataset, start, end, {"PriceArea": AREAS}, client=client)
        log.info("%s to %s: %d records from %s", start.date(), end.date(), len(records), dataset)
        fetched[dataset] = job.by_month(records, "Minutes5UTC")

    written: list[Path] = []
    for month in group:
        frames: list[pl.DataFrame] = []
        for dataset, per_month in fetched.items():
            records = per_month.get(month.label, [])
            if not records:
                continue
            raw = out / "raw" / "co2" / dataset / f"{month.label}.json.gz"
            storage.write_json_gz(raw, records)
            written.append(raw)
            frames.append(normalise(records, dataset))
        if not frames:
            continue
        df = drop_out_of_range(pl.concat(frames).sort("ts_utc", "price_area", "kind"), month)
        validate(df, month)
        curated = out / "curated" / "co2" / f"month={month.label}" / "co2.parquet"
        storage.write_parquet(curated, df)
        written.append(curated)
    return written


if __name__ == "__main__":
    job.main("co2", __doc__, "HF_PUBLIC_REPO", run_batch)
