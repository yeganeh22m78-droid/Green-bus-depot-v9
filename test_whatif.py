"""Tests for the imaginary depot. Run: python -m pytest"""

import pytest

import model
from whatif import Lab, Question

LAB = Lab(model.load_buses(model.BUS_FILE), *model.load_night(model.NIGHT_FILE))


def test_fleet_can_have_any_size_and_keeps_the_schedule():
    assert LAB.fleet(len(LAB.buses), 30)[-1].departure == LAB.buses[-1].departure
    big = LAB.fleet(50, 30)
    assert len({bus.name for bus in big}) == 50
    assert big[-1].departure == LAB.buses[-1].departure


def test_cold_weather_makes_the_buses_return_emptier():
    warm = LAB.arrival_soc(Question(10, 15, 90, 600))
    cold = LAB.arrival_soc(Question(10, -20, 90, 600))
    assert cold < warm - 20


@pytest.mark.parametrize("strategy", ["equal", "urgent"])
def test_one_more_bus_than_the_limit_is_too_many(strategy):
    most = LAB.most_buses(strategy, 20, 400)
    assert LAB.ready(strategy, most, 20, 400) == most
    assert LAB.ready(strategy, most + 1, 20, 400) < most + 1


def test_urgent_fails_more_gently_when_the_depot_is_too_small():
    # Equal sharing makes many buses a little late. Urgent keeps most ready.
    assert LAB.ready("urgent", 40, 2, 600) > LAB.ready("equal", 40, 2, 600) + 10


def test_needed_power_is_enough_and_less_is_not():
    needed = LAB.needed_kw(20, 20)
    assert LAB.ready("urgent", 20, 20, needed) == 20
    assert LAB.ready("urgent", 20, 20, needed - 25) < 20


def test_too_long_day_is_reported():
    assert LAB.answer(Question(10, -20, 300, 600)).arrival_soc < 0


@pytest.mark.parametrize("values", [(0, 0, 90, 600), (10, 0, 0, 600),
                                    (10, 0, 90, 0)])
def test_impossible_questions_are_rejected(values):
    with pytest.raises(ValueError):
        Question(*values)
