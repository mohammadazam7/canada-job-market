"""Load Statistics Canada full-table CSV downloads (Job Vacancy and Wage Survey).

Every StatCan full-table CSV has the same frame: REF_DATE and GEO first, then
DGUID, then one column per dimension of that table, then UOM, UOM_ID,
SCALAR_FACTOR, SCALAR_ID, VECTOR, COORDINATE, VALUE, STATUS, SYMBOL,
TERMINATED and DECIMALS. The dimension columns differ by table, so they are
read as whatever lies between DGUID and UOM rather than named in advance.

Each value is stored once per dimension, with its VECTOR (the series ID), so the
members of one observation can be put back side by side: ``vacancies_wide``
does that for the Job Vacancy and Wage Survey tables.

VALUE is scaled by SCALAR_FACTOR ("units", "thousands", ...) so every row is
in plain units. Rows whose STATUS is "x" (suppressed) or ".." (not available)
have no value and are counted, not loaded as zero.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb

from jobmarket.ingest import province_code

SCALES = {"units": 1, "tens": 10, "hundreds": 100, "thousands": 1_000, "millions": 1_000_000}
NO_VALUE = {"x", "..", "F"}
TRAILER = ["UOM", "UOM_ID", "SCALAR_FACTOR", "SCALAR_ID", "VECTOR", "COORDINATE", "VALUE"]


class StatCanFormatError(ValueError):
    pass


def dimensions(header: list[str]) -> list[str]:
    if header[:3] != ["REF_DATE", "GEO", "DGUID"] or "UOM" not in header:
        raise StatCanFormatError(f"not a StatCan full-table CSV; header starts {header[:4]}")
    if any(col not in header for col in TRAILER):
        raise StatCanFormatError(
            f"missing StatCan columns: {[c for c in TRAILER if c not in header]}"
        )
    return header[3 : header.index("UOM")]


def load_table(con: duckdb.DuckDBPyConnection, path: Path, table_id: str) -> dict[str, int]:
    """Load one table into statcan_values (long form); return loaded and skipped counts."""
    src = duckdb.connect()
    try:
        rel = src.read_csv(str(path), header=True, all_varchar=True)
        header = list(rel.columns)
        dims = dimensions(header)
        cols = ", ".join(
            f'"{c}"'
            for c in ["REF_DATE", "GEO", *dims, "UOM", "SCALAR_FACTOR", "VECTOR", "VALUE", "STATUS"]
        )
        raw = src.execute(f"select {cols} from rel").fetchall()
    finally:
        src.close()
    con.execute(
        "create table if not exists statcan_values (table_id varchar, ref_date varchar,"
        " geo varchar, dimension varchar, member varchar, uom varchar, vector varchar,"
        " value double)"
    )
    rows, skipped = [], 0
    for r in raw:
        ref, geo, *dim_vals, uom, scale, vector, value, status = r
        if value in (None, "") or (status or "").strip() in NO_VALUE:
            skipped += 1
            continue
        factor = SCALES.get((scale or "units").strip().lower())
        if factor is None:
            raise StatCanFormatError(f"unknown SCALAR_FACTOR {scale!r}")
        scaled = float(value) * factor
        # One row per dimension keeps the table generic; marts pivot what they need.
        for dim, member in zip(dims, dim_vals, strict=True):
            rows.append((table_id, ref, geo, dim, member, uom, vector, scaled))
    if rows:
        con.executemany("insert into statcan_values values (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return {"observations": len(raw) - skipped, "skipped": skipped}


def vacancies_wide(con: duckdb.DuckDBPyConnection, table_id: str) -> list[tuple[object, ...]]:
    """One row per month, region and occupation group of a vacancy table: the number
    of vacancies and the average offered hourly wage side by side (None when the
    table has no value for one of them). Only "all types of work" rows are used."""
    return con.execute(
        """
        with obs as (
            select vector, ref_date, geo,
                   max(case when dimension like 'National Occupational Classification%'
                       then member end) as occupation,
                   max(case when dimension = 'Job vacancy characteristics'
                       then member end) as characteristic,
                   max(case when dimension = 'Statistics' then member end) as statistic,
                   max(value) as value
            from statcan_values
            where table_id = ?
            group by vector, ref_date, geo
        )
        select ref_date, geo, occupation,
               max(case when statistic = 'Job vacancies' then value end) as vacancies,
               max(case when statistic = 'Average offered hourly wage' then value end)
                   as hourly_wage
        from obs
        where characteristic = 'Type of work, all types'
        group by ref_date, geo, occupation
        order by ref_date, geo, occupation
        """,
        [table_id],
    ).fetchall()


def postings_vs_vacancies(
    con: duckdb.DuckDBPyConnection, table_id: str
) -> list[tuple[object, ...]]:
    """Job Bank postings next to the survey's vacancies, by quarter, province and NOC
    broad category.

    The Job Vacancy and Wage Survey is quarterly and dated by the quarter's first
    month, so each posting month is counted in the quarter that contains it. Survey
    regions are matched to the postings' province codes and occupation groups by name,
    with the "[n]" code StatCan appends removed. ``jobbank_vacancies`` sums the vacancy
    count of each posting; ``per_100`` is how many of them Job Bank listed for every 100
    vacancies the survey estimated. It shows how much of the market Job Bank sees, and
    is None where the survey has no figure for that group.
    """
    vac = vacancies_wide(con, table_id)
    if not vac:
        return []
    con.execute(
        "create or replace temp table _vac (quarter varchar, province varchar,"
        " broad_category varchar, vacancies double)"
    )
    rows = []
    for ref_date, geo, occupation, vacancies, _wage in vac:
        code = province_code(str(geo))
        if code is None or len(code) != 2 or occupation is None:
            continue
        group = re.sub(r"\s*\[\d+\]$", "", str(occupation))
        rows.append((str(ref_date), code, group, vacancies))
    if rows:
        con.executemany("insert into _vac values (?, ?, ?, ?)", rows)
    return con.execute(
        """
        with p as (
            select strftime(date_trunc('quarter', strptime(month || '-01', '%Y-%m-%d')),
                            '%Y-%m') as quarter,
                   province, broad_category, sum(vacancies) as jobbank_vacancies
            from postings
            where province is not null and broad_category is not null
            group by all
        )
        select p.quarter, p.province, p.broad_category, p.jobbank_vacancies, v.vacancies,
               case when v.vacancies > 0
                    then round(100.0 * p.jobbank_vacancies / v.vacancies, 1) end as per_100
        from p
        left join _vac v using (quarter, province, broad_category)
        order by p.quarter, p.province, p.broad_category
        """
    ).fetchall()
