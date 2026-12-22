"""Map data of Lahti: the bus lines, the chargers and the base map."""

import csv
import json
from bisect import bisect_left
from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt

import model

LINES_FILE = model.DATA_DIR / "lines.json"      # made by gtfs.py
CHARGER_FILE = model.DATA_DIR / "chargers.csv"
OUTLINE_FILE = model.DATA_DIR / "lahti_outline.json"
EARTH_RADIUS = 6_371_000    # metres


@dataclass(frozen=True)
class Charger:
    name: str
    position: tuple         # (latitude, longitude)
    kw: float
    for_buses: bool         # a known charging place for city buses
    note: str


def distance_m(a, b):
    """Distance between two (latitude, longitude) points, as the crow flies."""
    lat1, lat2 = radians(a[0]), radians(b[0])
    half = (sin((lat2 - lat1) / 2) ** 2
            + cos(lat1) * cos(lat2) * sin(radians(b[1] - a[1]) / 2) ** 2)
    return 2 * EARTH_RADIUS * asin(sqrt(half))


def between(a, b, share):
    """Point between a (share 0) and b (share 1)."""
    return (a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share)


class BusLine:
    """A line drawn through many points. Some of the points are stops."""

    def __init__(self, points, stop_names, name="", first="06:00",
                 operator="", route_ids=()):
        """stop_names has one text per point, empty if it is not a stop.

        first is the time of the first trip in the morning. route_ids are the
        ids that the live positions use for this line.
        """
        self.name, self.first, self.operator = name, first, operator
        self.route_ids = route_ids
        self.points = points
        self.metres = [0.0]          # distance from the start to each point
        for a, b in zip(points, points[1:]):
            self.metres.append(self.metres[-1] + distance_m(a, b))
        self.stops = [(name, point, metres) for name, point, metres
                      in zip(stop_names, points, self.metres) if name]

    @property
    def length_m(self):
        return self.metres[-1]

    @property
    def legs(self):
        """Distances from stop to stop, in metres."""
        places = [metres for _, _, metres in self.stops]
        return [b - a for a, b in zip(places, places[1:])]

    def position(self, metres):
        """Return the point on the map at this distance from the start."""
        metres = min(max(metres, 0), self.length_m)
        i = max(1, bisect_left(self.metres, metres))   # the point after it
        part = self.metres[i] - self.metres[i - 1]
        share = (metres - self.metres[i - 1]) / part if part else 0
        return between(self.points[i - 1], self.points[i], share)


def line_order(number):
    """Sort 2 before 10, and 1K after 1."""
    digits = "".join(sign for sign in number if sign.isdigit())
    return int(digits or 0), number


def load_lines(path=LINES_FILE):
    """Return {line number: BusLine} in the order of the numbers."""
    with open(path, encoding="utf-8") as file:
        data = json.load(file)
    lines = {}
    for number in sorted(data, key=line_order):
        line = data[number]
        points = [tuple(point) for point in line["points"]]
        lines[number] = BusLine(
            points, [line["stops"].get(str(i), "")
                     for i in range(len(points))],
            line["name"], line["first"], line["operator"], line["route_ids"])
    return lines


def load_chargers(path=CHARGER_FILE):
    with open(path, newline="", encoding="utf-8-sig") as file:
        return [Charger(row["name"],
                        (float(row["latitude"]), float(row["longitude"])),
                        float(row["kw"]), row["for_buses"] == "yes",
                        row["note"])
                for row in csv.DictReader(file)]


def load_outline(path=OUTLINE_FILE):
    with open(path, encoding="utf-8") as file:
        return json.load(file)
