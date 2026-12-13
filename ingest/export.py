"""Export small JSON files for the app from the dbt-built DuckDB file.

Everything here goes to the PUBLIC dataset repo (HF_PUBLIC_REPO), so it may
only read marts built from public, CC BY 4.0 data. Spot prices, and anything
derived from them such as the household price, stay private until Energinet
confirms the licence: PUBLIC_MARTS is the allowlist, and the price marts are
only ever counted in status.json, never exported.

    exports/co2_dk2.json   hourly CO2 for Copenhagen, yesterday to the last forecast hour
    exports/status.json    when each table was built, its rows and newest hour,
                           and the dbt test and freshness results

    python -m ingest.export                 # writes data/exports, local only
    python -m ingest.export --upload        # and pushes exports/ to HF_PUBLIC_REPO
    python -m ingest.export --co2-only      # just co2_dk2.json (the hourly build)
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from ingest import storage

log = logging.getLogger("ingest.export")

PUBLIC_MARTS = ["fct_co2_hourly", "fct_production_hourly", "fct_weather_hourly",
                "fct_weather_obs_hourly"]  # fmt: skip
PRIVATE_MARTS = ["fct_prices_hourly", "fct_household_price_hourly"]
CREDIT = "Source: Energinet (www.energidataservice.dk), CC BY 4.0"


def _rows(
    con: duckdb.DuckDBPyConnection, sql: str, params: list[Any] | None = None
) -> list[dict[str, Any]]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description or []]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def co2_dk2(con: duckdb.DuckDBPyConnection, now: datetime) -> dict[str, Any]:
    # From Danish midnight yesterday, so the app has today whole even if this
    # file is a few hours old when the date changes.
    since = now - timedelta(days=2)
    rows = _rows(
        con,
        """
        select
            strftime(timezone('Europe/Copenhagen', ts_utc), '%Y-%m-%dT%H') as key,
            strftime(ts_utc, '%Y-%m-%dT%H:%M:%SZ') as ts_utc,
            round(co2_g_kwh)::integer as g,
            kind = 'actual' as measured
        from fct_co2_hourly
        where price_area = 'DK2' and ts_utc >= ?
        order by fct_co2_hourly.ts_utc
        """,
        [since],
    )
    return {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "area": "DK2",
            "unit": "g CO2/kWh", "credit": CREDIT, "hours": rows}  # fmt: skip


def table_status(con: duckdb.DuckDBPyConnection, name: str) -> dict[str, Any]:
    ((n, first, last),) = con.execute(
        f"select count(*), min(ts_utc), max(ts_utc) from {name}"  # noqa: S608 - names are constants
    ).fetchall()
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return {"rows": n, "first_hour": first and first.strftime(fmt),
            "last_hour": last and last.strftime(fmt)}  # fmt: skip


def dbt_results(target: Path) -> dict[str, Any]:
    """Summarise dbt's build and freshness artifacts, if they exist."""
    out: dict[str, Any] = {}
    build = target / "build_results.json"
    if build.exists():
        results = json.loads(build.read_text())["results"]
        statuses = [r["status"] for r in results]
        out["build"] = {s: statuses.count(s) for s in sorted(set(statuses))}
        out["failed"] = [r["unique_id"] for r in results if r["status"] in ("fail", "error")]
    fresh = target / "sources.json"
    if fresh.exists():
        out["freshness"] = {
            r["unique_id"].removeprefix("source.elvejr."): r["status"]
            for r in json.loads(fresh.read_text())["results"]
        }
    return out


def status(con: duckdb.DuckDBPyConnection, now: datetime, target: Path) -> dict[str, Any]:
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tables": {m: table_status(con, m) for m in PUBLIC_MARTS + PRIVATE_MARTS},
        "dbt": dbt_results(target),
    }


def export(
    db: Path, target: Path, out: Path, now: datetime | None = None, *, co2_only: bool = False
) -> list[Path]:
    now = now or datetime.now(UTC)
    con = duckdb.connect(str(db), read_only=True)
    try:
        con.execute("SET TimeZone = 'UTC'")
        files = {"co2_dk2.json": co2_dk2(con, now)}
        if not co2_only:
            files["status.json"] = status(con, now, target)
    finally:
        con.close()
    written = []
    for name, data in files.items():
        path = out / "exports" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
        written.append(path)
    log.info("wrote %s", ", ".join(p.name for p in written))
    return written


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--db", type=Path, default=Path("data/elvejr.duckdb"))
    p.add_argument("--target", type=Path, default=Path("dbt/target"))
    p.add_argument("--out", type=Path, default=Path("data"))
    p.add_argument("--upload", action="store_true")
    p.add_argument(
        "--co2-only",
        action="store_true",
        help="only co2_dk2.json, for the hourly build that builds only the CO2 models",
    )
    args = p.parse_args()

    files = export(args.db, args.target, args.out, co2_only=args.co2_only)
    if not args.upload:
        return
    # Upload from a folder holding only the exports, never the rest of --out.
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "exports").mkdir()
        for f in files:
            shutil.copy(f, Path(tmp) / "exports" / f.name)
        storage.upload(Path(tmp), storage.required_env("HF_PUBLIC_REPO"),
                       storage.required_env("HF_TOKEN"), "exports for the app")  # fmt: skip


if __name__ == "__main__":
    main()
