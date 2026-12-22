"""Tests for the timetable reader. Run: python -m pytest"""

import zipfile
from collections import defaultdict
from datetime import date

import pytest

import gtfs
import model

FILES = {
    "agency.txt": "agency_id,agency_name\nA,Test Buses\n",
    "calendar.txt":
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date\n"
        "work,1,1,1,1,1,0,0,20260101,20261231\n"
        "sunday,0,0,0,0,0,0,1,20260101,20261231\n",
    "calendar_dates.txt": "service_id,date,exception_type\n"
                          "work,20261225,2\nsunday,20261225,1\n",
    "routes.txt": "route_id,agency_id,route_short_name,route_long_name\n"
                  "r1,A,1,West - East\nr9,A,9,Far away\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
                 "w,West,61.0,25.0\nm,Middle,61.0,25.05\ne,East,61.0,25.1\n",
    "shapes.txt":
        "shape_id,shape_pt_lat,shape_pt_lon,shape_dist_traveled\n"
        "s,61.0,25.0,0\ns,61.0,25.02,1\ns,61.0,25.1,5\n",
    "trips.txt": "route_id,service_id,trip_id,block_id,shape_id\n"
                 "r1,work,t1,b1,s\nr1,work,t2,b1,s\nr9,work,t3,b2,s\n",
    "stop_times.txt":
        "trip_id,arrival_time,departure_time,stop_id,shape_dist_traveled\n"
        "t1,05:00:00,05:00:00,w,0\nt1,05:05:00,05:05:00,m,2.5\n"
        "t1,05:10:00,05:10:00,e,5\n"
        "t2,25:00:00,25:00:00,e,0\nt2,25:10:00,25:10:00,w,5\n"
        "t3,06:00:00,06:00:00,w,0\nt3,06:10:00,06:10:00,e,5\n",
}
DAY = date(2026, 12, 22)


@pytest.fixture
def feed(tmp_path):
    path = tmp_path / "small.zip"
    with zipfile.ZipFile(path, "w") as package:
        for name, text in FILES.items():
            package.writestr(name, text)
    package = zipfile.ZipFile(path)
    times = defaultdict(list)
    for row in gtfs.read(package, "stop_times.txt"):
        times[row["trip_id"]].append((
            gtfs.minutes(row["arrival_time"]),
            gtfs.minutes(row["departure_time"]), row["stop_id"],
            float(row["shape_dist_traveled"])))
    yield package, list(gtfs.read(package, "trips.txt")), times
    package.close()


def test_holidays_change_the_calendar(feed):
    assert gtfs.services_on(feed[0], DAY) == {"work"}
    assert gtfs.services_on(feed[0], date(2026, 12, 25)) == {"sunday"}


def test_line_keeps_its_stops_and_drops_useless_points(feed):
    line = gtfs.read_lines(*feed)["1"]
    assert list(line["stops"].values()) == ["West", "Middle", "East"]
    assert len(line["points"]) == 3       # the bend at 25.02 was no bend
    assert line["first"] == "05:00" and line["operator"] == "Test Buses"


def test_trips_of_one_bus_become_one_duty(feed):
    duties = gtfs.read_duties(*feed, DAY)
    assert len(duties) == 1               # line 9 is not an electric line
    duty = duties[0]
    assert (duty.start, duty.end, duty.km) == (5 * 60, 25 * 60 + 10, 10)
    assert (duty.first_stop, duty.last_stop) == ("w", "w")


def test_first_bus_home_is_the_first_to_leave():
    early = gtfs.Duty(300, 1200, "a", "a", 100, {"1"})
    late = gtfs.Duty(400, 1500, "a", "a", 100, {"1"})
    rows = gtfs.night_rows([late, early], [late, early], lambda s: (10, 5))
    assert [(row[1], row[2]) for row in rows] == [
        (1210, 290 + gtfs.FULL_DAY), (1510, 390 + gtfs.FULL_DAY)]
    assert rows[0][3] == 110              # with the trips to the depot


def test_the_real_duties_are_longer_than_one_battery():
    rows = model.read_rows(model.BUS_FILE, (*model.BUS_COLUMNS, "day_km"))
    assert all(float(row["day_km"]) > 200 for row in rows)
    assert all(float(row["arrival_soc"]) == gtfs.LOWEST_SOC for row in rows)
