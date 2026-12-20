from pathlib import Path

import duckdb
import pytest

from jobmarket.ingest import load
from jobmarket.marts import build_marts

REAL = Path(__file__).parent / "fixtures" / "jobbank_real_format.csv"


def mart() -> list[tuple[object, ...]]:
    con = duckdb.connect()
    load(con, REAL, "2026-11")
    assert build_marts(con) == ["mart_postings_by_category"]
    return con.execute("select * from mart_postings_by_category").fetchall()


def test_one_row_per_month_province_and_category() -> None:
    rows = {(r[1], r[2]): r for r in mart()}
    assert set(rows) == {
        ("AB", "Sales and service"),
        ("BC", "Sales and service"),
        ("ON", "Natural and applied sciences"),
        ("QC", "Sales and service"),
    }


def test_duplicate_posting_is_counted_once() -> None:
    bc = next(r for r in mart() if r[1] == "BC")
    assert bc[3] == 1 and bc[4] == 1  # posting 1003 appears twice in the file
    assert bc[5] == pytest.approx(18.5)


def test_wage_median_and_coverage() -> None:
    ab = next(r for r in mart() if r[1] == "AB")
    assert ab[4] == 2  # two vacancies on one posting
    assert ab[5] == pytest.approx(40000 / (37.5 * 52), abs=0.01)
    assert ab[6] == 1
