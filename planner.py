"""Four charging strategies and the simulation that compares them.

    equal   share the power equally between all buses
    urgent  serve the bus that leaves first
    slack   serve the bus with the least spare time
    smart   like urgent, but avoid dirty and expensive hours

Run "python planner.py" to compare them in the terminal.
"""

from dataclasses import dataclass, replace

import kempower
import model
from model import SLOT_HOURS, SLOTS

STEP_KW = kempower.POWER_STEP_KW
EPSILON = 1e-6            # differences smaller than this are rounding noise
DEFAULT_SAFETY_SLOTS = 8  # 120 minutes
DEFAULT_DEPOT_KW = kempower.POWER_UNIT_KW


@dataclass(frozen=True)
class Result:
    strategy: str
    power: list           # power[slot][bus] in kW
    charged_kwh: list     # energy each bus received
    bus_cost_eur: list    # price of that energy
    on_time: list         # True for each bus that was ready at departure
    co2_kg: float
    cost_eur: float
    badness: float        # energy weighted by how bad each slot is

    @property
    def total_kwh(self):
        return sum(self.charged_kwh)


# --- Sharing power in one slot ---------------------------------------------

def share_equally(total_kw, requests):
    """Give every bus one step per round until the power or need runs out."""
    given = [0.0] * len(requests)
    left = total_kw
    while left > EPSILON:
        gave_something = False
        for i, request in enumerate(requests):
            step = min(STEP_KW, request - given[i], left)
            if step > EPSILON:
                given[i] += step
                left -= step
                gave_something = True
        if not gave_something:   # every bus has what it asked for
            break
    return given


def share_in_order(total_kw, requests, ranks):
    """Give the bus with the lowest rank all it can take, then the next."""
    given = [0.0] * len(requests)
    left = total_kw
    for i in sorted(range(len(requests)), key=lambda i: ranks[i]):
        given[i] = min(requests[i], left)
        left -= given[i]
    return given


def by_departure(bus, slot, charged_kwh):
    return bus.departure


def by_slack(bus, slot, charged_kwh):
    """Spare time: slots until departure minus slots needed to charge."""
    missing = bus.needed_kwh - charged_kwh
    needed_slots = missing / bus.accepted_kw(charged_kwh) / SLOT_HOURS
    return bus.departure - slot - needed_slots


# --- Simulating a night ----------------------------------------------------

def simulate(name, scenario, rank, capacity, closed=frozenset()):
    """Simulate one night. No bus is charged in the closed slots.

    rank(bus, slot, charged_kwh) tells how urgent a bus is, lowest first.
    Without a rank, the power is shared equally.
    """
    buses = scenario.buses
    slot_badness = scenario.badness()
    charged = [0.0] * len(buses)
    bus_cents = [0.0] * len(buses)
    power = []
    grams = badness = 0.0

    for slot in range(SLOTS):
        requests = []
        for bus, kwh in zip(buses, charged):
            if bus.arrival <= slot < bus.departure:
                # Never ask for more than the target level still needs.
                missing_kw = max(0.0, bus.needed_kwh - kwh) / SLOT_HOURS
                requests.append(min(bus.accepted_kw(kwh), missing_kw))
            else:
                requests.append(0.0)

        available_kw = 0 if slot in closed else capacity[slot]
        if rank is None:
            given = share_equally(available_kw, requests)
        else:
            ranks = [rank(bus, slot, kwh) for bus, kwh in zip(buses, charged)]
            given = share_in_order(available_kw, requests, ranks)

        for i, kw in enumerate(given):
            charged[i] += kw * SLOT_HOURS
            bus_cents[i] += kw * SLOT_HOURS * scenario.price[slot]
        energy = sum(given) * SLOT_HOURS
        grams += energy * scenario.co2[slot]
        badness += energy * slot_badness[slot]
        power.append(given)

    on_time = [kwh >= bus.needed_kwh - EPSILON
               for bus, kwh in zip(buses, charged)]
    return Result(name, power, charged, [cents / 100 for cents in bus_cents],
                  on_time, grams / 1000, sum(bus_cents) / 100, badness)


def plan_equal(scenario):
    return simulate("equal", scenario, None, scenario.capacity())


def plan_urgent(scenario):
    return simulate("urgent", scenario, by_departure, scenario.capacity())


def plan_slack(scenario):
    return simulate("slack", scenario, by_slack, scenario.capacity())


def close_bad_slots(scenario, capacity, closed, first_slot):
    """Close the worst slots one by one, if the buses can afford it.

    A slot stays closed only when no bus becomes late, no energy is lost
    and the night does not get worse. This is a greedy method: it is quick
    and safe, but it may miss the best possible plan.
    """
    def run(closed_slots):
        return simulate("smart", scenario, by_departure, capacity,
                        closed_slots)

    badness = scenario.badness()
    best = run(closed)
    for slot in sorted(range(first_slot, SLOTS), key=lambda s: badness[s],
                       reverse=True):
        trial = run(closed | {slot})
        nobody_worse = all(new >= old for new, old
                           in zip(trial.on_time, best.on_time))
        same_energy = trial.total_kwh >= best.total_kwh - EPSILON
        if (nobody_worse and same_energy
                and trial.badness <= best.badness + EPSILON):
            closed = closed | {slot}
            best = trial
    return best, closed


def leave_earlier(scenario):
    """Pretend that every bus leaves earlier.

    If the depot cannot manage the whole margin, use the longest one it can.
    """
    for margin in range(scenario.safety_slots, 0, -1):
        buses = [replace(bus, departure=max(bus.arrival,
                                            bus.departure - margin))
                 for bus in scenario.buses]
        early = replace(scenario, buses=buses, fault=None)
        if all(plan_urgent(early).on_time):
            return early
    return scenario


def plan_smart(scenario):
    """Plan the night, and plan again if a fault surprises the depot."""
    normal = scenario.capacity(with_fault=False)
    _, closed = close_bad_slots(leave_earlier(scenario), normal,
                                frozenset(), 0)
    if scenario.fault is None:
        return simulate("smart", scenario, by_departure, normal, closed)

    # Nobody knew about the fault in advance, so the hours before it follow
    # the first plan. Only the hours after it can still be changed.
    start = scenario.fault.start
    past = frozenset(slot for slot in closed if slot < start)
    best, _ = close_bad_slots(scenario, scenario.capacity(), past, start)
    return best


def compare(scenario):
    return [plan(scenario) for plan in (plan_equal, plan_urgent, plan_slack,
                                        plan_smart)]


def main():
    buses = model.load_buses(model.BUS_FILE)
    co2, price = model.load_night(model.NIGHT_FILE)
    fault = model.Fault(model.time_to_slot("01:00"),
                        model.time_to_slot("04:00"), 0.5)
    for title, happened in (("Normal night", None),
                            ("Half the power lost 01:00 to 04:00", fault)):
        scenario = model.Scenario(buses, DEFAULT_DEPOT_KW, co2, price,
                                  fault=happened,
                                  safety_slots=DEFAULT_SAFETY_SLOTS)
        print(f"{title}, {DEFAULT_DEPOT_KW} kW depot")
        print("strategy   on time   energy kWh   CO2 kg   cost EUR")
        for r in compare(scenario):
            print(f"{r.strategy:8}   {sum(r.on_time)} of {len(buses)}"
                  f"   {r.total_kwh:10.0f}   {r.co2_kg:6.1f}"
                  f"   {r.cost_eur:8.2f}")
        print()


if __name__ == "__main__":
    main()
