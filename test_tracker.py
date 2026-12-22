"""Tests for the map data and the bus on the map. Run: python -m pytest"""

import pytest

import geo
import model
from tracker import Tracker

LINES = geo.load_lines()
LINE = LINES["1K"]
CHARGERS = geo.load_chargers()
BUS = model.load_buses(model.BUS_FILE)[0]


def run_until(tracker, state, hours=12):
    for _ in range(hours * 3600):
        tracker.step(1)
        if tracker.state == state:
            return
    pytest.fail(f"The bus never reached the state '{state}'")


def test_line_1k_has_all_stops_and_a_realistic_length():
    assert len(LINE.stops) == 30
    assert LINE.name == "Liipola - Karjusaari"
    assert 10_000 < LINE.length_m < 14_000
    assert sum(LINE.legs) == pytest.approx(LINE.length_m)


def test_every_line_can_be_drawn_and_driven():
    assert len(LINES) > 100
    assert list(LINES)[:3] == ["1", "1K", "2"]
    for line in LINES.values():
        assert len(line.stops) >= 2 and line.length_m > 500
        assert line.metres[0] == line.stops[0][2] == 0
        assert line.stops[-1][2] == line.length_m


def test_position_on_the_line():
    assert LINE.position(0) == LINE.points[0]
    assert LINE.position(10 ** 6) == LINE.points[-1]


def test_one_trip_takes_about_as_long_as_in_the_timetable():
    # 24 minutes early in the morning, 31 minutes in the daytime
    seconds = len(Tracker(LINE, CHARGERS, BUS, 90).trips[0].speed_kmh)
    assert 24 * 60 <= seconds <= 33 * 60


def test_alert_comes_once_when_the_battery_falls_below_30():
    tracker = Tracker(LINE, CHARGERS, BUS, 31, auto_charge=False)
    assert not tracker.low
    tracker.step(1800)
    assert tracker.low and tracker.soc < 30
    alerts = [text for _, text, alert in tracker.events if alert]
    assert len(alerts) == 1 and "Metsä-Pietilä" in alerts[0]


def test_bus_charges_and_comes_back():
    tracker = Tracker(LINE, CHARGERS, BUS, 32)
    run_until(tracker, "to charger")
    assert tracker.speed_kmh == 0        # it left the line at a stop
    run_until(tracker, "charging")
    run_until(tracker, "returning")
    assert tracker.soc == pytest.approx(BUS.target_soc, abs=0.1)
    run_until(tracker, "driving")
    assert not tracker.low


def test_the_way_to_the_depot_follows_the_line_and_not_the_lake():
    tracker = Tracker(LINE, CHARGERS, BUS, 50)
    tracker.line_metres = LINE.length_m              # far north, Karjusaari
    km, points = tracker.way_to(CHARGERS[0])
    straight = geo.distance_m(points[0], points[-1]) / 1000
    assert km > straight * 1.3
    station = next(point for name, point, _ in LINE.stops
                   if name.startswith("Matkakeskus"))
    assert station in points


def test_without_charging_the_battery_runs_empty():
    tracker = Tracker(LINE, CHARGERS, BUS, 12, auto_charge=False)
    run_until(tracker, "empty")
    assert tracker.soc == 0


def test_public_chargers_are_used_only_if_allowed():
    tracker = Tracker(LINE, CHARGERS, BUS, 50)
    tracker.line_metres = 0              # Liipola, next to Maili
    assert tracker.best_charger().for_buses
    tracker.use_public = True
    assert not tracker.best_charger().for_buses


def test_unreachable_chargers_are_not_suggested():
    assert Tracker(LINE, CHARGERS, BUS, 3).best_charger() is None


@pytest.mark.parametrize("soc", [0, 101])
def test_impossible_battery_values_are_rejected(soc):
    with pytest.raises(ValueError):
        Tracker(LINE, CHARGERS, BUS, soc)
