"""Make postings comparable: one wage unit and the NOC 2021 structure.

Job Bank postings state a wage per hour, week, month or year. To compare them
every wage is turned into an hourly and an annual figure, assuming a stated
number of hours per week (37.5 unless the posting says otherwise) and 52
weeks a year. The assumption is a parameter, not hidden in the numbers.

NOC 2021 codes have five digits: the first is the broad occupational
category and the second the TEER (training, education, experience and
responsibilities) level.
"""

from __future__ import annotations

from dataclasses import dataclass

WEEKS_PER_YEAR = 52
DEFAULT_HOURS_PER_WEEK = 37.5

BROAD_CATEGORIES = {
    "0": "Legislative and senior management",
    "1": "Business, finance and administration",
    "2": "Natural and applied sciences",
    "3": "Health",
    "4": "Education, law and social, community and government services",
    "5": "Art, culture, recreation and sport",
    "6": "Sales and service",
    "7": "Trades, transport and equipment operators",
    "8": "Natural resources, agriculture and related production",
    "9": "Manufacturing and utilities",
}

TEER = {
    "0": "Management",
    "1": "University degree usually required",
    "2": "College diploma or apprenticeship of two years or more",
    "3": "College diploma or apprenticeship under two years",
    "4": "High school diploma",
    "5": "Short work demonstration or on-the-job training",
}

_PERIOD_ALIASES = {
    "hour": "hour",
    "hourly": "hour",
    "per hour": "hour",
    "week": "week",
    "weekly": "week",
    "per week": "week",
    "month": "month",
    "monthly": "month",
    "per month": "month",
    "year": "year",
    "yearly": "year",
    "annual": "year",
    "annually": "year",
    "per year": "year",
}


@dataclass(frozen=True)
class Wage:
    hourly: float
    annual: float


def period(raw: str) -> str:
    key = raw.strip().lower()
    if key not in _PERIOD_ALIASES:
        raise ValueError(f"unknown pay period: {raw!r}")
    return _PERIOD_ALIASES[key]


def to_wage(amount: float, pay_period: str, hours_per_week: float | None = None) -> Wage:
    """Hourly and annual equivalents of a wage stated per pay_period."""
    if amount < 0:
        raise ValueError("a wage cannot be negative")
    hours = hours_per_week if hours_per_week and hours_per_week > 0 else DEFAULT_HOURS_PER_WEEK
    p = period(pay_period)
    per_year = {
        "hour": amount * hours * WEEKS_PER_YEAR,
        "week": amount * WEEKS_PER_YEAR,
        "month": amount * 12,
        "year": amount,
    }[p]
    return Wage(hourly=per_year / (hours * WEEKS_PER_YEAR), annual=per_year)


@dataclass(frozen=True)
class Noc:
    code: str
    broad_category: str
    teer: str


def parse_noc(code: str | int) -> Noc:
    """Split a NOC 2021 code into its broad category and TEER level."""
    text = str(code).strip()
    if text.isdigit() and len(text) < 5:
        text = text.zfill(5)  # codes like 00010 lose their leading zeros in spreadsheets
    if len(text) != 5 or not text.isdigit():
        raise ValueError(f"not a NOC 2021 code: {code!r}")
    if text[1] not in TEER:
        raise ValueError(f"NOC code {text} has an unknown TEER digit {text[1]}")
    return Noc(text, BROAD_CATEGORIES[text[0]], TEER[text[1]])
