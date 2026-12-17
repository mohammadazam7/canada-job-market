"""Load Statistics Canada full-table CSV downloads (Job Vacancy and Wage Survey).

Every StatCan full-table CSV has the same frame: REF_DATE and GEO first, then
DGUID, then one column per dimension of that table, then UOM, UOM_ID,
SCALAR_FACTOR, SCALAR_ID, VECTOR, COORDINATE, VALUE, STATUS, SYMBOL,
TERMINATED and DECIMALS. The dimension columns differ by table, so they are
read as whatever lies between DGUID and UOM rather than named in advance.

VALUE is scaled by SCALAR_FACTOR ("units", "thousands", ...) so every row is
in plain units. Rows whose STATUS is "x" (suppressed) or ".." (not available)
have no value and are counted, not loaded as zero.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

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
            f'"{c}"' for c in ["REF_DATE", "GEO", *dims, "UOM", "SCALAR_FACTOR", "VALUE", "STATUS"]
        )
        raw = src.execute(f"select {cols} from rel").fetchall()
    finally:
        src.close()
    con.execute(
        "create table if not exists statcan_values (table_id varchar, ref_date varchar,"
        " geo varchar, dimension varchar, member varchar, uom varchar, value double)"
    )
    rows, skipped = [], 0
    for r in raw:
        ref, geo, *dim_vals, uom, scale, value, status = r
        if value in (None, "") or (status or "").strip() in NO_VALUE:
            skipped += 1
            continue
        factor = SCALES.get((scale or "units").strip().lower())
        if factor is None:
            raise StatCanFormatError(f"unknown SCALAR_FACTOR {scale!r}")
        scaled = float(value) * factor
        # One row per dimension keeps the table generic; marts pivot what they need.
        for dim, member in zip(dims, dim_vals, strict=True):
            rows.append((table_id, ref, geo, dim, member, uom, scaled))
    if rows:
        con.executemany("insert into statcan_values values (?, ?, ?, ?, ?, ?, ?)", rows)
    return {"observations": len(raw) - skipped, "skipped": skipped}
