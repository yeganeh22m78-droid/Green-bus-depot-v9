"""Tests for the live positions, with a pretend Waltti server."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import live

pb = pytest.importorskip("google.transit.gtfs_realtime_pb2")
NOW = 1_800_000_000


def make_feed():
    feed = pb.FeedMessage()
    feed.header.gtfs_realtime_version = "2.0"
    for name, route, age in (("a", "013", 5), ("b", "new", 5),
                             ("old", "013", 3600)):
        entity = feed.entity.add(id=name)
        entity.vehicle.trip.route_id = route
        entity.vehicle.position.latitude = 61.0
        entity.vehicle.position.longitude = 25.5
        entity.vehicle.position.speed = 10
        entity.vehicle.timestamp = NOW - age
    return feed.SerializeToString()


class Waltti(BaseHTTPRequestHandler):
    def do_GET(self):
        # "aWQ6a2V5" is "id:key" in base64
        good = self.headers["Authorization"] == "Basic aWQ6a2V5"
        self.send_response(200 if good else 407)
        self.end_headers()
        self.wfile.write(make_feed() if good else b"")

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Waltti)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def test_positions_are_downloaded_and_old_ones_are_dropped(url):
    buses = live.decode(live.fetch("id", "key", url), {"013": "1K"}, NOW)
    assert [bus.line for bus in buses] == ["1K", "?"]
    assert buses[0].position == pytest.approx((61.0, 25.5))
    assert buses[0].speed_kmh == pytest.approx(36)


def test_wrong_login_is_explained_without_showing_it(url):
    with pytest.raises(live.LiveError, match="did not accept") as problem:
        live.fetch("id", "wrong-secret", url)
    assert "wrong-secret" not in str(problem.value)


def test_no_connection_and_bad_data_are_explained(url):
    with pytest.raises(live.LiveError, match="Could not reach"):
        live.fetch("id", "key", "http://127.0.0.1:1/")
    with pytest.raises(live.LiveError, match="not readable"):
        live.decode(b"<html>error</html>", {})
