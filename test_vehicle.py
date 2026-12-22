"""Tests for the electric bus simulation. Run: python -m pytest"""

import pytest

import vehicle
from vehicle import Route

CITY = Route(length_km=15, stops=30, top_speed_kmh=50)


def test_the_bus_drives_the_whole_route_and_stops():
    trip = vehicle.drive(CITY, 10, 30)
    assert trip.distance_m[-1] == pytest.approx(15_000)
    assert trip.speed_kmh[-1] == 0
    assert max(trip.speed_kmh) <= 50 + 1e-9


def test_distance_never_goes_backwards():
    distance = vehicle.drive(CITY, 10, 30).distance_m
    assert all(b >= a for a, b in zip(distance, distance[1:]))


def test_consumption_is_realistic_for_a_city_bus():
    assert 0.8 < vehicle.drive(CITY, 20, 30).kwh_per_km < 1.5


def test_cold_weather_uses_more_energy():
    winter = vehicle.drive(CITY, -20, 30).kwh_per_km
    mild = vehicle.drive(CITY, 18, 30).kwh_per_km
    assert winter > mild * 1.3


def test_passengers_and_stops_use_more_energy():
    normal = vehicle.drive(CITY, 18, 30).kwh_per_km
    assert vehicle.drive(CITY, 18, 80).kwh_per_km > normal
    fewer_stops = Route(15, 10, 50)
    assert vehicle.drive(fewer_stops, 18, 30).kwh_per_km < normal


def test_braking_gives_energy_back_but_less_than_it_took():
    assert vehicle.battery_kw(-100) == pytest.approx(-60)
    assert vehicle.battery_kw(100) > 100


def test_battery_after_a_day():
    trip = vehicle.drive(CITY, 0, 30)
    after = vehicle.soc_after_day(90, 400, trip, 10)
    assert after == pytest.approx(90 - trip.used_kwh[-1] * 10 / 4)


@pytest.mark.parametrize("values", [(0, 5, 50), (10, 0, 50), (10, 90, 50),
                                    (10, 5, 200)])
def test_impossible_routes_are_rejected(values):
    with pytest.raises(ValueError):
        Route(*values)


@pytest.mark.parametrize("temperature", [-20, -10, -5, 0])
def test_winter_use_is_close_to_the_buses_measured_in_tampere(temperature):
    simulated = vehicle.drive(CITY, temperature, 30).kwh_per_km
    measured = vehicle.measured_kwh_per_km(temperature)
    assert simulated == pytest.approx(measured, rel=0.10)
