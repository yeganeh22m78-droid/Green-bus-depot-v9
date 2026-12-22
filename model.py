"""The data of the planner: time slots, buses, faults and scenarios."""

import csv
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SLOT_MINUTES = 15
SLOT_HOURS = SLOT_MINUTES / 60
SLOTS_PER_HOUR = 60 // SLOT_MINUTES
NIGHT_START_HOUR = 18     # the plan runs from 18:00 ...
NIGHT_HOURS = 14          # ... to 08:00 the next morning
SLOTS = NIGHT_HOURS * SLOTS_PER_HOUR

TAPER_START = 80          # charging slows down above this charge level (%)
TAPER_END_FACTOR = 0.2    # share of full power that is left at 100 %

DATA_DIR = Path(__file__).parent / "data"
BUS_FILE = DATA_DIR / "lahti_buses.csv"
NIGHT_FILE = DATA_DIR / "night_2026-12-22.csv"
BUS_COLUMNS = ("name", "arrival", "departure", "battery_kwh",
               "arrival_soc", "target_soc", "max_kw")
NIGHT_COLUMNS = ("time", "g_per_kwh", "cents_per_kwh")


@dataclass(frozen=True)
class Bus:
    """SOC means state of charge: how full the battery is, in percent."""
    name: str
    arrival: int         # first slot when the bus can charge
    departure: int       # the bus leaves at the start of this slot
    battery_kwh: float
    arrival_soc: float
    target_soc: float
    max_kw: float        # the most power the bus can accept
    km: float = 0        # driven today, only for the cost per kilometre

    @property
    def needed_kwh(self):
        return self.battery_kwh * (self.target_soc - self.arrival_soc) / 100

    def soc_after(self, charged_kwh):
        return self.arrival_soc + charged_kwh / self.battery_kwh * 100

    def accepted_kw(self, charged_kwh):
        """Power the battery accepts now. It falls when nearly full."""
        soc = self.soc_after(charged_kwh)
        if soc <= TAPER_START:
            return self.max_kw
        progress = (soc - TAPER_START) / (100 - TAPER_START)
        return self.max_kw * (1 - progress * (1 - TAPER_END_FACTOR))


@dataclass(frozen=True)
class Fault:
    """The depot loses power from slot start until slot end."""
    start: int
    end: int
    power_left: float    # share of the power that still works, 0 to 1

    def __post_init__(self):
        if self.end <= self.start:
            raise ValueError("The fault must end after it starts")
        if not 0 <= self.power_left <= 1:
            raise ValueError("The power left must be between 0 and 100 %")


@dataclass(frozen=True)
class Scenario:
    buses: list
    depot_kw: float
    co2: list            # g/kWh for every slot
    price: list          # cents/kWh for every slot
    clean_weight: float = 0.5   # 0 = only price matters, 1 = only CO2
    fault: Fault | None = None
    safety_slots: int = 0       # the smart plan finishes this much earlier

    def capacity(self, with_fault=True):
        """Return the available power (kW) for every slot."""
        capacity = [self.depot_kw] * SLOTS
        if with_fault and self.fault:
            for slot in range(self.fault.start, self.fault.end):
                capacity[slot] *= self.fault.power_left
        return capacity

    def badness(self):
        """Combine CO2 and price into one value per slot, 0 is best.

        CO2 and price have different units, so both are first scaled to
        the range 0 to 1.
        """
        return [self.clean_weight * co2 + (1 - self.clean_weight) * price
                for co2, price in zip(scale(self.co2), scale(self.price))]


def scale(values):
    low, high = min(values), max(values)
    if high == low:
        return [0.0] * len(values)
    return [(value - low) / (high - low) for value in values]


def time_to_slot(text):
    """Convert "HH:MM" to a slot number. 18:00 is slot 0, 00:00 is slot 24."""
    try:
        hours, minutes = map(int, text.split(":"))
    except ValueError:
        raise ValueError(f"'{text}' is not a time like 23:30") from None
    if not (0 <= hours < 24 and 0 <= minutes < 60):
        raise ValueError(f"{text} is not a valid time")
    if minutes % SLOT_MINUTES:
        raise ValueError(f"{text} is not on a {SLOT_MINUTES}-minute boundary")
    # % 24 moves the hours after midnight to the end of the night.
    slot = ((hours - NIGHT_START_HOUR) % 24 * 60 + minutes) // SLOT_MINUTES
    if slot > SLOTS:
        raise ValueError(f"{text} is outside the night (18:00 to 08:00)")
    return slot


def slot_to_time(slot):
    minutes = NIGHT_START_HOUR * 60 + slot * SLOT_MINUTES
    return f"{minutes // 60 % 24:02}:{minutes % 60:02}"


def read_rows(path, columns):
    """Read a CSV file and check that no column or value is missing."""
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        missing = [name for name in columns
                   if name not in (reader.fieldnames or [])]
        if missing:
            raise ValueError("Missing columns: " + ", ".join(missing))
        rows = list(reader)
    for number, row in enumerate(rows, start=2):
        if any(not row[name] for name in columns):
            raise ValueError(f"Line {number} has an empty value")
    return rows


def load_buses(path):
    buses = []
    for row in read_rows(path, BUS_COLUMNS):
        bus = Bus(row["name"], time_to_slot(row["arrival"]),
                  time_to_slot(row["departure"]),
                  *(float(row[name]) for name in BUS_COLUMNS[3:]),
                  km=float(row.get("km") or 0))
        if bus.departure <= bus.arrival:
            raise ValueError(f"{bus.name} leaves before it arrives")
        if not 0 <= bus.arrival_soc <= bus.target_soc <= 100:
            raise ValueError(f"{bus.name} has impossible charge levels")
        if bus.battery_kwh <= 0 or bus.max_kw <= 0:
            raise ValueError(f"{bus.name} needs a battery and power above 0")
        if bus.km < 0:
            raise ValueError(f"{bus.name} has negative kilometres")
        buses.append(bus)
    if not buses:
        raise ValueError("The file has no buses")
    return buses


def load_night(path):
    """Read hourly values and return (co2, price), one value per slot."""
    hours = {time_to_slot(row["time"]): row
             for row in read_rows(path, NIGHT_COLUMNS)}
    co2, price = [], []
    for slot in range(SLOTS):
        hour = slot - slot % SLOTS_PER_HOUR
        if hour not in hours:
            raise ValueError(f"No values for {slot_to_time(hour)}")
        co2.append(float(hours[hour]["g_per_kwh"]))
        price.append(float(hours[hour]["cents_per_kwh"]))
    return co2, price


def load_fingrid_co2(path):
    """Read a JSON file from Fingrid Open Data, dataset 265.

    Fingrid measures every 3 minutes. The result is the average of each hour,
    one value per slot. If the file has several nights, they are averaged.
    """
    with open(path, encoding="utf-8-sig") as file:
        rows = json.load(file)
    if isinstance(rows, dict):
        rows = rows.get("data", [])
    hours = {}
    try:
        for row in rows:
            # The file uses UTC ("Z"). astimezone() gives the computer's time.
            moment = datetime.fromisoformat(
                row["startTime"].replace("Z", "+00:00")).astimezone()
            hours.setdefault(moment.hour, []).append(float(row["value"]))
    except (KeyError, TypeError, AttributeError):
        raise ValueError("This is not a Fingrid file with one observation "
                         "per row") from None

    co2 = []
    for slot in range(SLOTS):
        hour = (NIGHT_START_HOUR + slot // SLOTS_PER_HOUR) % 24
        if hour not in hours:
            raise ValueError(f"The file has no values for {hour:02}:00. "
                             "Download the time from 18:00 to 08:00.")
        co2.append(round(sum(hours[hour]) / len(hours[hour]), 1))
    return co2
