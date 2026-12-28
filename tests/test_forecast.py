import duckdb
import pytest

from jobmarket.forecast import _shift, backtest, next_quarter


def postings(rows: list[tuple[str, str, str, int]]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(
        "create table postings (month varchar, province varchar, broad_category varchar,"
        " vacancies integer)"
    )
    if rows:
        con.executemany("insert into postings values (?, ?, ?, ?)", rows)
    return con


def test_quarter_arithmetic() -> None:
    assert _shift("2026-10", 1) == "2027-01"
    assert _shift("2026-01", -4) == "2025-01"
    assert _shift("2026-04", -1) == "2026-01"


def test_last_value_until_a_year_of_history() -> None:
    con = postings([("2026-04", "ON", "Sales", 10), ("2026-08", "ON", "Sales", 12)])
    [f] = next_quarter(con)
    assert (f.quarter, f.vacancies, f.method) == ("2026-10", 12.0, "last value")


def test_seasonal_with_drift() -> None:
    # Q4 is busy every year; the latest two quarters ran 10% above a year earlier.
    rows = [
        ("2025-01", "ON", "Sales", 100),
        ("2025-04", "ON", "Sales", 100),
        ("2025-07", "ON", "Sales", 100),
        ("2025-10", "ON", "Sales", 200),
        ("2026-01", "ON", "Sales", 110),
        ("2026-04", "ON", "Sales", 110),
        ("2026-07", "ON", "Sales", 110),
    ]
    [f] = next_quarter(postings(rows))
    assert (f.quarter, f.method) == ("2026-10", "seasonal")
    assert f.vacancies == pytest.approx(220.0)


def test_backtest_scores_only_quarters_with_history() -> None:
    con = postings([("2026-01", "ON", "Sales", 10), ("2026-04", "ON", "Sales", 20)])
    assert backtest(con) == {"scored": 1, "mape": 50.0}  # predicted 10, actual 20
    assert backtest(postings([])) == {"scored": 0, "mape": None}
    assert next_quarter(postings([])) == []
