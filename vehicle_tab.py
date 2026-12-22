"""The "Drive a bus" tab: plays one trip and sends the battery to the depot."""

import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

import vehicle
from theme import (BLUE, DARK_ORANGE, GREEN, GRID, MUTED, ORANGE, PAPER, RED,
                   TEXT)

WIDTH, HEIGHT = 940, 440
LEFT, RIGHT = 70, WIDTH - 20
ROAD_Y = 118
SPEED_BOX = (190, 280)           # top and bottom of the speed chart
POWER_BOX = (320, 410)           # top and bottom of the power chart
FRAME_MS = 40                    # time between two pictures
FRAMES = 250                     # a whole trip plays in about 10 seconds
CHART_POINTS = 500               # enough for a smooth line

COMPARE = (-20, -10, 0, 10, 20)  # temperatures in the summary, Celsius


class VehicleTab:
    def __init__(self, parent, get_buses, send_buses):
        """get_buses() returns the bus list, send_buses(list) replaces it."""
        self.parent = parent
        self.get_buses = get_buses
        self.send_buses = send_buses
        self.trip = None
        self.route = None
        self.second = 0
        self.timer = None        # the next planned picture, if playing

        self.build_inputs()
        self.canvas = tk.Canvas(parent, width=WIDTH, height=HEIGHT,
                                bg=PAPER, highlightthickness=0)
        self.canvas.pack(pady=(10, 0))
        self.summary = ttk.Label(parent, justify="left")
        self.summary.pack(anchor="w", pady=(10, 0))
        self.refresh_buses()
        self.start(play=False)

    # --- Building the tab ---------------------------------------------------

    def build_inputs(self):
        row = ttk.Frame(self.parent)
        row.pack(fill="x")
        self.inputs = {}
        for key, label, value in (("temperature", "Temperature (°C)", "-5"),
                                  ("passengers", "Passengers", "30"),
                                  ("length", "Route (km)", "15"),
                                  ("stops", "Stops", "30"),
                                  ("top_speed", "Top speed (km/h)", "50"),
                                  ("rounds", "Rounds per day", "6")):
            ttk.Label(row, text=label).pack(side="left", padx=(0, 4))
            variable = tk.StringVar(value=value)
            entry = ttk.Entry(row, textvariable=variable, width=5)
            entry.pack(side="left", padx=(0, 12))
            entry.bind("<Return>", lambda event: self.start())
            self.inputs[key] = variable

        row = ttk.Frame(self.parent)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Drive", command=self.start).pack(side="left")
        ttk.Button(row, text="Skip to the end", command=self.finish).pack(
            side="left", padx=6)
        ttk.Label(row, text="Bus").pack(side="left", padx=(14, 4))
        self.bus_name = tk.StringVar()
        self.bus_box = ttk.Combobox(row, textvariable=self.bus_name, width=12,
                                    state="readonly")
        self.bus_box.pack(side="left")
        self.bus_box.bind("<<ComboboxSelected>>",
                          lambda event: self.start(play=False))
        ttk.Button(row, text="Send all buses to the depot",
                   command=self.send_all).pack(side="right")
        ttk.Button(row, text="Send this bus to the depot",
                   command=self.send_one).pack(side="right", padx=6)

    def refresh_buses(self):
        """Update the list of names after another bus file was opened."""
        names = [bus.name for bus in self.get_buses()]
        self.bus_box["values"] = names
        if self.bus_name.get() not in names:
            self.bus_name.set(names[0])

    def selected_bus(self):
        return self.get_buses()[self.bus_box.current()]

    # --- Driving ------------------------------------------------------------

    def read_inputs(self):
        try:
            numbers = {key: float(variable.get())
                       for key, variable in self.inputs.items()}
        except ValueError:
            raise ValueError("All settings must be numbers") from None
        if not 1 <= numbers["rounds"] <= 50:
            raise ValueError("Rounds per day must be 1 to 50")
        return numbers

    def start(self, play=True):
        """Calculate the trip. Then play it, or show only the result."""
        self.stop()
        try:
            values = self.read_inputs()
            route = vehicle.Route(values["length"], int(values["stops"]),
                                  values["top_speed"])
            trip = vehicle.drive(route, values["temperature"],
                                 values["passengers"])
        except ValueError as error:
            messagebox.showerror("Check the settings", str(error))
            return
        self.values, self.route, self.trip = values, route, trip
        self.show_summary()
        if play:
            self.second = 0
            self.play()
        else:
            self.finish()

    def last_second(self):
        """End of the trip, or the moment when the battery is empty."""
        bus = self.selected_bus()
        available = bus.target_soc / 100 * bus.battery_kwh
        for second, used in enumerate(self.trip.used_kwh):
            if used >= available:
                return second
        return len(self.trip.used_kwh) - 1

    def play(self):
        last = self.last_second()
        self.draw()
        if self.second >= last:
            self.timer = None
            return
        self.second = min(last, self.second + max(1, last // FRAMES))
        self.timer = self.parent.after(FRAME_MS, self.play)

    def stop(self):
        if self.timer is not None:
            self.parent.after_cancel(self.timer)
            self.timer = None

    def finish(self):
        self.stop()
        if self.trip:
            self.second = self.last_second()
            self.draw()

    # --- Connection to the depot --------------------------------------------

    def soc_tonight(self, bus):
        """Battery level when this bus returns, after leaving at its target."""
        return vehicle.soc_after_day(bus.target_soc, bus.battery_kwh,
                                     self.trip, self.values["rounds"])

    def send_one(self):
        chosen = self.selected_bus()
        self.send([chosen])

    def send_all(self):
        self.send(self.get_buses())

    def send(self, chosen):
        empty = [bus.name for bus in chosen if self.soc_tonight(bus) < 0]
        if empty:
            messagebox.showerror(
                "Battery too small",
                "The day is too long for: " + ", ".join(empty)
                + ".\nUse fewer rounds or a shorter route.")
            return
        self.send_buses([
            replace(bus, arrival_soc=self.soc_tonight(bus),
                    km=self.values["rounds"] * self.route.length_km)
            if bus in chosen else bus for bus in self.get_buses()])

    # --- Drawing ------------------------------------------------------------

    def show_summary(self):
        bus = self.selected_bus()
        rounds, trip = self.values["rounds"], self.trip
        soc = self.soc_tonight(bus)
        kilometres = rounds * self.route.length_km
        if soc < 0:
            reach = (bus.target_soc / 100 * bus.battery_kwh
                     / trip.kwh_per_km)
            day = f"the battery is empty after about {reach:.0f} km!"
        else:
            day = f"{bus.name} returns with {soc:.0f} % battery"
        others = "     ".join(
            f"{t} °C: {self.consumption(t):.2f}" for t in COMPARE)
        measured = "     ".join(
            f"{t} °C: {vehicle.measured_kwh_per_km(t):.2f}" for t in COMPARE)
        self.summary.config(text=(
            f"Consumption: {trip.kwh_per_km:.2f} kWh/km.  "
            f"After {kilometres:.0f} km {day}\n"
            f"This simulation (kWh/km):   {others}\n"
            f"Measured in Tampere:           {measured}"))

    def consumption(self, temperature):
        return vehicle.drive(self.route, temperature,
                             self.values["passengers"]).kwh_per_km

    def draw(self):
        self.canvas.delete("all")
        self.draw_readouts()
        self.draw_road()
        self.draw_chart("Speed (km/h)", self.trip.speed_kmh, SPEED_BOX, DARK_ORANGE)
        self.draw_chart("Battery power (kW), below 0 = charging",
                        self.trip.power_kw, POWER_BOX, BLUE)

    def draw_readouts(self):
        i, trip, bus = self.second, self.trip, self.selected_bus()
        soc = max(0.0, bus.target_soc
                  - trip.used_kwh[i] / bus.battery_kwh * 100)
        power = trip.power_kw[i]
        items = (("Time", f"{i // 60}:{i % 60:02}", TEXT),
                 ("Distance", f"{trip.distance_m[i] / 1000:.1f} km", TEXT),
                 ("Speed", f"{trip.speed_kmh[i]:.0f} km/h", TEXT),
                 ("Power", f"{power:.0f} kW", GREEN if power < 0 else TEXT),
                 ("Battery", f"{soc:.1f} %", RED if soc < 10 else TEXT))
        for column, (label, value, color) in enumerate(items):
            x = LEFT + column * 175
            self.canvas.create_text(x, 20, text=label, anchor="w", fill=MUTED)
            self.canvas.create_text(x, 44, text=value, anchor="w", fill=color,
                                    font=("TkDefaultFont", 17, "bold"))

    def draw_road(self):
        self.canvas.create_line(LEFT, ROAD_Y, RIGHT, ROAD_Y, fill="#8a959c",
                                width=5)
        for stop in range(self.route.stops + 1):
            x = LEFT + (RIGHT - LEFT) * stop / self.route.stops
            self.canvas.create_oval(x - 3, ROAD_Y - 3, x + 3, ROAD_Y + 3,
                                    fill="#ffffff", outline=TEXT)
        share = self.trip.distance_m[self.second] / self.trip.distance_m[-1]
        x = LEFT + (RIGHT - LEFT) * share
        top = ROAD_Y - 30
        self.canvas.create_rectangle(x - 27, top, x + 27, ROAD_Y - 7,
                                     fill=ORANGE, outline="")
        for window in range(4):
            left = x - 22 + window * 12
            self.canvas.create_rectangle(left, top + 4, left + 8, top + 12,
                                         fill="#fff8f0", outline="")
        for wheel in (x - 15, x + 15):
            self.canvas.create_oval(wheel - 5, ROAD_Y - 12, wheel + 5,
                                    ROAD_Y - 2, fill=TEXT, outline="")

    def draw_chart(self, title, values, box, color):
        """Draw the values up to the current second."""
        top, bottom = box
        low, high = min(0, min(values)), max(values)

        def y(value):
            return bottom - (value - low) / (high - low) * (bottom - top)

        self.canvas.create_text(LEFT, top - 14, text=title, anchor="w",
                                fill=MUTED)
        for value in {low, 0, high}:
            self.canvas.create_line(LEFT, y(value), RIGHT, y(value), fill=GRID)
            self.canvas.create_text(LEFT - 8, y(value), text=f"{value:.0f}",
                                    anchor="e", fill=MUTED)
        step = max(1, len(values) // CHART_POINTS)
        points = []
        for i in range(0, self.second + 1, step):
            points += [LEFT + (RIGHT - LEFT) * i / (len(values) - 1),
                       y(values[i])]
        if len(points) >= 4:
            self.canvas.create_line(*points, fill=color)
