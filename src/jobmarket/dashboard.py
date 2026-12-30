"""A static HTML dashboard of the latest month, built from the marts.

One self-contained page with no scripts or external assets, so it can be published
on GitHub Pages as it is and opened from a file. It shows, for the latest month
loaded: postings by province, the busiest occupation groups, the largest changes
from the month before, the most posted titles, and next quarter's forecast with its
backtest error. Every number comes from a mart or from ``forecast``; the page adds
no figures of its own.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

import duckdb

from jobmarket.forecast import backtest, next_quarter

STYLE = """
body{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:60rem;
padding:0 1rem;color:#1f2933}
h1{font-size:1.6rem;margin-bottom:.2rem}h2{font-size:1.15rem;margin-top:2rem}
p.note{color:#52606d;margin-top:0}table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:.3rem .5rem;border-bottom:1px solid #e4e7eb}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.bar{background:#2f6f73;height:.7rem;display:inline-block;vertical-align:middle}
"""


def _table(headers: list[str], rows: list[list[str]], numeric: set[int]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="n">{cell}</td>' if i in numeric else f"<td>{cell}</td>"
            for i, cell in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _bar(value: float, largest: float) -> str:
    width = 0 if largest <= 0 else round(12 * value / largest, 2)
    return f'<span class="bar" style="width:{width}rem"></span>'


def render(con: duckdb.DuckDBPyConnection) -> str:
    latest_row = con.execute("select max(month) from mart_postings_by_category").fetchone()
    month = latest_row[0] if latest_row else None
    if month is None:
        raise ValueError("the marts are empty; run jobmarket load first")
    provinces = con.execute(
        "select province, sum(postings), sum(vacancies) from mart_postings_by_category"
        " where month = ? group by province order by 2 desc",
        [month],
    ).fetchall()
    groups = con.execute(
        "select broad_category, sum(postings), median(median_hourly_low)"
        " from mart_postings_by_category where month = ? group by 1 order by 2 desc limit 10",
        [month],
    ).fetchall()
    changes = con.execute(
        "select province, broad_category, previous_postings, postings, change, change_pct"
        " from mart_category_change where month = ? and change is not null"
        " order by abs(change) desc, province, broad_category limit 10",
        [month],
    ).fetchall()
    titles = con.execute(
        "select job_title, sum(postings) from mart_top_titles where month = ?"
        " group by 1 order by 2 desc, 1 limit 10",
        [month],
    ).fetchall()
    forecast = next_quarter(con)
    score = backtest(con)

    top = max((p[1] for p in provinces), default=0)
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Canadian job postings, {escape(month)}</title><style>{STYLE}</style></head><body>",
        f"<h1>Canadian job postings, {escape(month)}</h1>",
        '<p class="note">From Job Bank open data (Open Government Licence - Canada). '
        "A posting listed twice in a month is counted once.</p>",
        "<h2>Postings by province</h2>",
        _table(
            ["Province", "Postings", "Vacancies", ""],
            [[escape(p), f"{n:,}", f"{v:,}", _bar(n, top)] for p, n, v in provinces],
            {1, 2},
        ),
        "<h2>Busiest occupation groups</h2>",
        _table(
            ["NOC broad category", "Postings", "Median offered hourly wage"],
            [[escape(g), f"{n:,}", "-" if w is None else f"${w:,.2f}"] for g, n, w in groups],
            {1, 2},
        ),
        "<h2>Largest changes from the month before</h2>",
    ]
    if changes:
        parts.append(
            _table(
                ["Province", "Group", "Before", "Now", "Change"],
                [
                    [
                        escape(p),
                        escape(g),
                        f"{b:,}",
                        f"{n:,}",
                        f"{c:+,}" + ("" if pct is None else f" ({pct:+.1f}%)"),
                    ]
                    for p, g, b, n, c, pct in changes
                ],
                {2, 3, 4},
            )
        )
    else:
        parts.append(
            '<p class="note">The month before was not loaded, so there is no change to show.</p>'
        )
    parts += [
        "<h2>Most posted job titles</h2>",
        _table(["Title", "Postings"], [[escape(t), f"{n:,}"] for t, n in titles], {1}),
    ]
    if forecast:
        error = (
            "There is not enough history yet to score the rule."
            if score["mape"] is None
            else f"On {score['scored']} past quarters the rule was off by"
            f" {score['mape']}% on average."
        )
        parts += [
            f"<h2>Forecast for the quarter starting {escape(forecast[0].quarter)}</h2>",
            f'<p class="note">{escape(error)}</p>',
            _table(
                ["Province", "Group", "Vacancies", "Rule"],
                [
                    [
                        escape(f.province),
                        escape(f.broad_category),
                        f"{f.vacancies:,.0f}",
                        escape(f.method),
                    ]
                    for f in forecast
                ],
                {2},
            ),
        ]
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def write(con: duckdb.DuckDBPyConnection, out: Path) -> Path:
    """Write ``index.html`` into the folder ``out`` and return its path."""
    out.mkdir(parents=True, exist_ok=True)
    page = out / "index.html"
    page.write_text(render(con), encoding="utf-8")
    return page
