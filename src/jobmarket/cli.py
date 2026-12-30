"""Command line: load one month's Job Bank file into a DuckDB file and build the marts.

    jobmarket load job_bank_2026_11.csv --month 2026-11 --db jobmarket.duckdb

Loading a month that is already in the database replaces it, so a corrected file
can be loaded again without doubling the postings. The quality checks run after
every load and are printed; with --strict a failing check exits with status 1.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import duckdb

from jobmarket.checks import run_checks
from jobmarket.dashboard import write
from jobmarket.forecast import backtest, next_quarter
from jobmarket.ingest import load
from jobmarket.marts import build_marts
from jobmarket.statcan import StatCanFormatError, load_table, postings_vs_vacancies

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _month(value: str) -> str:
    if not MONTH.match(value):
        raise argparse.ArgumentTypeError(f"expected YYYY-MM, got {value!r}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobmarket", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("load", help="load a month's postings file and rebuild the marts")
    p.add_argument("file", type=Path, help="the Job Bank file (tab separated, UTF-16)")
    p.add_argument("--month", type=_month, required=True, help="the month it covers, YYYY-MM")
    p.add_argument("--db", type=Path, default=Path("jobmarket.duckdb"))
    p.add_argument("--strict", action="store_true", help="exit 1 if any quality check fails")
    v = sub.add_parser(
        "vacancies",
        help="load a Job Vacancy and Wage Survey table and compare it with the postings",
    )
    v.add_argument("file", type=Path, help="the table's CSV from Statistics Canada")
    v.add_argument("--table", required=True, help="the table ID, e.g. 14100356")
    v.add_argument("--db", type=Path, default=Path("jobmarket.duckdb"))
    f = sub.add_parser("forecast", help="forecast next quarter's vacancies from the loaded months")
    f.add_argument("--db", type=Path, default=Path("jobmarket.duckdb"))
    d = sub.add_parser("dashboard", help="write a static HTML page of the latest month")
    d.add_argument("--db", type=Path, default=Path("jobmarket.duckdb"))
    d.add_argument("--out", type=Path, default=Path("site"), help="folder for index.html")
    return parser


def _replace_month(con: duckdb.DuckDBPyConnection, month: str) -> bool:
    tables = {
        r[0] for r in con.execute("select table_name from information_schema.tables").fetchall()
    }
    if "load_log" not in tables:
        return False
    row = con.execute("select count(*) from load_log where month = ?", [month]).fetchone()
    if not row or not row[0]:
        return False
    con.execute("delete from postings where month = ?", [month])
    con.execute("delete from load_log where month = ?", [month])
    return True


def _vacancies(args: argparse.Namespace) -> int:
    con = duckdb.connect(str(args.db))
    try:
        tables = {
            r[0] for r in con.execute("select table_name from information_schema.tables").fetchall()
        }
        if "postings" not in tables:
            print(
                f"jobmarket: {args.db} has no postings yet; run jobmarket load first",
                file=sys.stderr,
            )
            return 2
        if "statcan_values" in tables:
            # Loading the same table again replaces it rather than adding a second copy.
            con.execute("delete from statcan_values where table_id = ?", [args.table])
        try:
            counts = load_table(con, args.file, args.table)
        except StatCanFormatError as err:
            print(f"jobmarket: {err}", file=sys.stderr)
            return 2
        rows = postings_vs_vacancies(con, args.table)
    finally:
        con.close()
    print(
        f"loaded table {args.table}: {counts['observations']:,} observations,"
        f" {counts['skipped']:,} without a value"
    )
    print(f"{'quarter':<8} {'prov':<4} {'job bank':>9} {'survey':>9} {'per 100':>8}  group")
    for quarter, prov, group, jobbank, survey, per_100 in rows:
        survey_text = "-" if survey is None else f"{survey:,.0f}"
        per_text = "-" if per_100 is None else f"{per_100:.1f}"
        print(f"{quarter:<8} {prov:<4} {jobbank:>9,} {survey_text:>9} {per_text:>8}  {group}")
    return 0


def _forecast(args: argparse.Namespace) -> int:
    if not args.db.is_file():
        print(f"jobmarket: no such database: {args.db}; run jobmarket load first", file=sys.stderr)
        return 2
    con = duckdb.connect(str(args.db), read_only=True)
    try:
        rows = next_quarter(con)
        score = backtest(con)
    except duckdb.CatalogException:
        print(
            f"jobmarket: {args.db} has no postings yet; run jobmarket load first", file=sys.stderr
        )
        return 2
    finally:
        con.close()
    if not rows:
        print("no postings to forecast from")
        return 0
    print(f"forecast for the quarter starting {rows[0].quarter}")
    print(f"{'prov':<4} {'vacancies':>10}  {'rule':<10}  group")
    for r in rows:
        print(f"{r.province:<4} {r.vacancies:>10,.0f}  {r.method:<10}  {r.broad_category}")
    if score["mape"] is None:
        print("backtest: not enough history to score the rule yet")
    else:
        print(
            f"backtest: mean absolute error {score['mape']}% over {score['scored']} past quarters"
        )
    return 0


def _dashboard(args: argparse.Namespace) -> int:
    if not args.db.is_file():
        print(f"jobmarket: no such database: {args.db}; run jobmarket load first", file=sys.stderr)
        return 2
    con = duckdb.connect(str(args.db), read_only=True)
    try:
        page = write(con, args.out)
    except (duckdb.CatalogException, ValueError):
        print(f"jobmarket: {args.db} has no marts yet; run jobmarket load first", file=sys.stderr)
        return 2
    finally:
        con.close()
    print(f"wrote {page}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "forecast":
        return _forecast(args)
    if args.command == "dashboard":
        return _dashboard(args)
    if not args.file.is_file():
        print(f"jobmarket: no such file: {args.file}", file=sys.stderr)
        return 2
    if args.command == "vacancies":
        return _vacancies(args)
    con = duckdb.connect(str(args.db))
    try:
        replaced = _replace_month(con, args.month)
        try:
            rows = load(con, args.file, args.month)
        except ValueError as err:
            print(f"jobmarket: {err}", file=sys.stderr)
            return 2
        marts = build_marts(con)
        checks = run_checks(con)
    finally:
        con.close()
    verb = "replaced" if replaced else "loaded"
    print(f"{verb} {args.month}: {rows:,} postings from {args.file.name} into {args.db}")
    print(f"built {', '.join(marts)}")
    failing = {k: v for k, v in checks.items() if v}
    for name, count in checks.items():
        print(f"  {'FAIL' if count else 'ok  '} {name}" + (f" ({count} rows)" if count else ""))
    return 1 if args.strict and failing else 0


if __name__ == "__main__":
    raise SystemExit(main())
