"""Load monthly Job Bank posting files into DuckDB.

The column names of the published files are not documented on the dataset
page, so the loader takes an explicit map from our canonical names to the
file's headers and fails with the real header when a mapped column is
missing. JOB_BANK_COLUMNS holds the map for the published files, read from the
November 2026 English file.

The published ".csv" files are in fact tab-separated and UTF-16 encoded with
a byte order mark; read_options sniffs both, so plain UTF-8 comma files (the
test fixtures) load the same way.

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

# Read when the file has them, NULL otherwise (the older fixtures do not).
OPTIONAL = ("posting_id", "hours_period")

PROVINCE_CODES = {
    "alberta": "AB",
    "british columbia": "BC",
    "manitoba": "MB",
    "new brunswick": "NB",
    "newfoundland and labrador": "NL",
    "nova scotia": "NS",
    "northwest territories": "NT",
    "nunavut": "NU",
    "ontario": "ON",
    "prince edward island": "PE",
    "quebec": "QC",
    "québec": "QC",
    "saskatchewan": "SK",
    "yukon": "YT",
    "colombie-britannique": "BC",
    "nouveau-brunswick": "NB",
    "terre-neuve-et-labrador": "NL",
    "nouvelle-écosse": "NS",
    "territoires du nord-ouest": "NT",
    "île-du-prince-édouard": "PE",
}


def province_code(value: str | None) -> str | None:
    """Two-letter code from a code or an English or French name; unknown text is kept."""
    if value is None or value.strip() in ("", "NA"):
        return None
    text = value.strip()
    return PROVINCE_CODES.get(text.lower(), text.upper() if len(text) == 2 else text)


# Canonical name -> header in the published Job Bank files (checked against the
# November 2026 English file, 65 columns).
JOB_BANK_COLUMNS: dict[str, str] = {
    "job_title": "Job Title",
    "noc_code": "NOC21 Code",
    "city": "City",
    "province": "Province/Territory",
    "wage_low": "Salary Minimum",
    "wage_high": "Salary Maximum",
    "pay_period": "Salary Per",
    "hours_per_week": "Hours Maximum",
    "vacancies": "Vacancy Count",
    "posted_date": "First Posting Date",
    "posting_id": "WIC Job Location Snapshot ID",
    "hours_period": "Hours Per",
}


class SchemaError(ValueError):
    pass


def read_options(path: Path) -> dict[str, str]:
    """Encoding and delimiter of a postings file, from its first bytes."""
    head = path.open("rb").read(4096)
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding, text = "utf-16", head.decode("utf-16", errors="ignore")
    else:
        encoding, text = "utf-8", head.decode("utf-8", errors="ignore")
    first = text.lstrip("\ufeff").splitlines()[0] if text else ""
    delim = "\t" if first.count("\t") > first.count(",") else ","
    return {"encoding": encoding, "delim": delim}


def _read(con: duckdb.DuckDBPyConnection, path: Path) -> duckdb.DuckDBPyRelation:
    # The SQL read_csv reads UTF-16; the Python read_csv method only takes UTF-8.
    opts = read_options(path)
    quoted = str(path).replace("'", "''")
    delim = "\\t" if opts["delim"] == "\t" else opts["delim"]
    return con.sql(
        f"select * from read_csv('{quoted}', header=true, all_varchar=true,"
        f" delim=E'{delim}', encoding='{opts['encoding']}')"
    )


def _header(path: Path) -> list[str]:
    con = duckdb.connect()
    try:
        return list(_read(con, path).columns)
    finally:
        con.close()


def check_columns(path: Path, column_map: Mapping[str, str]) -> None:
    header = _header(path)
    missing = [c for c in CANONICAL if column_map.get(c, c) not in header]
    # optional columns are skipped quietly when absent
    if missing:
        wanted = ", ".join(f"{c} (as {column_map.get(c, c)!r})" for c in missing)
        raise SchemaError(f"{path.name} lacks {wanted}; its header is: {header}")


def _date(value: str | None) -> str | None:
    """ISO date from the file's YYYY/MM/DD (or already ISO) text; None when missing."""
    if value is None or value.strip() in ("", "NA"):
        return None
    text = value.strip().replace("/", "-")
    parts = text.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"unexpected date: {value!r}")
    return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"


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
        " annual_high double, vacancies integer, posted_date varchar, posting_id varchar)"
    )
    con.execute(
        "create table if not exists load_log (month varchar, file varchar, rows integer,"
        " rejected_noc integer, missing_wage integer)"
    )
    src = duckdb.connect()
    try:
        rel = _read(src, path)
        present = set(rel.columns)
        exprs = [f'"{cmap.get(c, c)}" as {c}' for c in CANONICAL]
        exprs += [
            f'"{cmap.get(c, c)}" as {c}' if cmap.get(c, c) in present else f"null as {c}"
            for c in OPTIONAL
        ]
        raw = rel.project(", ".join(exprs)).fetchall()
    finally:
        src.close()

    rows, bad_noc, no_wage = [], 0, 0
    for r in raw:
        rec = dict(zip((*CANONICAL, *OPTIONAL), r, strict=True))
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
        period_text = (rec["hours_period"] or "").strip().lower()
        if period_text not in ("", "week", "weekly", "per week"):
            hours = None  # hours stated per day or month are not weekly hours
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
                province_code(rec["province"]),
                *wages,
                int(vac) if vac is not None else None,
                _date(rec["posted_date"]),
                rec["posting_id"],
            )
        )
    if rows:
        con.executemany(f"insert into postings values ({', '.join('?' * 14)})", rows)
    con.execute(
        "insert into load_log values (?, ?, ?, ?, ?)",
        [month, path.name, len(rows), bad_noc, no_wage],
    )
    return len(rows)
