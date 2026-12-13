"""Squash the history of the Hugging Face dataset repos into one commit.

The hourly jobs rewrite the current month's files on every run, and Hugging
Face keeps every old version, so the repos grow by hundreds of megabytes a
month in history nobody reads. Squashing keeps the current files exactly as
they are and drops the old versions. It can't be undone, which is fine here:
every file can be rebuilt from the sources with a backfill.

Repos with fewer than MIN_COMMITS commits are left alone.

    python -m ingest.squash             # reports commit counts only
    python -m ingest.squash --squash    # squashes HF_PUBLIC_REPO and HF_PRICES_REPO
"""

from __future__ import annotations

import argparse
import logging

from huggingface_hub import HfApi

from ingest import storage

log = logging.getLogger("ingest.squash")

MIN_COMMITS = 50


def squash(api: HfApi, repo_id: str, *, dry_run: bool) -> bool:
    n = len(api.list_repo_commits(repo_id, repo_type="dataset"))
    if n < MIN_COMMITS:
        log.info("%s: %d commits, below %d, leaving it", repo_id, n, MIN_COMMITS)
        return False
    if dry_run:
        log.info("%s: %d commits, would squash", repo_id, n)
        return False
    api.super_squash_history(repo_id, repo_type="dataset",
                             commit_message=f"Squash history ({n} commits)")  # fmt: skip
    log.info("%s: squashed %d commits into one", repo_id, n)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--squash", action="store_true", help="without it, only report")
    args = p.parse_args()
    api = HfApi(token=storage.required_env("HF_TOKEN"))
    for env in ["HF_PUBLIC_REPO", "HF_PRICES_REPO"]:
        squash(api, storage.required_env(env), dry_run=not args.squash)


if __name__ == "__main__":
    main()
