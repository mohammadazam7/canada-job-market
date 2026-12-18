from pathlib import Path

import duckdb

from jobmarket.checks import CHECKS, PROVINCES, failing_rows, run_checks
from jobmarket.ingest import load

FIXTURE = Path(__file__).parent / "fixtures" / "postings_sample.csv"


def loaded() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    load(con, FIXTURE, "2026-11", column_map={})
    return con


def test_clean_fixture_passes_every_check() -> None:
    assert run_checks(loaded()) == dict.fromkeys(CHECKS, 0)


def test_each_rule_catches_its_problem() -> None:
    con = loaded()
    con.execute(
        "insert into postings values"
        " ('2026-13', 'x', null, null, null, 'Nowhere', 'zz', 30, 20, 1, 1, 0, null, null),"
        " ('2026-11', 'y', null, null, null, 'Toronto', 'on ', -5, 10, 1, 1, 2, null, null)"
    )
    result = run_checks(con)
    assert result == {
        "no_negative_wages": 1,
        "wage_range_in_order": 1,
        "known_province": 1,  # 'on ' is trimmed and upper-cased, so only 'zz' fails
        "month_format": 1,
        "positive_vacancies": 1,
        "unique_posting_id": 0,
    }
    assert failing_rows(con, "known_province")[0][6] == "ZZ"


def test_thirteen_provinces_and_territories() -> None:
    assert len(PROVINCES) == 13
