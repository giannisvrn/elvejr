"""Client for Energi Data Service (api.energidataservice.dk).

The API needs no key but rate-limits hard: a few quick calls get a 429 whose
body says how many seconds to wait. We honour that, and retry network errors
and 5xx with exponential backoff. Anything else fails loudly so the workflow
run fails and GitHub sends an email.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

BASE_URL = "https://api.energidataservice.dk/dataset"
USER_AGENT = "elvejr-ingest"

log = logging.getLogger(__name__)

Record = dict[str, Any]


class EDSError(RuntimeError):
    """Energi Data Service kept failing after every retry."""


def _fmt(ts: datetime) -> str:
    if ts.tzinfo is None or ts.utcoffset() != UTC.utcoffset(None):
        raise ValueError(f"expected a UTC datetime, got {ts!r}")
    return ts.strftime("%Y-%m-%dT%H:%M")


def _rate_limit_wait(resp: httpx.Response) -> float:
    header = resp.headers.get("Retry-After", "")
    if header.isdigit():
        return float(header)
    match = re.search(r"(\d+) seconds", resp.text)
    return float(match.group(1)) if match else 60.0


def fetch(
    dataset: str,
    start: datetime,
    end: datetime,
    filter_: dict[str, list[str]] | None = None,
    *,
    client: httpx.Client | None = None,
    max_attempts: int = 8,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Record]:
    """Return every record of `dataset` with start <= time < end (UTC)."""
    params = {"start": _fmt(start), "end": _fmt(end), "timezone": "UTC", "limit": "0"}
    if filter_:
        params["filter"] = json.dumps(filter_)

    own_client = client is None
    http = client or httpx.Client(timeout=120, headers={"User-Agent": USER_AGENT})
    try:
        for attempt in range(1, max_attempts + 1):
            backoff = min(2.0**attempt, 120.0)
            try:
                resp = http.get(f"{BASE_URL}/{dataset}", params=params)
            except httpx.TransportError as exc:
                log.warning("%s: network error (%s), retry in %.0fs", dataset, exc, backoff)
                sleep(backoff)
                continue
            if resp.status_code == 429:
                wait = _rate_limit_wait(resp) + 2
                log.info("%s: rate limited, waiting %.0fs", dataset, wait)
                sleep(wait)
                continue
            if resp.status_code >= 500:
                log.warning("%s: HTTP %d, retry in %.0fs", dataset, resp.status_code, backoff)
                sleep(backoff)
                continue
            resp.raise_for_status()
            records: list[Record] = resp.json()["records"]
            return records
        raise EDSError(f"{dataset}: gave up after {max_attempts} attempts")
    finally:
        if own_client:
            http.close()
