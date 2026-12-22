"""Follows one bus on the map: driving, battery alerts and charging.

This file has no window code, so it can be tested on its own.
"""

from dataclasses import replace

import geo
import vehicle

ROAD_FACTOR = 1.3         # roads are longer than a straight line
DETOUR_KMH = 35           # average speed on the way to a charger
RESERVE_SOC = 2           # never plan to arrive with less than this (%)
TOP_SPEED_KMH = 50


class Tracker:
    """States: driving, to charger, charging, returning, empty."""

    def __init__(self, line, chargers, bus, start_soc, alert_soc=30,
                 temperature=-5, passengers=30, use_public=False,
                 auto_charge=True):
        if not 1 <= start_soc <= 100 or not 1 <= alert_soc < bus.target_soc:
            raise ValueError("Battery values must be between 1 and 100 %, and "
                             "the alert below the charging target")
        self.line = line
        hours, minutes = line.first.split(":")
        self.start_second = (int(hours) * 60 + int(minutes)) * 60
        self.chargers = chargers
        # Counting from an empty battery makes the charging formulas simple.
        self.bus = replace(bus, arrival_soc=0)
        self.soc = start_soc
        self.alert_soc = alert_soc
        self.use_public = use_public
        self.auto_charge = auto_charge

        there = vehicle.drive_legs(line.legs, TOP_SPEED_KMH, temperature,
                                   passengers)
        back = vehicle.drive_legs(line.legs[::-1], TOP_SPEED_KMH, temperature,
                                  passengers)
        self.trips = (there, back)
        self.direction = 0       # 0 = away from the first stop, 1 = back
        self.second = 0          # place in the current trip
        self.state = "driving"
        self.position = line.points[0]
        self.power_kw = 0.0
        self.speed_kmh = 0.0
        self.elapsed = 0
        self.low = False         # True after the alert, until charged
        self.charger = None      # where the bus is going or charging
        self.detour = None       # the way from the line to the charger
        self.line_metres = 0.0   # place on the line, from the first stop
        self.detour_done = 0.0   # share of the detour, 0 to 1
        self.events = []         # (clock, text, is_alert)
        self.log(f"Start with {start_soc:.0f} % battery")
        self.check_battery()

    # --- Questions the window asks ------------------------------------------

    @property
    def clock(self):
        minutes = (self.start_second + self.elapsed) // 60
        return f"{minutes // 60 % 24:02}:{minutes % 60:02}"

    @property
    def kwh_per_km(self):
        return self.trips[self.direction].kwh_per_km

    def way_to(self, charger):
        """Return (kilometres, points) of the way to a charger.

        The bus follows its own line to the point nearest to the charger and
        turns off there. A straight line from here could cross the lake.
        """
        line, here = self.line, self.line_metres
        turn = min(range(len(line.points)), key=lambda i: geo.distance_m(
            line.points[i], charger.position))
        metres = (abs(line.metres[turn] - here) + ROAD_FACTOR
                  * geo.distance_m(line.points[turn], charger.position))
        low, high = sorted((here, line.metres[turn]))
        on_line = [point for point, place in zip(line.points, line.metres)
                   if low <= place <= high]
        if line.metres[turn] < here:
            on_line.reverse()
        points = [line.position(here), *on_line, charger.position]
        return metres / 1000, points

    def road_km(self, charger):
        if self.state == "charging" and charger is self.charger:
            return 0.0
        if self.state == "to charger" and charger is self.charger:
            return self.detour_km * (1 - self.detour_done)
        return self.way_to(charger)[0]

    def soc_needed(self, charger):
        return (self.road_km(charger) * self.kwh_per_km
                / self.bus.battery_kwh * 100)

    def can_reach(self, charger):
        return self.soc - self.soc_needed(charger) >= RESERVE_SOC

    def best_charger(self):
        """Nearest charger that is allowed and in reach, or None."""
        possible = [charger for charger in self.chargers
                    if (charger.for_buses or self.use_public)
                    and self.can_reach(charger)]
        return min(possible, key=self.road_km, default=None)

    # --- Moving time forward ------------------------------------------------

    def step(self, seconds):
        for _ in range(seconds):
            if self.state == "empty":
                return
            self.elapsed += 1
            {"driving": self.drive_second,
             "to charger": self.detour_second,
             "charging": self.charge_second,
             "returning": self.detour_second}[self.state]()
            if self.state != "charging":
                self.check_battery()

    def drive_second(self):
        trip = self.trips[self.direction]
        if self.second >= len(trip.distance_m) - 1:
            self.direction = 1 - self.direction     # turn around
            self.second = 0
            return
        self.second += 1
        i = self.second
        self.power_kw, self.speed_kmh = trip.power_kw[i], trip.speed_kmh[i]
        self.use_energy(trip.used_kwh[i] - trip.used_kwh[i - 1])
        metres = trip.distance_m[i]
        if self.direction == 1:
            metres = self.line.length_m - metres
        self.line_metres = metres
        self.position = self.line.position(metres)

        # Passengers can only get off at a stop, so the bus leaves from there.
        if self.low and self.auto_charge and self.speed_kmh == 0:
            self.go_charging()

    def go_charging(self):
        charger = self.best_charger()
        if charger is None:
            return
        self.charger = charger
        self.detour_km, points = self.way_to(charger)
        self.detour = geo.BusLine(points, [""] * len(points))
        self.detour_done = 0.0
        self.state = "to charger"
        self.log(f"Goes to charge, {self.detour_km:.1f} km to {charger.name}")

    def detour_second(self):
        self.speed_kmh = DETOUR_KMH
        self.power_kw = DETOUR_KMH * self.kwh_per_km
        self.use_energy(self.power_kw / 3600)
        self.detour_done = min(
            1.0, self.detour_done + DETOUR_KMH / 3600 / self.detour_km)
        share = self.detour_done
        if self.state == "returning":
            share = 1 - share
        self.position = self.detour.position(share * self.detour.length_m)
        if self.detour_done >= 1:
            if self.state == "to charger":
                self.state = "charging"
                self.log(f"Charging starts at {self.soc:.0f} %")
            else:
                self.state = "driving"
                self.charger = None
                self.log("Back on the line")

    def charge_second(self):
        stored = self.soc / 100 * self.bus.battery_kwh
        kw = min(self.charger.kw, self.bus.accepted_kw(stored))
        self.speed_kmh, self.power_kw = 0.0, -kw
        self.use_energy(-kw / 3600)
        if self.soc >= self.bus.target_soc:
            self.low = False
            self.state = "returning"
            self.detour_done = 0.0
            self.log(f"Charged to {self.soc:.0f} %")

    def use_energy(self, kwh):
        self.soc -= kwh / self.bus.battery_kwh * 100

    def check_battery(self):
        if self.soc <= 0:
            self.soc = 0.0
            self.state = "empty"
            self.speed_kmh = self.power_kw = 0.0
            self.log("ALERT: battery empty, the bus has stopped", True)
        elif self.soc < self.alert_soc and not self.low:
            self.low = True
            charger = self.best_charger()
            where = (f"Charge at {charger.name}, "
                     f"{self.road_km(charger):.1f} km" if charger
                     else "No charger in reach!")
            self.log(f"ALERT: battery below {self.alert_soc:.0f} %. {where}",
                     True)

    def log(self, text, alert=False):
        self.events.append((self.clock, text, alert))
