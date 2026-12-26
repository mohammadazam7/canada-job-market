"""The fixture mimics the StatCan full-table frame with invented values."""

from pathlib import Path

import duckdb
import pytest

from jobmarket.statcan import (
    StatCanFormatError,
    dimensions,
    load_table,
    postings_vs_vacancies,
    vacancies_wide,
)

FIXTURE = Path(__file__).parent / "fixtures" / "statcan_sample.csv"


def test_dimensions_are_the_columns_between_dguid_and_uom() -> None:
    header = [
        "REF_DATE",
        "GEO",
        "DGUID",
        "NOC",
        "Statistics",
        "UOM",
        "UOM_ID",
        "SCALAR_FACTOR",
        "SCALAR_ID",
        "VECTOR",
        "COORDINATE",
        "VALUE",
        "STATUS",
    ]
    assert dimensions(header) == ["NOC", "Statistics"]


def test_rejects_other_files() -> None:
    with pytest.raises(StatCanFormatError):
        dimensions(["job_title", "noc_code"])


def test_load_scales_values_and_skips_suppressed() -> None:
    con = duckdb.connect()
    counts = load_table(con, FIXTURE, "14-10-0443-01")
    assert counts == {"observations": 3, "skipped": 1}
    canada = con.execute(
        "select value from statcan_values where geo = 'Canada' and dimension = 'Statistics'"
    ).fetchone()
    assert canada == (pytest.approx(512_400.0),)
    wage = con.execute(
        "select value from statcan_values where member = 'Average offered hourly wage'"
    ).fetchone()
    assert wage == (pytest.approx(42.15),)
    assert con.execute("select count(*) from statcan_values where geo = 'Yukon'").fetchone() == (0,)


def test_one_row_per_dimension() -> None:
    con = duckdb.connect()
    load_table(con, FIXTURE, "t")
    assert con.execute("select count(*) from statcan_values").fetchone() == (9,)


def test_vacancies_and_wages_side_by_side() -> None:
    con = duckdb.connect()
    load_table(con, FIXTURE, "t")
    rows = vacancies_wide(con, "t")
    assert rows == [
        ("2026-04", "Canada", "Total, all occupations", pytest.approx(512_400.0), None),
        (
            "2026-04",
            "Ontario",
            "Natural and applied sciences [2]",
            pytest.approx(12_345.0),
            pytest.approx(42.15),
        ),
    ]
    assert vacancies_wide(con, "another table") == []


def test_postings_vs_vacancies_by_quarter_province_and_group() -> None:
    con = duckdb.connect()
    load_table(con, FIXTURE, "t")
    con.execute(
        "create table postings (month varchar, province varchar, broad_category varchar,"
        " vacancies integer)"
    )
    con.execute(
        "insert into postings values"
        " ('2026-05', 'ON', 'Natural and applied sciences', 40),"
        " ('2026-06', 'ON', 'Natural and applied sciences', 21),"
        " ('2026-07', 'ON', 'Natural and applied sciences', 5),"
        " ('2026-05', 'YT', 'Natural and applied sciences', 2)"
    )
    rows = postings_vs_vacancies(con, "t")
    assert rows == [
        ("2026-04", "ON", "Natural and applied sciences", 61, 12345.0, 0.5),
        ("2026-04", "YT", "Natural and applied sciences", 2, None, None),  # suppressed
        ("2026-07", "ON", "Natural and applied sciences", 5, None, None),  # not published
    ]
    assert postings_vs_vacancies(con, "no such table") == []
