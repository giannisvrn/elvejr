from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from ingest import export

NOW = datetime(2026, 12, 13, 20, 5, tzinfo=UTC)
SECRET_PRICE = 987654.321  # must never reach a public file


def make_db(path: Path) -> None:
    con = duckdb.connect(str(path))
    con.execute("SET TimeZone = 'UTC'")
    con.execute(
        """
        create table fct_co2_hourly as
        select * from (values
            (timestamptz '2026-12-10 12:00:00+00', 'DK2', 50.0, 'actual'),
            (timestamptz '2026-12-13 22:00:00+00', 'DK2', 101.4, 'actual'),
            (timestamptz '2026-12-13 23:00:00+00', 'DK2', 99.6, 'forecast'),
            (timestamptz '2026-12-13 23:00:00+00', 'DK1', 300.0, 'forecast')
        ) t(ts_utc, price_area, co2_g_kwh, kind)
        """
    )
    for name in ["fct_production_hourly", "fct_weather_hourly", "fct_weather_obs_hourly"]:
        con.execute(f"create table {name} as select timestamptz '2026-12-13 19:00:00+00' as ts_utc")
    for name in export.PRIVATE_MARTS:
        con.execute(
            f"create table {name} as select timestamptz '2026-12-14 22:00:00+00' as ts_utc, "
            f"{SECRET_PRICE} as price"
        )
    con.close()


def test_exports_co2_in_danish_hours(tmp_path: Path) -> None:
    make_db(tmp_path / "db.duckdb")
    export.export(tmp_path / "db.duckdb", tmp_path / "target", tmp_path, now=NOW)
    co2 = json.loads((tmp_path / "exports/co2_dk2.json").read_text())
    assert co2["hours"] == [
        {"key": "2026-12-13T23", "ts_utc": "2026-12-13T22:00:00Z", "g": 101, "measured": True},
        {"key": "2026-12-14T00", "ts_utc": "2026-12-13T23:00:00Z", "g": 100, "measured": False},
    ]


def test_private_prices_never_reach_public_files(tmp_path: Path) -> None:
    make_db(tmp_path / "db.duckdb")
    files = export.export(tmp_path / "db.duckdb", tmp_path / "target", tmp_path, now=NOW)
    for f in files:
        assert str(SECRET_PRICE) not in f.read_text()
        assert "987654" not in f.read_text()
    status = json.loads((tmp_path / "exports/status.json").read_text())
    assert status["tables"]["fct_household_price_hourly"] == {
        "rows": 1, "first_hour": "2026-12-14T22:00:00Z", "last_hour": "2026-12-14T22:00:00Z"
    }  # fmt: skip
    assert not set(export.PUBLIC_MARTS) & set(export.PRIVATE_MARTS)


def test_status_summarises_dbt_results(tmp_path: Path) -> None:
    make_db(tmp_path / "db.duckdb")
    target = tmp_path / "target"
    target.mkdir()
    (target / "build_results.json").write_text(json.dumps({"results": [
        {"unique_id": "model.elvejr.a", "status": "success"},
        {"unique_id": "test.elvejr.b", "status": "pass"},
        {"unique_id": "test.elvejr.c", "status": "fail"},
    ]}))  # fmt: skip
    (target / "sources.json").write_text(json.dumps({"results": [
        {"unique_id": "source.elvejr.public.co2", "status": "warn"},
    ]}))  # fmt: skip
    export.export(tmp_path / "db.duckdb", target, tmp_path, now=NOW)
    status = json.loads((tmp_path / "exports/status.json").read_text())
    assert status["dbt"] == {
        "build": {"fail": 1, "pass": 1, "success": 1},
        "failed": ["test.elvejr.c"],
        "freshness": {"public.co2": "warn"},
    }


def test_co2_only_needs_only_the_co2_table(tmp_path: Path) -> None:
    con = duckdb.connect(str(tmp_path / "db.duckdb"))
    con.execute(
        "create table fct_co2_hourly as select timestamptz '2026-12-13 22:00:00+00' as ts_utc, "
        "'DK2' as price_area, 80.0 as co2_g_kwh, 'actual' as kind"
    )
    con.close()
    files = export.export(tmp_path / "db.duckdb", tmp_path / "target", tmp_path, now=NOW,
                          co2_only=True)  # fmt: skip
    assert [f.name for f in files] == ["co2_dk2.json"]
