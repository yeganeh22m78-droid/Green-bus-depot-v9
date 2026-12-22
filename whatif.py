"""Tests an imaginary depot before anybody builds it.

Questions: does this fleet leave on time, how many buses could the depot
serve, and how much power does the fleet need?
"""

from dataclasses import dataclass, replace

import geo
import model
import planner
import vehicle
from tracker import TOP_SPEED_KMH

MAX_BUSES = 150                   # stop searching here
POWER_STEP_KW = 25
MAX_POWER_KW = 5000
CURVE_POINTS = 25
PLANS = {"equal": planner.plan_equal, "urgent": planner.plan_urgent}


@dataclass(frozen=True)
class Question:
    buses: int
    temperature: float
    km_per_day: float
    depot_kw: float

    def __post_init__(self):
        if not 1 <= self.buses <= MAX_BUSES:
            raise ValueError(f"Use 1 to {MAX_BUSES} buses")
        if not 1 <= self.km_per_day <= 500:
            raise ValueError("Kilometres per day must be 1 to 500")
        if not 25 <= self.depot_kw <= MAX_POWER_KW:
            raise ValueError(f"Depot power must be 25 to {MAX_POWER_KW} kW")


@dataclass(frozen=True)
class Answer:
    arrival_soc: float        # battery when the buses return, below 0 = empty
    on_time: dict             # strategy -> number of buses ready
    most_buses: dict          # strategy -> largest fleet that works
    needed_kw: float | None   # least power for this fleet, None = impossible
    curve: dict               # strategy -> [(fleet size, buses ready), ...]


class Lab:
    """Uses the buses, times and prices of a real or sample depot."""

    def __init__(self, buses, co2, price):
        self.buses = buses
        self.co2 = co2
        self.price = price
        self.legs = geo.load_lines()["1K"].legs

    def arrival_soc(self, question):
        trip = vehicle.drive_legs(self.legs, TOP_SPEED_KMH,
                                  question.temperature, passengers=30)
        bus = self.buses[0]
        used = trip.kwh_per_km * question.km_per_day
        return bus.target_soc - used / bus.battery_kwh * 100

    def fleet(self, count, soc):
        """Spread any number of buses over the same evening and morning."""
        return [replace(self.buses[i * len(self.buses) // count],
                        name=f"Bus {i + 1}", arrival_soc=soc)
                for i in range(count)]

    def ready(self, strategy, count, soc, depot_kw):
        """Return how many buses are ready in the morning."""
        scenario = model.Scenario(self.fleet(count, soc), depot_kw, self.co2,
                                  self.price)
        return sum(PLANS[strategy](scenario).on_time)

    def most_buses(self, strategy, soc, depot_kw):
        """Add buses one by one until somebody is late."""
        count = 0
        while (count < MAX_BUSES
               and self.ready(strategy, count + 1, soc, depot_kw)
               == count + 1):
            count += 1
        return count

    def needed_kw(self, count, soc):
        """Halve the search range again and again, like in a phone book."""
        low, high = 0, MAX_POWER_KW // POWER_STEP_KW
        if self.ready("urgent", count, soc, MAX_POWER_KW) < count:
            return None
        while high - low > 1:
            middle = (low + high) // 2
            if self.ready("urgent", count, soc,
                          middle * POWER_STEP_KW) == count:
                high = middle
            else:
                low = middle
        return high * POWER_STEP_KW

    def answer(self, question, progress=lambda percent: None):
        soc = self.arrival_soc(question)
        if soc < 0:
            return Answer(soc, {}, {}, None, {})
        on_time = {name: self.ready(name, question.buses, soc,
                                    question.depot_kw) for name in PLANS}
        most = {name: self.most_buses(name, soc, question.depot_kw)
                for name in PLANS}
        needed = self.needed_kw(question.buses, soc)
        curve = {name: [] for name in PLANS}
        # Look a bit further than the limit, to see how each strategy fails.
        largest = max(question.buses, *most.values(), 10) * 3 // 2
        for i in range(1, CURVE_POINTS + 1):
            count = max(1, largest * i // CURVE_POINTS)
            for name in PLANS:
                curve[name].append((count, self.ready(
                    name, count, soc, question.depot_kw)))
            progress(100 * i // CURVE_POINTS)
        return Answer(soc, on_time, most, needed, curve)
