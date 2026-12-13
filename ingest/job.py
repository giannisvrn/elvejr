"""Shared month-by-month runner and command line for the ingest jobs.

Every job rewrites whole calendar months (UTC), so runs are idempotent: the
scheduled run refreshes the current month, and a backfill is the same code
over a longer range.

Months are handled in batches. A job fetches each dataset once per batch,
because Energi Data Service rate-limits by request (on shared GitHub runners
it can ask for a five-minute wait after a single call), not by size. When
uploading, each batch is its own commit, so a long backfill that dies halfway
keeps what it already fetched.
"""

from __future__ import annotations

import argparse
import logging
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from ingest import eds, storage

log = logging.getLogger("ingest")


@dataclass(frozen=True)
class Month:
    start: datetime
    end: datetime

    @property
    def label(self) -> str:
        return self.start.strftime("%Y-%m")


def months(start: date, end: date) -> Iterator[Month]:
    """Calendar months (UTC) overlapping [start, end)."""
    cur = datetime(start.year, start.month, 1, tzinfo=UTC)
    stop = datetime(end.year, end.month, end.day, tzinfo=UTC)
    while cur < stop:
        nxt = datetime(cur.year + cur.month // 12, cur.month % 12 + 1, 1, tzinfo=UTC)
        yield Month(cur, nxt)
        cur = nxt


def batches(start: date, end: date, size: int) -> Iterator[list[Month]]:
    all_months = list(months(start, end))
    for i in range(0, len(all_months), size):
        yield all_months[i : i + size]


def by_month(records: list[eds.Record], ts_key: str) -> dict[str, list[eds.Record]]:
    """Group records by UTC month label. Expects ISO timestamps fetched with timezone=UTC."""
    out: dict[str, list[eds.Record]] = {}
    for r in records:
        out.setdefault(str(r[ts_key])[:7], []).append(r)
    return out


# Fetches a batch of consecutive months, writes their files under the given
# folder and returns the paths.
BatchJob = Callable[[list[Month], Path, httpx.Client | None], list[Path]]


def run(
    job: BatchJob,
    start: date,
    end: date,
    out: Path,
    client: httpx.Client | None = None,
    batch: int = 6,
) -> list[Path]:
    written: list[Path] = []
    for group in batches(start, end, batch):
        written += job(group, out, client)
    return written


def main(name: str, doc: str | None, repo_env: str, job: BatchJob, lookback_days: int = 2) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    today = datetime.now(UTC).date()
    p = argparse.ArgumentParser(
        description=doc, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    # Default: the month of two days ago through the day after tomorrow, so the
    # first days of a month still refresh the previous one, and anything
    # published for tomorrow is included.
    p.add_argument(
        "--start", type=date.fromisoformat, default=today - timedelta(days=lookback_days)
    )
    p.add_argument(
        "--end", type=date.fromisoformat, default=today + timedelta(days=2), help="exclusive"
    )
    p.add_argument("--out", type=Path, default=Path("data/staging"), help="local output folder")
    p.add_argument("--upload", action="store_true", help=f"push to {repo_env} using HF_TOKEN")
    p.add_argument(
        "--batch", type=int, default=6, help="months per request and per Hugging Face commit"
    )
    args = p.parse_args()
    if args.start >= args.end:
        raise SystemExit("--start must be before --end")

    if not args.upload:
        files = run(job, args.start, args.end, args.out, batch=args.batch)
        log.info("wrote %d files under %s", len(files), args.out)
        return

    repo, token = storage.required_env(repo_env), storage.required_env("HF_TOKEN")
    with httpx.Client(timeout=300, headers={"User-Agent": eds.USER_AGENT}) as client:
        for group in batches(args.start, args.end, args.batch):
            with tempfile.TemporaryDirectory() as tmp:
                files = job(group, Path(tmp), client)
                first, last = group[0].label, group[-1].label
                label = first if first == last else f"{first}..{last}"
                storage.upload(Path(tmp), repo, token, f"{name} {label} ({len(files)} files)")
