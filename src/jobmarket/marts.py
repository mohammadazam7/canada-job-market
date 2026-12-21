"""Analysis tables built on the staging view.

Each mart is one SQL file under jobmarket/sql, run in order after the staging
view and the data checks.
"""

from __future__ import annotations

from importlib import resources

import duckdb

from jobmarket.checks import build_staging

MARTS = ("mart_postings_by_category", "mart_top_titles", "mart_category_change")


def build_marts(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Build every mart and return their names."""
    build_staging(con)
    for name in MARTS:
        con.execute(resources.files("jobmarket").joinpath(f"sql/{name}.sql").read_text())
    return list(MARTS)
