"""Ingest day-ahead electricity prices from Energi Data Service.

Prices live in two datasets: `Elspotprices` (hourly) and `DayAheadPrices`
(15-minute). The switch happened at Danish midnight on 1 October 2025, which is
22:00 UTC on 30 September, so September 2025 needs both datasets.

The job works month by month and rewrites whole months, which makes every run
idempotent: a daily run re-fetches the current month, and a backfill is the
same code over a longer range. Output layout (same as the dataset repo):

    raw/prices/<dataset>/<YYYY-MM>.json.gz         records as returned by the API
    curated/prices/month=<YYYY-MM>/prices.parquet  one row per (ts_utc, price_area)

Prices are not CC BY 4.0 (see docs/sources.md), so they go to the private
dataset repo named in HF_PRICES_REPO.

    python -m ingest.prices                                   # recent months, local only
    python -m ingest.prices --start 2024-01-01 --upload       # backfill and push
"""

from __future__ import annotations

import argparse
import logging
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl

from ingest import eds, storage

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


@dataclass(frozen=True)
class Month:
    start: datetime
    end: datetime

    @property
    def label(self) -> str:
        return self.start.strftime("%Y-%m")

    def segments(self) -> list[tuple[str, datetime, datetime]]:
        """(dataset, start, end) pieces that together cover the month."""
        if self.end <= CUTOVER:
            return [("Elspotprices", self.start, self.end)]
        if self.start >= CUTOVER:
            return [("DayAheadPrices", self.start, self.end)]
        return [("Elspotprices", self.start, CUTOVER), ("DayAheadPrices", CUTOVER, self.end)]


def months(start: date, end: date) -> Iterator[Month]:
    """Calendar months (UTC) overlapping [start, end)."""
    cur = datetime(start.year, start.month, 1, tzinfo=UTC)
    stop = datetime(end.year, end.month, end.day, tzinfo=UTC)
    while cur < stop:
        nxt = datetime(cur.year + cur.month // 12, cur.month % 12 + 1, 1, tzinfo=UTC)
        yield Month(cur, nxt)
        cur = nxt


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


def run(start: date, end: date, out: Path, client: httpx.Client | None = None) -> list[Path]:
    written: list[Path] = []
    for month in months(start, end):
        frames: list[pl.DataFrame] = []
        for dataset, seg_start, seg_end in month.segments():
            records = eds.fetch(dataset, seg_start, seg_end, client=client)
            log.info("%s: %d records from %s", month.label, len(records), dataset)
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
    return written


def _parse_args() -> argparse.Namespace:
    today = datetime.now(UTC).date()
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    # Default: the month of two days ago through tomorrow, so the first days of
    # a month still refresh the previous one and tomorrow's prices are included.
    p.add_argument("--start", type=date.fromisoformat, default=today - timedelta(days=2))
    p.add_argument(
        "--end", type=date.fromisoformat, default=today + timedelta(days=2), help="exclusive"
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("data/staging"),
        help="local output folder when not uploading",
    )
    p.add_argument(
        "--upload",
        action="store_true",
        help="push to the dataset repo in HF_PRICES_REPO using HF_TOKEN",
    )
    return p.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parse_args()
    if args.start >= args.end:
        raise SystemExit("--start must be before --end")
    if not args.upload:
        files = run(args.start, args.end, args.out)
        log.info("wrote %d files under %s", len(files), args.out)
        return
    repo, token = storage.required_env("HF_PRICES_REPO"), storage.required_env("HF_TOKEN")
    with tempfile.TemporaryDirectory() as tmp:
        files = run(args.start, args.end, Path(tmp))
        storage.upload(
            Path(tmp), repo, token, f"prices {args.start} to {args.end} ({len(files)} files)"
        )


if __name__ == "__main__":
    main()
