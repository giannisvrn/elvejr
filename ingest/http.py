"""GET JSON with retries, for APIs other than Energi Data Service."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

log = logging.getLogger("ingest.http")

USER_AGENT = "elvejr-ingest"


class HTTPError(RuntimeError):
    pass


def get_json(
    url: str,
    params: Mapping[str, str | int | float],
    *,
    client: httpx.Client | None = None,
    max_attempts: int = 6,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Retry 429s (honouring Retry-After), 5xx and transport errors with backoff."""
    own = client is None
    c = client or httpx.Client(timeout=120, headers={"User-Agent": USER_AGENT})
    try:
        for attempt in range(1, max_attempts + 1):
            wait = min(2.0**attempt, 120.0)
            try:
                r = c.get(url, params=dict(params))
            except httpx.TransportError as e:
                log.warning("%s: %s (attempt %d)", url, e, attempt)
            else:
                if r.status_code == 200:
                    return r.json()
                if r.status_code != 429 and r.status_code < 500:
                    raise HTTPError(f"{url}: HTTP {r.status_code}: {r.text[:300]}")
                retry_after = r.headers.get("Retry-After", "")
                if r.status_code == 429 and retry_after.isdigit():
                    wait = float(retry_after) + 1
                log.warning("%s: HTTP %d, waiting %.0fs", url, r.status_code, wait)
            if attempt < max_attempts:
                sleep(wait)
        raise HTTPError(f"{url}: gave up after {max_attempts} attempts")
    finally:
        if own:
            c.close()
