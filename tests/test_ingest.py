"""The fixture is synthetic (invented rows with canonical headers), not Job Bank data."""

from pathlib import Path

import duckdb
import pytest

from jobmarket.ingest import CANONICAL, SchemaError, check_columns, load

FIXTURE = Path(__file__).parent / "fixtures" / "postings_sample.csv"


def test_loads_every_row_and_logs_problems() -> None:
    con = duckdb.connect()
    assert load(con, FIXTURE, "2026-11", column_map={}) == 5
    log = con.execute("select rows, rejected_noc, missing_wage from load_log").fetchone()
    assert log == (5, 1, 1)


def test_wages_are_normalised() -> None:
    con = duckdb.connect()
    load(con, FIXTURE, "2026-11", column_map={})
    analyst = con.execute(
        "select hourly_low, annual_high from postings where job_title = 'Data analyst'"
    ).fetchone()
    assert analyst == pytest.approx((32.0, 38 * 37.5 * 52))
    dba = con.execute(
        "select annual_low, annual_high from postings where noc_code = '22220'"
    ).fetchone()
    assert dba == pytest.approx((72_000, 72_000))  # no upper bound: low used for both


def test_noc_is_split() -> None:
    con = duckdb.connect()
    load(con, FIXTURE, "2026-11", column_map={})
    cats = dict(con.execute("select noc_code, broad_category from postings").fetchall())
    assert cats["63200"] == "Sales and service"
    assert cats[None] is None


def test_column_map_renames(tmp_path: Path) -> None:
    renamed = tmp_path / "renamed.csv"
    text = FIXTURE.read_text().replace("job_title", "Job Title", 1)
    renamed.write_text(text)
    con = duckdb.connect()
    assert load(con, renamed, "2026-11", column_map={"job_title": "Job Title"}) == 5


def test_missing_column_shows_the_real_header(tmp_path: Path) -> None:
    broken = tmp_path / "broken.csv"
    broken.write_text("title,noc\nx,21211\n")
    with pytest.raises(SchemaError) as err:
        check_columns(broken, {})
    assert "['title', 'noc']" in str(err.value)
    assert all(c in str(err.value) for c in ("job_title", "noc_code"))
    assert len(CANONICAL) == 10
