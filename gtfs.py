"""Reads the official timetable package of Lahti (GTFS format).

The package has every line, stop and trip. It also tells which trips are
driven by the same bus on one day. Such a chain of trips is called a duty.

Download the package and run:

    python gtfs.py 223.zip 2026-12-22

This writes data/lines.json (all lines) and data/lahti_buses.csv (when the
buses are at the depot in the night after that day).
"""

import csv
import io
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import geo
import model
import vehicle
from tracker import DETOUR_KMH, ROAD_FACTOR, TOP_SPEED_KMH

ELECTRIC_LINES = {"1", "1K", "5", "6"}   # see data/SOURCES.md
DEPOT = "Metsä-Pietilä bus depot"
MAX_ERROR_M = 6              # a simpler line may be this far from the real one
WINTER = -5                  # Celsius, for the battery at arrival
PASSENGERS = 30
BATTERY_KWH, TARGET_SOC, MAX_KW = 282, 90, 240
LOWEST_SOC = 20              # drivers do not empty the battery further
FULL_DAY = 24 * 60           # minutes


@dataclass
class Duty:
    """The work of one bus on one day. Times are minutes after midnight."""
    start: int
    end: int
    first_stop: str
    last_stop: str
    km: float
    lines: set


def read(package, name):
    with package.open(name) as file:
        yield from csv.DictReader(io.TextIOWrapper(file, "utf-8-sig"))


def minutes(text):
    """"25:10:00" is ten past one in the night after the day of the trip."""
    hours, mins, _ = text.split(":")
    return int(hours) * 60 + int(mins)


def services_on(package, day):
    """Return the ids of the calendars that are used on this day."""
    text, weekday = day.strftime("%Y%m%d"), day.strftime("%A").lower()
    active = {row["service_id"] for row in read(package, "calendar.txt")
              if row["start_date"] <= text <= row["end_date"]
              and row[weekday] == "1"}
    for row in read(package, "calendar_dates.txt"):
        if row["date"] == text:
            if row["exception_type"] == "1":
                active.add(row["service_id"])
            else:
                active.discard(row["service_id"])
    return active


# --- Lines for the map ------------------------------------------------------

def simplify(points, keep):
    """Drop points that hardly change the shape (Douglas-Peucker method).

    keep has the indexes that must stay, here the stops. Returns indexes.
    """
    kept = sorted({0, len(points) - 1, *keep})
    result = set(kept)
    parts = list(zip(kept, kept[1:]))
    while parts:
        first, last = parts.pop()
        worst, error = None, MAX_ERROR_M
        for i in range(first + 1, last):
            distance = off_line_m(points[i], points[first], points[last])
            if distance > error:
                worst, error = i, distance
        if worst is not None:
            result.add(worst)
            parts += [(first, worst), (worst, last)]
    return sorted(result)


def off_line_m(point, a, b):
    """Distance in metres from a point to the straight piece a - b."""
    metre_lat = 111_200
    metre_lon = metre_lat * math.cos(math.radians(a[0]))
    px, py = (point[1] - a[1]) * metre_lon, (point[0] - a[0]) * metre_lat
    bx, by = (b[1] - a[1]) * metre_lon, (b[0] - a[0]) * metre_lat
    length = bx * bx + by * by
    share = min(1, max(0, (px * bx + py * by) / length)) if length else 0
    return math.hypot(px - share * bx, py - share * by)


def make_line(shape, stops):
    """Join the shape and the stops. Both have (distance, point) first.

    Returns (points, {index of a point: name of the stop}).
    """
    distances = [distance for distance, _ in shape]
    points = [point for _, point in shape]
    route = geo.BusLine(points, [""] * len(points))
    marked = [(distance, point, "") for distance, point in shape]
    for distance, name in stops:
        share = distance / distances[-1]
        marked.append((distance, route.position(share * route.length_m), name))
    marked.sort(key=lambda item: item[0])
    keep = [i for i, item in enumerate(marked) if item[2]]
    kept = simplify([point for _, point, _ in marked], keep)
    # A line starts at its first stop and ends at its last one.
    kept = [i for i in kept if keep[0] <= i <= keep[-1]]
    new_points = [[round(value, 5) for value in marked[i][1]] for i in kept]
    return new_points, {new: marked[i][2] for new, i in enumerate(kept)
                        if marked[i][2]}


def read_lines(package, trips, times):
    """Return {line: data}, using the most common route of every line."""
    operators = {row["agency_id"]: row["agency_name"]
                 for row in read(package, "agency.txt")}
    stop_names = {row["stop_id"]: row["stop_name"]
                  for row in read(package, "stops.txt")}
    routes = defaultdict(list)        # one line can have two operators
    for row in read(package, "routes.txt"):
        routes[row["route_short_name"]].append(row)
    of_route = defaultdict(list)
    for trip in trips:
        of_route[trip["route_id"]].append(trip)

    chosen = {}
    for line, rows in routes.items():
        candidates = [t for row in rows for t in of_route[row["route_id"]]]
        if not candidates:
            continue
        shape_id = Counter(t["shape_id"] for t in candidates).most_common(
            1)[0][0]
        example = next(t for t in candidates if t["shape_id"] == shape_id)
        first = min(times[t["trip_id"]][0][0] for t in candidates)
        chosen[line] = (rows, shape_id, example, first)

    shapes = defaultdict(list)
    wanted = {shape_id for _, shape_id, _, _ in chosen.values()}
    for row in read(package, "shapes.txt"):
        if row["shape_id"] in wanted:
            shapes[row["shape_id"]].append((
                float(row["shape_dist_traveled"]),
                (float(row["shape_pt_lat"]), float(row["shape_pt_lon"]))))

    lines = {}
    for line, (rows, shape_id, example, first) in chosen.items():
        stops = [(distance, stop_names[stop])
                 for _, _, stop, distance in times[example["trip_id"]]]
        points, names = make_line(sorted(shapes[shape_id]), stops)
        lines[line] = {
            "name": rows[0]["route_long_name"],
            "operator": operators[rows[0]["agency_id"]],
            "route_ids": [row["route_id"] for row in rows],
            "first": f"{first // 60 % 24:02}:{first % 60:02}",
            "points": points, "stops": names}
    return lines


# --- Duties of the buses ----------------------------------------------------

def read_duties(package, trips, times, day):
    """Return the duties of one day that have trips on the electric lines."""
    services = services_on(package, day)
    line_names = {row["route_id"]: row["route_short_name"]
                  for row in read(package, "routes.txt")}
    blocks = defaultdict(list)
    for trip in trips:
        if trip["service_id"] in services:
            blocks[trip["block_id"]].append(trip)

    duties = []
    for block in blocks.values():
        lines = {line_names[trip["route_id"]] for trip in block}
        if not lines & ELECTRIC_LINES:
            continue
        block.sort(key=lambda trip: times[trip["trip_id"]][0][0])
        first = times[block[0]["trip_id"]][0]
        last = times[block[-1]["trip_id"]][-1]
        km = sum(times[trip["trip_id"]][-1][3] for trip in block)
        duties.append(Duty(first[0], last[1], first[2], last[2], km, lines))
    return duties


def night_rows(today, tomorrow, depot_trip):
    """Join the evening of one day with the next morning.

    depot_trip(stop) returns (minutes, km) between a stop and the depot. The
    timetable does not say which bus drives which duty tomorrow, so the bus
    that comes home first also leaves first.
    """
    arrivals = sorted(((duty.end + depot_trip(duty.last_stop)[0], duty)
                       for duty in today), key=lambda pair: pair[0])
    departures = sorted(duty.start - depot_trip(duty.first_stop)[0]
                        for duty in tomorrow)
    rows = []
    for number, ((arrival, duty), departure) in enumerate(
            zip(arrivals, departures), 1):
        day_km = (duty.km + depot_trip(duty.first_stop)[1]
                  + depot_trip(duty.last_stop)[1])
        rows.append((number, arrival, departure + FULL_DAY, day_km, duty))
    return rows


def make_depot_trip(package, depot):
    places = {row["stop_id"]: (float(row["stop_lat"]), float(row["stop_lon"]))
              for row in read(package, "stops.txt")}

    def depot_trip(stop):
        km = ROAD_FACTOR * geo.distance_m(places[stop], depot) / 1000
        return round(km / DETOUR_KMH * 60), km

    return depot_trip


def write_buses(rows, path):
    """Write the bus list of the depot tab. The night is 18:00 to 08:00."""
    use = vehicle.drive_legs(geo.load_lines()["1K"].legs, TOP_SPEED_KMH,
                             WINTER, PASSENGERS).kwh_per_km
    full_charge_km = (TARGET_SOC - LOWEST_SOC) / 100 * BATTERY_KWH / use
    night_start = model.NIGHT_START_HOUR * 60
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([*model.BUS_COLUMNS, "km", "day_km", "lines"])
        for number, arrival, departure, day_km, duty in rows:
            # A bus can only be planned in whole slots inside the night.
            step = model.SLOT_MINUTES
            arrival = max(0, math.ceil((arrival - night_start) / step))
            departure = min(model.SLOTS, (departure - night_start) // step)
            km = min(day_km, full_charge_km)     # since the last charging
            writer.writerow([
                f"Lahti {number}", model.slot_to_time(arrival),
                model.slot_to_time(departure), BATTERY_KWH,
                round(TARGET_SOC - km * use / BATTERY_KWH * 100), TARGET_SOC,
                MAX_KW, round(km), round(day_km), " ".join(sorted(duty.lines))])
    return full_charge_km


def main(zip_path, day):
    with zipfile.ZipFile(zip_path) as package:
        trips = list(read(package, "trips.txt"))
        times = defaultdict(list)      # trip -> (arrives, leaves, stop, km)
        for row in read(package, "stop_times.txt"):
            times[row["trip_id"]].append((
                minutes(row["arrival_time"]), minutes(row["departure_time"]),
                row["stop_id"], float(row["shape_dist_traveled"] or 0)))
        lines = read_lines(package, trips, times)
        geo.LINES_FILE.write_text(
            json.dumps(lines, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8")

        depot = next(charger.position for charger in geo.load_chargers()
                     if charger.name == DEPOT)
        rows = night_rows(
            read_duties(package, trips, times, day),
            read_duties(package, trips, times, day + timedelta(days=1)),
            make_depot_trip(package, depot))
    battery_km = write_buses(rows, model.BUS_FILE)
    longer = sum(day_km > battery_km for _, _, _, day_km, _ in rows)
    print(f"{len(lines)} lines, {len(rows)} buses on the electric lines")
    print(f"A battery lasts about {battery_km:.0f} km at {WINTER} °C. "
          f"{longer} of {len(rows)} duties are longer than that.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], date.fromisoformat(sys.argv[2]))
