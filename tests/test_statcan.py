"""The fixture mimics the StatCan full-table frame with invented values."""

from pathlib import Path

import duckdb
import pytest

from jobmarket.statcan import StatCanFormatError, dimensions, load_table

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
