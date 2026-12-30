from pathlib import Path

import duckdb
import pytest

from jobmarket.cli import main
from jobmarket.dashboard import render

REAL = Path(__file__).parent / "fixtures" / "jobbank_real_format.csv"


def test_dashboard_page_from_two_months(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "jm.duckdb"
    assert main(["load", str(REAL), "--month", "2026-10", "--db", str(db)]) == 0
    assert main(["load", str(REAL), "--month", "2026-11", "--db", str(db)]) == 0
    assert main(["dashboard", "--db", str(db), "--out", str(tmp_path / "site")]) == 0
    page = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>")
    assert "<h1>Canadian job postings, 2026-11</h1>" in page
    assert "Postings by province" in page and "Forecast for the quarter starting" in page
    assert "<script" not in page and "http" not in page.split("</style>")[1].replace(
        "Open Government Licence", ""
    )  # self-contained: no scripts and no remote assets


def test_dashboard_escapes_text_and_needs_marts(tmp_path: Path) -> None:
    con = duckdb.connect()
    con.execute(
        "create table mart_postings_by_category as select '2026-11' as month, 'ON' as province,"
        " '<b>Sales</b>' as broad_category, 3 as postings, 3 as vacancies,"
        " 20.0 as median_hourly_low, 3 as postings_with_wage"
    )
    con.execute(
        "create table mart_category_change (month varchar, province varchar, broad_category"
        " varchar, postings int, previous_postings int, change int, change_pct double)"
    )
    con.execute(
        "create table mart_top_titles as select '2026-11' as month, 'ON' as province,"
        " 'x' as broad_category, 'clerk & co' as job_title, 3 as postings, 1 as title_rank"
    )
    con.execute(
        "create table postings (month varchar, province varchar, broad_category varchar,"
        " vacancies int)"
    )
    page = render(con)
    assert "&lt;b&gt;Sales&lt;/b&gt;" in page and "clerk &amp; co" in page
    assert "The month before was not loaded" in page
    assert main(["dashboard", "--db", str(tmp_path / "none.duckdb")]) == 2
