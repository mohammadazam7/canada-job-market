"""A next-quarter forecast of Job Bank vacancies by province and NOC broad category.

Job Bank has only a few years of history and postings move with the seasons, so the
forecast is deliberately simple and easy to check:

* with the same quarter of last year on file, the forecast is that quarter scaled by
  the year-over-year change of the two most recent quarters that have a year-ago value
  (a seasonal naive forecast with drift);
* otherwise it is the latest quarter carried forward.

Each row says which rule produced it, so a reader knows how much to trust it.
``backtest`` replays the rule on every quarter that had enough history and reports
the mean absolute percentage error, the figure the dashboard will show next to it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import duckdb


@dataclass(frozen=True)
class Forecast:
    quarter: str
    province: str
    broad_category: str
    vacancies: float
    method: str  # "seasonal" or "last value"


def _quarterly(con: duckdb.DuckDBPyConnection) -> dict[tuple[str, str], dict[str, float]]:
    rows = con.execute(
        """
        select province, broad_category,
               strftime(date_trunc('quarter', strptime(month || '-01', '%Y-%m-%d')), '%Y-%m'),
               sum(vacancies)
        from postings
        where province is not null and broad_category is not null and vacancies is not null
        group by all
        """
    ).fetchall()
    series: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for province, group, quarter, total in rows:
        series[(province, group)][quarter] = float(total)
    return series


def _shift(quarter: str, quarters: int) -> str:
    year, month = int(quarter[:4]), int(quarter[5:7])
    index = year * 4 + (month - 1) // 3 + quarters
    return f"{index // 4:04d}-{(index % 4) * 3 + 1:02d}"


def _predict(history: dict[str, float], target: str) -> tuple[float, str] | None:
    """Forecast ``target`` from quarters strictly before it."""
    past = sorted(q for q in history if q < target)
    if not past:
        return None
    year_ago = _shift(target, -4)
    if year_ago in history:
        ratios = [
            history[q] / history[_shift(q, -4)]
            for q in reversed(past)
            if history.get(_shift(q, -4))
        ][:2]
        drift = sum(ratios) / len(ratios) if ratios else 1.0
        return history[year_ago] * drift, "seasonal"
    return history[past[-1]], "last value"


def next_quarter(con: duckdb.DuckDBPyConnection) -> list[Forecast]:
    """One forecast per province and group for the quarter after the latest loaded."""
    series = _quarterly(con)
    latest = max((q for s in series.values() for q in s), default=None)
    if latest is None:
        return []
    target = _shift(latest, 1)
    out = []
    for (province, group), history in sorted(series.items()):
        predicted = _predict(history, target)
        if predicted is not None:
            value, method = predicted
            out.append(Forecast(target, province, group, round(value, 1), method))
    return out


def backtest(con: duckdb.DuckDBPyConnection) -> dict[str, float | int | None]:
    """Replay the rule on every known quarter that had earlier history.

    Returns the number of forecasts scored and their mean absolute percentage error
    (None when nothing could be scored). Quarters with zero vacancies are skipped,
    since a percentage error is undefined there.
    """
    errors = []
    for history in _quarterly(con).values():
        for quarter, actual in history.items():
            predicted = _predict(history, quarter)
            if predicted is None or actual == 0:
                continue
            errors.append(abs(predicted[0] - actual) / actual)
    if not errors:
        return {"scored": 0, "mape": None}
    return {"scored": len(errors), "mape": round(100 * sum(errors) / len(errors), 1)}
