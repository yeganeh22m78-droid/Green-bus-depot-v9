"""Live positions of the buses in Lahti, from the open data of Waltti.

It needs a free account: https://opendata.waltti.fi/getting-started
The Client ID and the Client secret are never written to a file.

The data has the place, the speed and the line of every bus. It does not have
the battery level, and it does not say which buses are electric.
"""

import base64
import os
import time
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    from google.protobuf.message import DecodeError
    from google.transit import gtfs_realtime_pb2
except ImportError:                 # only the live buses need this package
    gtfs_realtime_pb2 = None

FEED = ("https://data.waltti.fi/lahti/api/gtfsrealtime/v1.0/feed/"
        "vehicleposition")
MAX_AGE = 300                       # seconds. Older positions are not live


class LiveError(Exception):
    """A problem that can be shown to the user."""


@dataclass(frozen=True)
class LiveBus:
    line: str
    position: tuple                 # (latitude, longitude)
    speed_kmh: float


def saved_login():
    """Return (id, secret) from the environment, or empty texts."""
    return os.environ.get("WALTTI_ID", ""), os.environ.get("WALTTI_SECRET", "")


def fetch(client_id, secret, url=FEED):
    """Download the newest positions as bytes."""
    login = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    request = Request(url, headers={"Authorization": f"Basic {login}"})
    try:
        with urlopen(request, timeout=10) as answer:
            return answer.read()
    except HTTPError as error:
        if error.code in (401, 403, 407):   # Waltti uses 407
            raise LiveError("Waltti did not accept the Client ID and "
                            "secret.") from None
        raise LiveError(f"Waltti answered with code {error.code}.") from None
    except (URLError, OSError, HTTPException) as error:
        raise LiveError(f"Could not reach Waltti: {error}") from None


def decode(data, line_names, now=None):
    """Turn the bytes into buses. line_names is {route id: line number}."""
    if gtfs_realtime_pb2 is None:
        raise LiveError("Run this first:\n\n"
                        "python -m pip install gtfs-realtime-bindings")
    now = time.time() if now is None else now
    feed = gtfs_realtime_pb2.FeedMessage()
    try:
        feed.ParseFromString(data)
    except DecodeError:
        raise LiveError("The answer from Waltti was not readable.") from None
    buses = []
    for entity in feed.entity:
        if not entity.HasField("vehicle"):
            continue
        bus = entity.vehicle
        if bus.timestamp and now - bus.timestamp > MAX_AGE:
            continue
        buses.append(LiveBus(
            line_names.get(bus.trip.route_id, "?"),
            (bus.position.latitude, bus.position.longitude),
            bus.position.speed * 3.6))        # the feed uses metres / second
    return buses
