from __future__ import annotations

from unittest.mock import MagicMock

from ingest import squash


def api_with(n: int) -> MagicMock:
    api = MagicMock()
    api.list_repo_commits.return_value = [object()] * n
    return api


def test_leaves_small_repos_alone() -> None:
    api = api_with(squash.MIN_COMMITS - 1)
    assert not squash.squash(api, "u/r", dry_run=False)
    api.super_squash_history.assert_not_called()


def test_dry_run_only_reports() -> None:
    api = api_with(500)
    assert not squash.squash(api, "u/r", dry_run=True)
    api.super_squash_history.assert_not_called()


def test_squashes_big_repos() -> None:
    api = api_with(500)
    assert squash.squash(api, "u/r", dry_run=False)
    api.super_squash_history.assert_called_once_with(
        "u/r", repo_type="dataset", commit_message="Squash history (500 commits)"
    )
