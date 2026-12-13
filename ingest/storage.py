"""Write job output locally and push it to a Hugging Face dataset repo.

Each job writes its files into a staging folder with the same layout as the
dataset repo, then everything goes up in a single commit.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
from pathlib import Path
from typing import Any

import polars as pl
from huggingface_hub import HfApi

log = logging.getLogger(__name__)


def write_json_gz(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 keeps the bytes identical for identical data, so unchanged
    # months don't create new file versions on Hugging Face.
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode())


def write_parquet(path: Path, df: pl.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(path, compression="zstd", statistics=True)


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"environment variable {name} is not set")
    return value


def upload(folder: Path, repo_id: str, token: str, message: str) -> None:
    files = [p for p in folder.rglob("*") if p.is_file()]
    if not files:
        log.info("nothing to upload")
        return
    log.info("uploading %d files to %s", len(files), repo_id)
    HfApi(token=token).upload_folder(
        folder_path=str(folder),
        repo_id=repo_id,
        repo_type="dataset",
        commit_message=message,
    )
