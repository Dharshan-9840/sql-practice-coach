"""Shared pytest fixtures.

Why session scope: every test needs the practice database, and rebuilding the
same rows dozens of times teaches nothing and only slows the suite down.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.db_setup import build_database


@pytest.fixture(scope="session")
def db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A throwaway database, so tests never touch my real data/college.db."""
    folder = tmp_path_factory.mktemp("practice_db")
    return build_database(folder / "test_college.db")
