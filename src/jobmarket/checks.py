"""Data tests on the staging view, in the spirit of dbt tests.

Each check is a query that returns the rows breaking one rule; a clean load
returns none. run_checks gives the failing row count per rule, so a weekly
refresh can stop before bad data reaches the dashboard.
"""

from __future__ import annotations

from importlib import resources

import duckdb

PROVINCES = ("AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT")

CHECKS: dict[str, str] = {
    "no_negative_wages": ("select * from stg_postings where hourly_low < 0 or hourly_high < 0"),
    "wage_range_in_order": ("select * from stg_postings where hourly_low > hourly_high"),
    "known_province": (
        "select * from stg_postings where province not in ("
        + ", ".join(f"'{p}'" for p in PROVINCES)
        + ")"
    ),
    "month_format": (
        "select * from stg_postings where not regexp_full_match(month, '\\d{4}-(0[1-9]|1[0-2])')"
    ),
    "positive_vacancies": "select * from stg_postings where vacancies < 1",
    "unique_posting_id": (
        "select posting_id, count(*) as copies from stg_postings"
        " where posting_id is not null group by posting_id having count(*) > 1"
    ),
}


def build_staging(con: duckdb.DuckDBPyConnection) -> None:
    sql = resources.files("jobmarket").joinpath("sql/stg_postings.sql").read_text()
    con.execute(sql)


def run_checks(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """Failing row count for each rule; all zeros means the load is clean."""
    build_staging(con)
    out: dict[str, int] = {}
    for name, query in CHECKS.items():
        row = con.execute(f"select count(*) from ({query})").fetchone()
        out[name] = int(row[0]) if row else 0
    return out


def failing_rows(
    con: duckdb.DuckDBPyConnection, rule: str, limit: int = 20
) -> list[tuple[object, ...]]:
    build_staging(con)
    return con.execute(f"{CHECKS[rule]} limit {int(limit)}").fetchall()
