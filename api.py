"""A small read-only REST API, so that other programs can ask for a plan.

Run "python api.py" and open one of these in the browser:

    http://127.0.0.1:8000/health
    http://127.0.0.1:8000/plan
    http://127.0.0.1:8000/plan?strategy=urgent&depot_kw=400

It only listens to this computer (127.0.0.1) and cannot change any data.
There is no login, so do not open it to a network.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import model
import planner

HOST, PORT = "127.0.0.1", 8000
STRATEGIES = {"equal": planner.plan_equal, "urgent": planner.plan_urgent,
              "slack": planner.plan_slack, "smart": planner.plan_smart}
# name: (default, lowest, highest)
NUMBERS = {"depot_kw": (planner.DEFAULT_DEPOT_KW, 1, 10_000),
           "clean_weight": (0.5, 0, 1),
           "safety_minutes": (120, 0, 240)}


def read_question(query):
    """Check the text after the "?" in the address. Raises ValueError."""
    values = parse_qs(query)
    unknown = set(values) - set(NUMBERS) - {"strategy"}
    if unknown:
        raise ValueError("Unknown setting: " + ", ".join(sorted(unknown)))
    strategy = values.get("strategy", ["smart"])[0]
    if strategy not in STRATEGIES:
        raise ValueError("strategy must be one of " + ", ".join(STRATEGIES))
    numbers = {}
    for name, (default, low, high) in NUMBERS.items():
        try:
            number = float(values.get(name, [default])[0])
        except ValueError:
            raise ValueError(f"{name} must be a number") from None
        if not low <= number <= high:       # also refuses "nan"
            raise ValueError(f"{name} must be {low} to {high}")
        numbers[name] = number
    return strategy, numbers


def make_plan(strategy, numbers):
    buses = model.load_buses(model.BUS_FILE)
    co2, price = model.load_night(model.NIGHT_FILE)
    result = STRATEGIES[strategy](model.Scenario(
        buses, numbers["depot_kw"], co2, price, numbers["clean_weight"],
        safety_slots=int(numbers["safety_minutes"]) // model.SLOT_MINUTES))
    return {
        "strategy": strategy,
        "settings": numbers,
        "buses_ready": sum(result.on_time),
        "buses_total": len(buses),
        "cost_eur": round(result.cost_eur, 2),
        "co2_kg": round(result.co2_kg, 1),
        "buses": [{
            "name": bus.name,
            "departure": model.slot_to_time(bus.departure),
            "battery_percent": round(bus.soc_after(kwh), 1),
            "ready": ready,
            "charging": [
                {"time": model.slot_to_time(slot), "kw": round(power[i], 1)}
                for slot, power in enumerate(result.power)
                if power[i] > planner.EPSILON],
        } for i, (bus, kwh, ready) in enumerate(
            zip(buses, result.charged_kwh, result.on_time))],
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        address = urlparse(self.path)
        if address.path == "/health":
            self.answer(200, {"status": "ok"})
        elif address.path == "/plan":
            try:
                question = read_question(address.query)
            except ValueError as error:
                self.answer(400, {"error": str(error)})
                return
            self.answer(200, make_plan(*question))
        else:
            self.answer(404, {"error": "Use /health or /plan"})

    def answer(self, code, data):
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"Open http://{HOST}:{PORT}/plan   (Ctrl+C stops the server)")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("Stopped")
