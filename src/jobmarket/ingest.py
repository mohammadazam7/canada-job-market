"""Load monthly Job Bank posting files into DuckDB.

The column names of the published CSV are not documented on the dataset page,
so the loader takes an explicit map from our canonical names to the file's
headers and fails with the real header when a mapped column is missing. The
map for the published files lives in JOB_BANK_COLUMNS and is filled from the
first real file; tests use a small synthetic fixture with canonical headers.

Cells reading "NA" mean the information was not available (dataset notes).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import duckdb

from jobmarket.normalize import parse_noc, to_wage

CANONICAL = (
    "job_title",
    "noc_code",
    "city",
    "province",
    "wage_low",
    "wage_high",
    "pay_period",
    "hours_per_week",
    "vacancies",
    "posted_date",
)

# Canonical name -> header in the published Job Bank CSV. Filled from a real file.
JOB_BANK_COLUMNS: dict[str, str] = {}


class SchemaError(ValueError):
    pass


def _header(path: Path) -> list[str]:
    con = duckdb.connect()
    try:
        rel = con.read_csv(str(path), header=True, all_varchar=True)
        return list(rel.columns)
    finally:
        con.close()


def check_columns(path: Path, column_map: Mapping[str, str]) -> None:
    header = _header(path)
    missing = [c for c in CANONICAL if column_map.get(c, c) not in header]
    if missing:
        wanted = ", ".join(f"{c} (as {column_map.get(c, c)!r})" for c in missing)
        raise SchemaError(f"{path.name} lacks {wanted}; its header is: {header}")


def _num(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip().replace(",", "").replace("$", "")
    if text in ("", "NA"):
        return None
    return float(text)


def load(
    con: duckdb.DuckDBPyConnection,
    path: Path,
    month: str,
    column_map: Mapping[str, str] | None = None,
) -> int:
    """Append one month's postings to the postings table; return rows loaded.

    Rows whose NOC code does not parse are kept with noc_code NULL and counted in
    the rejected_noc column of load_log, so bad codes are visible, not dropped.
    """
    cmap = dict(column_map) if column_map is not None else (JOB_BANK_COLUMNS or {})
    check_columns(path, cmap)
    con.execute(
        "create table if not exists postings (month varchar, job_title varchar,"
        " noc_code varchar, broad_category varchar, teer varchar, city varchar,"
        " province varchar, hourly_low double, hourly_high double, annual_low double,"
        " annual_high double, vacancies integer, posted_date varchar)"
    )
    con.execute(
        "create table if not exists load_log (month varchar, file varchar, rows integer,"
        " rejected_noc integer, missing_wage integer)"
    )
    src = duckdb.connect()
    try:
        cols = ", ".join(f'"{cmap.get(c, c)}" as {c}' for c in CANONICAL)
        raw = src.execute(
            f"select {cols} from read_csv(?, header=true, all_varchar=true)", [str(path)]
        ).fetchall()
    finally:
        src.close()

    rows, bad_noc, no_wage = [], 0, 0
    for r in raw:
        rec = dict(zip(CANONICAL, r, strict=True))
        code: str | None
        broad: str | None
        teer: str | None
        try:
            noc = parse_noc(rec["noc_code"] or "")
            code, broad, teer = noc.code, noc.broad_category, noc.teer
        except ValueError:
            bad_noc += 1
            code = broad = teer = None
        low, high = _num(rec["wage_low"]), _num(rec["wage_high"])
        hours = _num(rec["hours_per_week"])
        wages: list[float | None] = [None, None, None, None]
        if low is not None and rec["pay_period"] and rec["pay_period"] != "NA":
            lo = to_wage(low, rec["pay_period"], hours)
            hi = to_wage(high if high is not None else low, rec["pay_period"], hours)
            wages = [lo.hourly, hi.hourly, lo.annual, hi.annual]
        else:
            no_wage += 1
        vac = _num(rec["vacancies"])
        rows.append(
            (
                month,
                rec["job_title"],
                code,
                broad,
                teer,
                rec["city"],
                rec["province"],
                *wages,
                int(vac) if vac is not None else None,
                rec["posted_date"],
            )
        )
    if rows:
        con.executemany(f"insert into postings values ({', '.join('?' * 13)})", rows)
    con.execute(
        "insert into load_log values (?, ?, ?, ?, ?)",
        [month, path.name, len(rows), bad_noc, no_wage],
    )
    return len(rows)
