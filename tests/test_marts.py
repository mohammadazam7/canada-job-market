from pathlib import Path

import duckdb
import pytest

from jobmarket.ingest import load
from jobmarket.marts import build_marts

REAL = Path(__file__).parent / "fixtures" / "jobbank_real_format.csv"


def mart() -> list[tuple[object, ...]]:
    con = duckdb.connect()
    load(con, REAL, "2026-11")
    assert build_marts(con) == [
        "mart_postings_by_category",
        "mart_top_titles",
        "mart_category_change",
    ]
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


def test_top_titles_rank_and_dedupe() -> None:
    con = duckdb.connect()
    load(con, REAL, "2026-11")
    con.execute(
        "insert into postings (month, job_title, noc_code, broad_category, teer, province,"
        " vacancies, posting_id) values"
        " ('2026-11', ' Data Analyst', '21223', 'Natural and applied sciences', 't', 'ON',"
        " 1, '2001'),"
        " ('2026-11', 'statistician', '21210', 'Natural and applied sciences', 't', 'ON',"
        " 1, '2002')"
    )
    build_marts(con)
    rows = con.execute(
        "select job_title, postings, title_rank from mart_top_titles where province = 'ON'"
        " order by title_rank"
    ).fetchall()
    assert rows == [("data analyst", 2, 1), ("statistician", 1, 2)]
    bc = con.execute("select postings from mart_top_titles where province = 'BC'").fetchall()
    assert bc == [(1,)]  # the duplicated cook posting counts once


def test_category_change_needs_the_calendar_month_before() -> None:
    con = duckdb.connect()
    load(con, REAL, "2026-09")
    load(con, REAL, "2026-11")
    load(con, REAL, "2026-12")
    con.execute(
        "insert into postings (month, job_title, noc_code, broad_category, teer, province,"
        " vacancies, posting_id) values"
        " ('2026-12', 'statistician', '21210', 'Natural and applied sciences', 't', 'ON',"
        " 1, '2002')"
    )
    build_marts(con)
    rows = con.execute(
        "select month, postings, previous_postings, change, change_pct"
        " from mart_category_change where province = 'ON' order by month"
    ).fetchall()
    assert rows == [
        ("2026-09", 1, None, None, None),
        ("2026-11", 1, None, None, None),  # October is missing, so no change
        ("2026-12", 2, 1, 1, 100.0),
    ]
