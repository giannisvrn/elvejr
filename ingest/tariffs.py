"""Ingest the per-kWh charges a Copenhagen household pays, from Energi Data Service.

`DatahubPricelist` (CC BY 4.0, so the public repo in HF_PUBLIC_REPO) lists every
grid company's charges with the period each applies to. A household in the
Radius grid area (DK2, Copenhagen) pays, per kWh and before VAT:

    Radius Elnet      DT_C_01   grid tariff, by hour of day (peak 17-21)
    Radius Elnet      DT_C_03   rådighedstarif, flat, only for customers with their
                                own production (ended 2026-01-01; not in the
                                household price)
    Energinet         40000     transmission tariff, flat
    Energinet         41000     system tariff, flat
    Energinet         EA-001    electricity tax (elafgift), flat

Price1..Price24 are the hours 00-01 .. 23-24 Danish time; a flat charge only
fills Price1. The table is small, so every run rewrites it whole:

    raw/tariffs/DatahubPricelist.json.gz
    curated/tariffs/tariffs.parquet   one row per (charge, valid_from, hour)

    python -m ingest.tariffs            # local only
    python -m ingest.tariffs --upload
"""

from __future__ import annotations

import argparse
import logging
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
import polars as pl

from ingest import eds, storage

log = logging.getLogger("ingest.tariffs")

RADIUS = "Radius Elnet A/S"
ENERGINET_GLN = "5790000432752"  # Energinet's rows have no ChargeOwner name
RADIUS_CODES = ["DT_C_01", "DT_C_03"]
ENERGINET_CODES = ["40000", "41000", "EA-001"]

# ValidFrom window. Early enough for every charge in force since the price
# history starts (2024), late enough for announced future rates.
SINCE = datetime(2020, 1, 1, tzinfo=UTC)
UNTIL = datetime(2100, 1, 1, tzinfo=UTC)

# kr/kWh. Household charges sit well under 2 kr; outside this means broken data.
PRICE_MIN, PRICE_MAX = -1.0, 10.0

SCHEMA = pl.Schema(
    {
        "owner": pl.String(),
        "code": pl.String(),
        "note": pl.String(),
        "is_tax": pl.Boolean(),
        "valid_from": pl.Datetime("us"),  # Danish local time, as published
        "valid_to": pl.Datetime("us"),  # exclusive; null = until further notice
        "hour": pl.Int8(),
        "price_dkk_kwh": pl.Float64(),
    }
)


def fetch(client: httpx.Client | None = None) -> list[eds.Record]:
    radius = eds.fetch(
        "DatahubPricelist",
        SINCE,
        UNTIL,
        {"ChargeOwner": [RADIUS], "ChargeTypeCode": RADIUS_CODES, "ChargeType": ["D03"]},
        client=client,
    )
    energinet = eds.fetch(
        "DatahubPricelist",
        SINCE,
        UNTIL,
        {"GLN_Number": [ENERGINET_GLN], "ChargeTypeCode": ENERGINET_CODES, "ChargeType": ["D03"]},
        client=client,
    )
    log.info("%d Radius and %d Energinet tariff periods", len(radius), len(energinet))
    return sorted(
        radius + energinet,
        key=lambda r: (r["GLN_Number"], r["ChargeTypeCode"], r["ValidFrom"]),
    )


def normalise(records: list[eds.Record]) -> pl.DataFrame:
    rows = []
    for r in records:
        hourly = [r.get(f"Price{h}") for h in range(1, 25)]
        flat = all(p is None for p in hourly[1:])
        for h in range(24):
            price = hourly[0] if flat else hourly[h]
            if price is None:
                raise ValueError(f"{r['ChargeTypeCode']} {r['ValidFrom']}: no price for hour {h}")
            rows.append(
                {
                    "owner": RADIUS if r["GLN_Number"] != ENERGINET_GLN else "Energinet",
                    "code": r["ChargeTypeCode"],
                    "note": r["Note"],
                    "is_tax": bool(r["TaxIndicator"]),
                    "valid_from": r["ValidFrom"],
                    "valid_to": r["ValidTo"],
                    "hour": h,
                    "price_dkk_kwh": float(price),
                }
            )
    if not rows:
        return pl.DataFrame(schema=SCHEMA)
    # valid_to is null for open-ended periods; give both columns a type up front
    # so a batch where every period is open still parses.
    df = pl.DataFrame(
        rows, schema_overrides={"valid_from": pl.String, "valid_to": pl.String}
    ).with_columns(
        pl.col("valid_from").str.to_datetime("%Y-%m-%dT%H:%M:%S"),
        pl.col("valid_to").str.to_datetime("%Y-%m-%dT%H:%M:%S"),
    )
    return df.cast(SCHEMA).sort("owner", "code", "valid_from", "hour")


def validate(df: pl.DataFrame) -> None:
    missing = {*RADIUS_CODES, *ENERGINET_CODES} - set(df["code"].unique().to_list())
    if missing:
        raise ValueError(f"no tariff periods found for {sorted(missing)}")
    dupes = df.group_by("code", "valid_from", "hour").len().filter(pl.col("len") > 1)
    if not dupes.is_empty():
        raise ValueError(f"{dupes.height} duplicate (code, valid_from, hour) rows")
    bad = df.filter(~pl.col("price_dkk_kwh").is_between(PRICE_MIN, PRICE_MAX))
    if not bad.is_empty():
        raise ValueError(f"{bad.height} tariff prices outside sanity bounds")
    backwards = df.filter(
        pl.col("valid_to").is_not_null() & (pl.col("valid_to") <= pl.col("valid_from"))
    )
    if not backwards.is_empty():
        raise ValueError(f"{backwards.height} rows end before they start")


def run(out: Path, client: httpx.Client | None = None) -> list[Path]:
    records = fetch(client)
    df = normalise(records)
    validate(df)
    raw = out / "raw" / "tariffs" / "DatahubPricelist.json.gz"
    curated = out / "curated" / "tariffs" / "tariffs.parquet"
    storage.write_json_gz(raw, records)
    storage.write_parquet(curated, df)
    log.info("%d periods, %d rows", len(records), df.height)
    return [raw, curated]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--out", type=Path, default=Path("data/staging"), help="local output folder")
    p.add_argument("--upload", action="store_true", help="push to HF_PUBLIC_REPO using HF_TOKEN")
    args = p.parse_args()
    if not args.upload:
        run(args.out)
        return
    repo, token = storage.required_env("HF_PUBLIC_REPO"), storage.required_env("HF_TOKEN")
    with tempfile.TemporaryDirectory() as tmp:
        files = run(Path(tmp))
        storage.upload(Path(tmp), repo, token, f"tariffs ({len(files)} files)")


if __name__ == "__main__":
    main()
