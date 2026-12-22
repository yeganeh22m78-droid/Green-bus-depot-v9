"""Tests for the cost report and the API. Run: python -m pytest"""

import json
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

import pytest

import api
import costs
import model
import planner

BUSES = model.load_buses(model.BUS_FILE)
NIGHT = model.load_night(model.NIGHT_FILE)


def test_costs_of_the_buses_add_up():
    result = planner.plan_smart(model.Scenario(BUSES, 600, *NIGHT))
    assert sum(result.bus_cost_eur) == pytest.approx(result.cost_eur)
    rows = costs.report(BUSES, result)
    assert len(rows) == len(BUSES) + 1 and rows[-1][0] == "Total"


def test_a_bus_without_energy_or_kilometres_does_not_crash():
    assert costs.make_row("A", 0, 0, 0, "NO")[3:5] == ("-", "-")


def test_export_does_not_let_excel_run_a_bus_name(tmp_path):
    path = tmp_path / "costs.csv"
    costs.export([costs.make_row("=1+1", 10, 1, 10, "yes")], path)
    assert "'=1+1" in path.read_text(encoding="utf-8-sig")


@pytest.fixture(scope="module")
def ask():
    server = ThreadingHTTPServer((api.HOST, 0), api.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    opener = build_opener(ProxyHandler({}))

    def get(path):
        address = f"http://{api.HOST}:{server.server_port}{path}"
        try:
            with opener.open(address) as answer:
                return answer.status, json.load(answer)
        except HTTPError as error:
            return error.code, json.load(error)

    yield get
    server.shutdown()


def test_api_returns_a_plan(ask):
    code, plan = ask("/plan?strategy=urgent&depot_kw=600")
    assert code == 200
    assert plan["buses_ready"] == plan["buses_total"] == len(BUSES)
    assert plan["buses"][0]["charging"]


@pytest.mark.parametrize("path, code", [
    ("/health", 200), ("/secret", 404), ("/plan?depot_kw=abc", 400),
    ("/plan?depot_kw=nan", 400), ("/plan?depot_kw=-5", 400),
    ("/plan?strategy=magic", 400), ("/plan?password=1", 400)])
def test_api_checks_every_request(ask, path, code):
    assert ask(path)[0] == code


def test_api_listens_only_to_this_computer():
    assert api.HOST == "127.0.0.1"
