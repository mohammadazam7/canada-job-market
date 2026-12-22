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
from jobmarket.ingest import load
from jobmarket.marts import build_marts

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


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.file.is_file():
        print(f"jobmarket: no such file: {args.file}", file=sys.stderr)
        return 2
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
