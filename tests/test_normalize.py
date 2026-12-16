import pytest

from jobmarket.normalize import parse_noc, to_wage


def test_hourly_wage_to_annual() -> None:
    w = to_wage(30.0, "Hour")
    assert w.annual == pytest.approx(30 * 37.5 * 52)
    assert w.hourly == pytest.approx(30.0)


def test_annual_salary_to_hourly_uses_stated_hours() -> None:
    w = to_wage(83_200, "year", hours_per_week=40)
    assert w.hourly == pytest.approx(40.0)


@pytest.mark.parametrize(
    ("amount", "period", "annual"), [(1_000, "week", 52_000), (5_000, "monthly", 60_000)]
)
def test_week_and_month(amount: float, period: str, annual: float) -> None:
    assert to_wage(amount, period).annual == pytest.approx(annual)


def test_missing_hours_fall_back_to_default() -> None:
    assert to_wage(20, "hour", hours_per_week=0).annual == pytest.approx(20 * 37.5 * 52)


def test_bad_inputs() -> None:
    with pytest.raises(ValueError):
        to_wage(10, "fortnight")
    with pytest.raises(ValueError):
        to_wage(-1, "hour")


def test_noc_structure() -> None:
    noc = parse_noc("21211")  # data scientists
    assert noc.broad_category == "Natural and applied sciences"
    assert noc.teer == "University degree usually required"


def test_noc_restores_leading_zeros() -> None:
    assert parse_noc(10).code == "00010"


@pytest.mark.parametrize("bad", ["123456", "abcde", "27211x", "16211"])
def test_bad_noc(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_noc(bad)
