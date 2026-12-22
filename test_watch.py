"""Tests for loose plugs and the event list. Run: python -m pytest"""

from pathlib import Path

import pytest

import model
import planner
import watch
from watch import LoosePlug

TEST_DATA = Path(__file__).parent / "testdata"   # invented on purpose


def plan(plug):
    buses = model.load_buses(TEST_DATA / "buses.csv")
    co2, price = model.load_night(TEST_DATA / "night.csv")
    scenario = model.Scenario(watch.apply_plug(buses, plug), 200, co2, price)
    return buses, planner.plan_smart(scenario)


def test_unnoticed_plug_leaves_the_bus_empty():
    buses, result = plan(LoosePlug("Bus 3", monitored=False))
    assert result.charged_kwh[2] == 0
    assert result.on_time.count(False) == 1


def test_monitoring_saves_the_bus():
    buses, result = plan(LoosePlug("Bus 3", monitored=True))
    assert all(result.on_time)


def test_no_power_before_the_plug_is_fixed():
    plug = LoosePlug("Bus 1", monitored=True)
    buses, result = plan(plug)
    fixed = plug.connected_from(buses[0])
    assert all(power[0] == 0 for power in result.power[:fixed])


def test_alert_comes_only_with_monitoring():
    for monitored in (True, False):
        plug = LoosePlug("Bus 3", monitored)
        buses, result = plan(plug)
        texts = [e.text for e in watch.night_events(buses, result, plug=plug)]
        assert ("ALERT: Bus 3 is not connected" in texts) == monitored
        assert ("Loose plug, nobody noticed" in texts) != monitored


@pytest.mark.parametrize("plug", [None, LoosePlug("Bus 3", True)])
def test_events_are_in_order_and_every_bus_arrives_and_leaves(plug):
    buses, result = plan(plug)
    events = watch.night_events(buses, result, plug=plug)
    slots = [event.slot for event in events]
    assert slots == sorted(slots)
    assert sum("arrives" in event.text for event in events) == len(buses)
    assert sum("leaves" in event.text for event in events) == len(buses)
