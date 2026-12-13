from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import pytest
import respx

from ingest import eds, tariffs


def _rec(
    code: str, gln: str, valid_from: str, prices: Sequence[float | None], tax: int = 0
) -> dict[str, Any]:
    r: dict[str, Any] = {
        "ChargeOwner": "Radius Elnet A/S" if gln != tariffs.ENERGINET_GLN else None,
        "GLN_Number": gln,
        "ChargeType": "D03",
        "ChargeTypeCode": code,
        "Note": code,
        "ValidFrom": valid_from,
        "ValidTo": None,
        "TaxIndicator": tax,
    }
    for h in range(24):
        r[f"Price{h + 1}"] = prices[h] if h < len(prices) else None
    return r


RADIUS_GLN = "5790000610099"
HOURLY = [0.1] * 6 + [0.17] * 11 + [0.45] * 4 + [0.17] * 3
RECORDS = [
    _rec("DT_C_01", RADIUS_GLN, "2026-04-01T00:00:00", HOURLY),
    _rec("DT_C_03", RADIUS_GLN, "2024-12-01T00:00:00", [0.26]),
    _rec("40000", tariffs.ENERGINET_GLN, "2026-01-01T00:00:00", [0.056]),
    _rec("41000", tariffs.ENERGINET_GLN, "2026-01-01T00:00:00", [0.049]),
    _rec("EA-001", tariffs.ENERGINET_GLN, "2026-01-01T00:00:00", [0.008], tax=1),
]


def test_normalise_expands_flat_and_hourly_charges() -> None:
    df = tariffs.normalise(RECORDS)
    assert df.schema == tariffs.SCHEMA
    assert df.height == 5 * 24
    radius = df.filter(pl.col("code") == "DT_C_01").sort("hour")
    assert radius["price_dkk_kwh"].to_list() == HOURLY
    tax = df.filter(pl.col("code") == "EA-001")
    assert tax["price_dkk_kwh"].unique().to_list() == [0.008]
    assert tax["is_tax"].all()
    assert tax["owner"].unique().to_list() == ["Energinet"]
    tariffs.validate(df)


def test_normalise_rejects_a_half_filled_hourly_charge() -> None:
    with pytest.raises(ValueError, match="no price for hour"):
        tariffs.normalise([_rec("DT_C_01", RADIUS_GLN, "2026-04-01T00:00:00", [0.1, 0.2])])


def test_validate_requires_every_household_charge() -> None:
    with pytest.raises(ValueError, match="EA-001"):
        tariffs.validate(tariffs.normalise(RECORDS[:-1]))


@respx.mock
def test_run_writes_raw_and_curated(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        energinet = tariffs.ENERGINET_GLN in request.url.params["filter"]
        recs = [r for r in RECORDS if (r["GLN_Number"] == tariffs.ENERGINET_GLN) == energinet]
        return httpx.Response(200, json={"records": recs})

    route = respx.get(f"{eds.BASE_URL}/DatahubPricelist").mock(side_effect=handler)
    files = tariffs.run(tmp_path)
    assert route.call_count == 2
    assert [f.relative_to(tmp_path).as_posix() for f in files] == [
        "raw/tariffs/DatahubPricelist.json.gz",
        "curated/tariffs/tariffs.parquet",
    ]
    assert pl.read_parquet(files[1]).height == 5 * 24
