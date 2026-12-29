from pathlib import Path

import duckdb
import pytest

from jobmarket.cli import main

REAL = Path(__file__).parent / "fixtures" / "jobbank_real_format.csv"


def test_load_builds_marts_and_reloading_replaces_the_month(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "jm.duckdb"
    assert main(["load", str(REAL), "--month", "2026-11", "--db", str(db)]) == 0
    first = capsys.readouterr().out
    assert first.startswith("loaded 2026-11: ") and "mart_category_change" in first
    assert main(["load", str(REAL), "--month", "2026-11", "--db", str(db)]) == 0
    assert capsys.readouterr().out.startswith("replaced 2026-11: ")
    con = duckdb.connect(str(db))
    loaded = con.execute("select count(*) from load_log").fetchone()
    postings = con.execute("select count(*) from postings").fetchone()
    con.close()
    assert loaded == (1,)
    assert postings is not None and first.split(": ")[1].startswith(f"{postings[0]} postings")


def test_strict_fails_on_the_duplicate_posting(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "jm.duckdb"
    assert main(["load", str(REAL), "--month", "2026-11", "--db", str(db), "--strict"]) == 1
    assert "FAIL unique_posting_id" in capsys.readouterr().out


def test_bad_month_and_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["load", str(REAL), "--month", "2026-13"])
    assert main(["load", str(tmp_path / "nope.csv"), "--month", "2026-11"]) == 2
    assert "no such file" in capsys.readouterr().err


STATCAN = Path(__file__).parent / "fixtures" / "statcan_sample.csv"


def test_vacancies_compares_and_reloading_replaces_the_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "jm.duckdb"
    assert main(["vacancies", str(STATCAN), "--table", "t", "--db", str(db)]) == 2
    assert "run jobmarket load first" in capsys.readouterr().err
    assert main(["load", str(REAL), "--month", "2026-05", "--db", str(db)]) == 0
    capsys.readouterr()

    def stored() -> object:
        con = duckdb.connect(str(db))
        try:
            return con.execute("select count(*) from statcan_values").fetchone()
        finally:
            con.close()

    assert main(["vacancies", str(STATCAN), "--table", "t", "--db", str(db)]) == 0
    once = stored()
    assert main(["vacancies", str(STATCAN), "--table", "t", "--db", str(db)]) == 0
    assert stored() == once  # the second load replaced the first
    out = capsys.readouterr().out
    on = [line for line in out.splitlines() if " ON " in line]
    assert on and "12,345" in on[0] and "Natural and applied sciences" in on[0]


def test_forecast_after_two_quarters(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "jm.duckdb"
    assert main(["forecast", "--db", str(db)]) == 2
    assert "run jobmarket load first" in capsys.readouterr().err
    assert main(["load", str(REAL), "--month", "2026-05", "--db", str(db)]) == 0
    assert main(["load", str(REAL), "--month", "2026-08", "--db", str(db)]) == 0
    capsys.readouterr()
    assert main(["forecast", "--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("forecast for the quarter starting 2026-10")
    assert "last value" in out
    assert "backtest: mean absolute error 0.0% over" in out  # the same file twice
