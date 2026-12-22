"""Saves planned nights in a SQLite database."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import model

DATABASE = Path(__file__).parent / "history.db"

# One night has several results, so they live in two linked tables.
SCHEMA = """
CREATE TABLE IF NOT EXISTS nights (
    id            INTEGER PRIMARY KEY,
    saved_at      TEXT NOT NULL,
    bus_count     INTEGER NOT NULL,
    depot_kw      REAL NOT NULL,
    clean_weight  REAL NOT NULL,
    fault         TEXT
);
CREATE TABLE IF NOT EXISTS results (
    night_id   INTEGER NOT NULL REFERENCES nights(id),
    strategy   TEXT NOT NULL,
    on_time    INTEGER NOT NULL,
    energy_kwh REAL NOT NULL,
    co2_kg     REAL NOT NULL,
    cost_eur   REAL NOT NULL,
    PRIMARY KEY (night_id, strategy)
);
"""


def describe(scenario, plug_note):
    """Join the special things of the night into one text, or None."""
    fault, problems = scenario.fault, []
    if scenario.safety_slots:
        minutes = scenario.safety_slots * model.SLOT_MINUTES
        problems.append(f"margin {minutes} min")
    if fault:
        problems.append(f"{model.slot_to_time(fault.start)}-"
                        f"{model.slot_to_time(fault.end)}, "
                        f"{fault.power_left:.0%} left")
    if plug_note:
        problems.append(plug_note)
    return " + ".join(problems) or None


def save(scenario, results, plug_note=None, path=DATABASE):
    """Save one night with the results of all strategies."""
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        with conn:   # saves everything, or nothing if an error happens
            night_id = conn.execute(
                "INSERT INTO nights (saved_at, bus_count, depot_kw,"
                " clean_weight, fault) VALUES (?, ?, ?, ?, ?)",
                (datetime.now().strftime("%Y-%m-%d %H:%M"),
                 len(scenario.buses), scenario.depot_kw,
                 scenario.clean_weight,
                 describe(scenario, plug_note)),
            ).lastrowid
            conn.executemany(
                "INSERT INTO results VALUES (?, ?, ?, ?, ?, ?)",
                [(night_id, r.strategy, sum(r.on_time), r.total_kwh,
                  r.co2_kg, r.cost_eur) for r in results])


def load(path=DATABASE):
    """Return the saved results, newest night first."""
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        return conn.execute(
            """
            SELECT nights.saved_at, nights.depot_kw, nights.clean_weight,
                   COALESCE(nights.fault, 'none'), results.strategy,
                   results.on_time || ' of ' || nights.bus_count,
                   results.co2_kg, results.cost_eur
            FROM nights
            JOIN results ON results.night_id = nights.id
            ORDER BY nights.id DESC, results.rowid
            """
        ).fetchall()

