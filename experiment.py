"""Is "least spare time first" better than "leaves first"?

Compares both on random nights. Run: python experiment.py
"""

import random

import model
import planner

NIGHTS = 300
BUSES = 18
POWER = {"enough power": (1.0, 1.15), "tight": (0.85, 1.0),
         "too little": (0.6, 0.85)}


def random_bus(number):
    arrival = random.randint(0, 26)
    departure = random.randint(max(arrival + 8, 34), model.SLOTS)
    return model.Bus(f"Bus {number}", arrival, departure, 282,
                     random.uniform(5, 60), 90,
                     random.choice([100, 150, 240]))


def main():
    random.seed(1)               # the same "random" nights every time
    co2, price = model.load_night(model.NIGHT_FILE)
    print("                average buses ready     nights with all ready")
    print("                urgent    slack         urgent    slack")
    for name, (low, high) in POWER.items():
        ready = {"urgent": [], "slack": []}
        for _ in range(NIGHTS):
            buses = [random_bus(i) for i in range(BUSES)]
            # Power that would deliver everything in 9 hours, more or less
            needed = sum(bus.needed_kwh for bus in buses) / 9
            scenario = model.Scenario(
                buses, needed * random.uniform(low, high), co2, price)
            for plan in (planner.plan_urgent, planner.plan_slack):
                result = plan(scenario)
                ready[result.strategy].append(sum(result.on_time))
        averages = [sum(counts) / NIGHTS for counts in ready.values()]
        perfect = [counts.count(BUSES) for counts in ready.values()]
        print(f"{name:14}  {averages[0]:6.2f}   {averages[1]:6.2f}"
              f"        {perfect[0]:6}   {perfect[1]:6}")


if __name__ == "__main__":
    main()
