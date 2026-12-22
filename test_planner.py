"""Automated tests. Run: python -m pytest"""

from pathlib import Path

import pytest

import history
import model
import planner
from model import Bus, Fault, Scenario, time_to_slot

FLAT = [30.0] * model.SLOTS
FAULT = Fault(time_to_slot("01:00"), time_to_slot("04:00"), 0.5)

TEST_DATA = Path(__file__).parent / "testdata"   # invented on purpose


def make_scenario(depot_kw=200, weight=0.5, fault=None):
    buses = model.load_buses(TEST_DATA / "buses.csv")
    co2, price = model.load_night(TEST_DATA / "night.csv")
    return Scenario(buses, depot_kw, co2, price, weight, fault)


# --- Data -------------------------------------------------------------------

def test_time_after_midnight_comes_later_in_the_night():
    assert time_to_slot("18:00") == 0
    assert time_to_slot("00:00") == 24
    assert model.slot_to_time(24) == "00:00"


@pytest.mark.parametrize("text", ["12:00", "18:10", "25:00", "late", ""])
def test_bad_times_are_rejected(text):
    with pytest.raises(ValueError):
        time_to_slot(text)


def test_missing_column_is_explained(tmp_path):
    path = tmp_path / "old.csv"
    path.write_text("name,arrival,departure\nBus 1,20:00,05:00\n")
    with pytest.raises(ValueError, match="battery_kwh"):
        model.load_buses(path)


def test_charging_slows_down_when_the_battery_is_nearly_full():
    bus = Bus("A", 0, 10, 100, 0, 100, 150)
    assert bus.accepted_kw(80) == 150
    assert bus.accepted_kw(90) == pytest.approx(90)
    assert bus.accepted_kw(100) == pytest.approx(30)


# --- Strategies --------------------------------------------------------------

def test_equal_sharing_gives_unused_power_to_others():
    assert planner.share_equally(200, [150, 50, 25]) == [125, 50, 25]


def test_urgent_saves_a_bus_that_equal_sharing_makes_late():
    # Both need 200 kWh from 02:00, but A leaves at 05:00 and B at 07:00.
    start = time_to_slot("02:00")
    buses = [Bus("A", start, time_to_slot("05:00"), 400, 20, 70, 150),
             Bus("B", start, time_to_slot("07:00"), 400, 20, 70, 150)]
    scenario = Scenario(buses, 100, FLAT, FLAT)
    assert planner.plan_equal(scenario).on_time == [False, True]
    assert planner.plan_urgent(scenario).on_time == [True, True]


@pytest.mark.parametrize("fault", [None, FAULT])
@pytest.mark.parametrize("depot_kw", [60, 200, 310])
def test_every_plan_respects_the_physical_limits(depot_kw, fault):
    scenario = make_scenario(depot_kw, fault=fault)
    capacity = scenario.capacity()
    for result in planner.compare(scenario):
        for slot, power in enumerate(result.power):
            assert sum(power) <= capacity[slot] + planner.EPSILON
            for bus, kw in zip(scenario.buses, power):
                assert 0 <= kw <= bus.max_kw
                if not bus.arrival <= slot < bus.departure:
                    assert kw == 0
        for bus, kwh in zip(scenario.buses, result.charged_kwh):
            assert kwh <= bus.needed_kwh + planner.EPSILON


@pytest.mark.parametrize("weight", [0, 0.5, 1])
@pytest.mark.parametrize("depot_kw", [60, 200, 310])
def test_smart_is_never_worse_than_urgent_on_a_normal_night(depot_kw, weight):
    scenario = make_scenario(depot_kw, weight)
    urgent = planner.plan_urgent(scenario)
    smart = planner.plan_smart(scenario)
    assert sum(smart.on_time) >= sum(urgent.on_time)
    assert smart.total_kwh >= urgent.total_kwh - planner.EPSILON
    assert smart.badness <= urgent.badness + planner.EPSILON


def test_slider_moves_between_cheap_and_clean():
    cheap = planner.plan_smart(make_scenario(300, weight=0))
    clean = planner.plan_smart(make_scenario(300, weight=1))
    assert cheap.cost_eur < clean.cost_eur
    assert clean.co2_kg < cheap.co2_kg


def test_smart_cannot_know_about_the_fault_in_advance():
    normal = planner.plan_smart(make_scenario())
    surprised = planner.plan_smart(make_scenario(fault=FAULT))
    assert surprised.power[:FAULT.start] == normal.power[:FAULT.start]


@pytest.mark.parametrize("fault", [
    FAULT,
    Fault(time_to_slot("00:00"), time_to_slot("03:00"), 0.5),
    Fault(time_to_slot("02:00"), time_to_slot("05:00"), 0.5)])
def test_safety_margin_saves_the_smart_plan_in_lahti(fault):
    buses = model.load_buses(model.BUS_FILE)
    co2, price = model.load_night(model.NIGHT_FILE)
    margin = planner.DEFAULT_SAFETY_SLOTS
    safe = Scenario(buses, 600, co2, price, fault=fault, safety_slots=margin)
    assert all(planner.plan_smart(safe).on_time)
    normal = Scenario(buses, 600, co2, price, safety_slots=margin)
    assert (planner.plan_smart(normal).cost_eur
            < planner.plan_urgent(normal).cost_eur / 2)


def test_slack_prefers_the_bus_that_needs_more_time():
    # B leaves later, but its battery is empty, so it has less spare time.
    a = Bus("A", 0, 20, 300, 80, 90, 100)
    b = Bus("B", 0, 22, 300, 5, 90, 100)
    assert planner.by_departure(a, 0, 0) < planner.by_departure(b, 0, 0)
    assert planner.by_slack(b, 0, 0) < planner.by_slack(a, 0, 0)


def test_too_long_margin_is_shortened_and_not_ignored():
    buses = model.load_buses(model.BUS_FILE)
    co2, price = model.load_night(model.NIGHT_FILE)
    fault = Fault(time_to_slot("01:00"), time_to_slot("04:00"), 0.5)
    longest = Scenario(buses, 600, co2, price, fault=fault, safety_slots=16)
    assert all(planner.plan_smart(longest).on_time)


# --- History -----------------------------------------------------------------

def test_saved_night_can_be_loaded(tmp_path):
    path = tmp_path / "test.db"
    scenario = make_scenario(fault=FAULT)
    history.save(scenario, planner.compare(scenario), "Bus 3 plug", path)
    rows = history.load(path)
    assert [row[4] for row in rows] == ["equal", "urgent", "slack", "smart"]
    assert rows[0][3] == "01:00-04:00, 50% left + Bus 3 plug"
