"""Watches the night: loose charging plugs and the list of events.

A plug that is not fully connected looks fine from far away, but the bus gets
no power. With monitoring, somebody gets an alert and fixes it. Without it,
nobody knows until the driver arrives in the morning.
"""

from dataclasses import dataclass, replace

import model

REACTION_SLOTS = 2        # time from the alert until the plug is fixed


@dataclass(frozen=True)
class LoosePlug:
    bus_name: str
    monitored: bool

    def connected_from(self, bus):
        """First slot when this bus can really charge."""
        if self.monitored:
            return min(bus.arrival + REACTION_SLOTS, bus.departure)
        return bus.departure      # it leaves without ever charging

    def describe(self):
        return (f"{self.bus_name} plug, monitoring "
                + ("on" if self.monitored else "off"))


@dataclass(frozen=True)
class Event:
    slot: int
    text: str
    alert: bool = False


def apply_plug(buses, plug):
    """Return the buses as the charger sees them."""
    if plug is None:
        return buses
    return [replace(bus, arrival=plug.connected_from(bus))
            if bus.name == plug.bus_name else bus for bus in buses]


def night_events(buses, result, fault=None, plug=None):
    """List what happens during the night, in the order it happens."""
    events = []
    for i, bus in enumerate(buses):
        events.append(Event(bus.arrival, f"{bus.name} arrives with "
                                         f"{bus.arrival_soc:.0f} %"))
        loose = plug is not None and plug.bus_name == bus.name
        if loose and plug.monitored:
            events.append(Event(bus.arrival,
                                f"ALERT: {bus.name} is not connected", True))
            if plug.connected_from(bus) < bus.departure:
                events.append(Event(plug.connected_from(bus),
                                    f"{bus.name} plug fixed"))

        soc = bus.soc_after(result.charged_kwh[i])
        if result.on_time[i]:
            events.append(Event(bus.departure,
                                f"{bus.name} leaves with {soc:.0f} %"))
        else:
            events.append(Event(
                bus.departure,
                f"{bus.name} NOT READY: {soc:.0f} % of "
                f"{bus.target_soc:.0f} %", True))
            if loose and not plug.monitored:
                events.append(Event(bus.departure,
                                    "Loose plug, nobody noticed", True))
    if fault:
        events.append(Event(fault.start, "ALERT: power fault, "
                            f"{fault.power_left:.0%} left", True))
        events.append(Event(fault.end, "Power is back"))
    # sorted() keeps the order of events that share a slot.
    return sorted(events, key=lambda event: event.slot)


def format_event(event):
    return f"{model.slot_to_time(event.slot)}  {event.text}"
