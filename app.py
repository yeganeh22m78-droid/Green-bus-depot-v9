"""Desktop window for the Green Bus Depot Planner. Run: python app.py"""

import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import costs
import history
import model
import planner
import theme
import watch
from map_tab import MapTab
from theme import (BAD, FAULT, GOOD, GRID, LOAD, PARKED, POWER_COLORS, RED,
                   TEXT)
from vehicle_tab import VehicleTab
from whatif_tab import WhatIfTab

LEFT, TOP = 104, 84              # space for bus names and the two top rows
SLOT_WIDTH = 13
MAX_ROW_HEIGHT, MIN_ROW_HEIGHT = 27, 15
ROWS_HEIGHT = 280                # shared by all buses
LOAD_HEIGHT = 56                 # height of the depot load chart
FRAME_MS = 220                   # each slot is shown this long when playing


def mix(start, end, share):
    """Return a colour between start (share 0) and end (share 1)."""
    return "#" + "".join(f"{round(a + (b - a) * share):02x}"
                         for a, b in zip(start, end))


def slot_x(slot):
    return LEFT + slot * SLOT_WIDTH


class App:
    """The main window. Its tabs share one list of buses."""

    def __init__(self, root):
        root.title("Green Bus Depot Planner")
        root.configure(padx=10, pady=10)
        theme.apply(root)
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True)
        depot = ttk.Frame(tabs, padding=12)
        drive = ttk.Frame(tabs, padding=12)
        tabs.add(depot, text="Charge at the depot")
        live = ttk.Frame(tabs, padding=12)
        tabs.add(drive, text="Drive a bus")
        what_if = ttk.Frame(tabs, padding=12)
        tabs.add(live, text="Live map")
        tabs.add(what_if, text="What if")

        def receive_buses(buses):
            self.depot.use_buses(buses)
            tabs.select(depot)

        self.depot = DepotTab(depot)
        self.vehicle = VehicleTab(drive, lambda: self.depot.buses,
                                  receive_buses)
        self.map = MapTab(live, lambda: self.depot.buses)
        self.what_if = WhatIfTab(what_if, lambda: (
            self.depot.buses, self.depot.co2, self.depot.price))
        self.depot.on_new_buses = self.vehicle.refresh_buses


class DepotTab:
    def __init__(self, root):
        self.root = root
        self.on_new_buses = lambda: None   # set by App
        self.buses = model.load_buses(model.BUS_FILE)
        self.co2, self.price = model.load_night(model.NIGHT_FILE)
        self.scenario = None
        self.plug = None
        self.results = {}
        self.now = model.SLOTS   # the chart shows the night up to this slot
        self.timer = None        # the next planned picture, if playing

        self.build_controls()
        self.build_fault_controls()
        self.build_table()
        self.build_night_view()
        self.run()

    # --- Building the window -----------------------------------------------

    def build_controls(self):
        row = ttk.Frame(self.root)
        row.pack(fill="x")
        ttk.Button(row, text="Open bus list", command=self.open_buses).pack(
            side="left")
        ttk.Button(row, text="Load Fingrid CO2", command=self.open_co2).pack(
            side="left", padx=(6, 0))
        ttk.Label(row, text="Depot power (kW)").pack(side="left", padx=(14, 4))
        self.power_text = tk.StringVar(value=str(planner.DEFAULT_DEPOT_KW))
        self.add_entry(row, self.power_text)

        ttk.Label(row, text="Cheapest").pack(side="left", padx=(18, 4))
        self.clean_weight = tk.DoubleVar(value=0.5)
        slider = ttk.Scale(row, variable=self.clean_weight, length=130)
        slider.pack(side="left")
        slider.bind("<ButtonRelease-1>", lambda event: self.run())
        slider.bind("<KeyRelease>", lambda event: self.run())
        ttk.Label(row, text="Cleanest").pack(side="left", padx=(4, 0))
        ttk.Label(row, text="Safety margin (min)").pack(side="left",
                                                        padx=(16, 4))
        self.margin_text = tk.StringVar(value=str(
            planner.DEFAULT_SAFETY_SLOTS * model.SLOT_MINUTES))
        self.add_entry(row, self.margin_text)

        ttk.Button(row, text="History", command=self.show_history).pack(
            side="right")
        ttk.Button(row, text="Costs", command=self.show_costs).pack(
            side="right", padx=(6, 0))
        ttk.Button(row, text="Save result", command=self.save).pack(
            side="right", padx=6)
        ttk.Button(row, text="Plan", command=self.run).pack(
            side="right", padx=(12, 0))

    def build_fault_controls(self):
        row = ttk.Frame(self.root)
        row.pack(fill="x", pady=(8, 0))
        self.fault_on = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Simulate a power fault",
                        variable=self.fault_on, command=self.run).pack(
            side="left")
        self.fault_start = tk.StringVar(value="01:00")
        self.fault_end = tk.StringVar(value="04:00")
        self.fault_left = tk.StringVar(value="50")
        for label, variable in (("from", self.fault_start),
                                ("to", self.fault_end),
                                ("power left (%)", self.fault_left)):
            ttk.Label(row, text=label).pack(side="left", padx=(12, 4))
            self.add_entry(row, variable)

        self.plug_on = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Loose plug on", variable=self.plug_on,
                        command=self.run).pack(side="left", padx=(36, 4))
        self.plug_bus = tk.StringVar()
        self.plug_box = ttk.Combobox(row, textvariable=self.plug_bus, width=9,
                                     state="readonly")
        self.plug_box.pack(side="left")
        self.plug_box.bind("<<ComboboxSelected>>", lambda event: self.run())
        self.monitoring = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Monitoring", variable=self.monitoring,
                        command=self.run).pack(side="left", padx=(12, 0))
        ttk.Button(row, text="Play the night", command=self.play).pack(
            side="right")

    def build_night_view(self):
        """The chart, with the list of events next to it."""
        row = ttk.Frame(self.root)
        row.pack(pady=(10, 0))
        self.canvas = tk.Canvas(row, bg=theme.PAPER, highlightthickness=0)
        self.canvas.pack(side="left")
        self.log = tk.Text(row, width=34, bg=theme.PAPER, fg=TEXT,
                           relief="flat", padx=10, pady=8, wrap="word",
                           font="TkDefaultFont", state="disabled")
        self.log.tag_configure("alert", foreground=RED)
        self.log.pack(side="left", fill="y", padx=(8, 0))

    def add_entry(self, parent, variable):
        entry = ttk.Entry(parent, textvariable=variable, width=6)
        entry.pack(side="left")
        entry.bind("<Return>", lambda event: self.run())

    def build_table(self):
        columns = {"strategy": "Strategy", "on_time": "Buses on time",
                   "energy": "Energy (kWh)", "co2": "CO2 (kg)",
                   "cost": "Cost (EUR)"}
        self.table = ttk.Treeview(self.root, columns=list(columns),
                                  show="headings", height=4,
                                  selectmode="browse")
        for key, title in columns.items():
            self.table.heading(key, text=title)
            self.table.column(key, width=150, anchor="center")
        self.table.pack(fill="x", pady=(10, 0))
        self.table.bind("<<TreeviewSelect>>", lambda event: self.show_all())

    # --- Actions -----------------------------------------------------------

    def open_buses(self):
        path = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        try:
            buses = model.load_buses(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not read the bus list", str(error))
            return
        self.use_buses(buses)

    def open_co2(self):
        path = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
        if not path:
            return
        try:
            self.co2 = model.load_fingrid_co2(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not read the CO2 file", str(error))
            return
        self.run()

    def use_buses(self, buses):
        self.buses = buses
        self.run()
        self.on_new_buses()

    def read_scenario(self):
        """Build a scenario from the window. Raises ValueError if invalid."""
        try:
            depot_kw = float(self.power_text.get())
            power_left = float(self.fault_left.get()) / 100
            margin = float(self.margin_text.get())
        except ValueError:
            raise ValueError("Power values must be numbers") from None
        if not 0 < depot_kw <= 10_000:
            raise ValueError("Depot power must be between 1 and 10000 kW")
        if not 0 <= margin <= 240 or margin % model.SLOT_MINUTES:
            raise ValueError("The safety margin must be 0, 15, 30 ... 240 "
                             "minutes")
        fault = None
        if self.fault_on.get():
            fault = model.Fault(model.time_to_slot(self.fault_start.get()),
                                model.time_to_slot(self.fault_end.get()),
                                power_left)
        self.plug = None
        if self.plug_on.get():
            self.plug = watch.LoosePlug(self.plug_bus.get(),
                                        self.monitoring.get())
        return model.Scenario(watch.apply_plug(self.buses, self.plug),
                              depot_kw, self.co2, self.price,
                              self.clean_weight.get(), fault,
                              int(margin) // model.SLOT_MINUTES)

    def run(self):
        self.stop()
        names = [bus.name for bus in self.buses]
        self.plug_box["values"] = names
        if self.plug_bus.get() not in names:
            self.plug_bus.set(names[0])
        try:
            scenario = self.read_scenario()
        except ValueError as error:
            messagebox.showerror("Check the settings", str(error))
            return

        self.scenario = scenario
        selected = self.table.selection()
        self.results = {result.strategy: result
                        for result in planner.compare(scenario)}
        self.table.delete(*self.table.get_children())
        for name, r in self.results.items():
            self.table.insert("", "end", iid=name, values=(
                name.capitalize(), f"{sum(r.on_time)} of {len(self.buses)}",
                f"{r.total_kwh:.0f}", f"{r.co2_kg:.1f}", f"{r.cost_eur:.2f}"))
        # Selecting a row also draws its chart.
        self.table.selection_set(selected or ("smart",))

    def save(self):
        try:
            history.save(self.scenario, self.results.values(),
                         self.plug.describe() if self.plug else None)
        except sqlite3.Error as error:
            messagebox.showerror("Could not save", str(error))
            return
        messagebox.showinfo("Saved", "The night was added to the history.")

    def show_costs(self):
        """Show what every bus costs with the selected strategy."""
        selected = self.table.selection()
        if not selected:
            return
        rows = costs.report(self.buses, self.results[selected[0]])
        window = tk.Toplevel(self.root)
        window.title(f"Costs, {selected[0]} strategy")
        table = ttk.Treeview(window, columns=costs.COLUMNS, show="headings",
                             height=min(len(rows), 20))
        for title in costs.COLUMNS:
            table.heading(title, text=title)
            table.column(title, width=115, anchor="center")
        for row in rows:
            table.insert("", "end", values=row)
        table.pack(fill="both", expand=True)

        def export():
            path = filedialog.asksaveasfilename(
                parent=window, defaultextension=".csv",
                filetypes=[("CSV files", "*.csv")])
            if not path:
                return
            try:
                costs.export(rows, path)
            except OSError as error:
                messagebox.showerror("Could not save", str(error),
                                     parent=window)

        ttk.Button(window, text="Export CSV", command=export).pack(pady=8)

    def show_history(self):
        try:
            rows = history.load()
        except sqlite3.Error as error:
            messagebox.showerror("Could not read the history", str(error))
            return
        window = tk.Toplevel(self.root)
        window.title("Saved nights")
        titles = ("Saved", "Depot kW", "Clean weight", "Notes", "Strategy",
                  "On time", "CO2 kg", "Cost EUR")
        table = ttk.Treeview(window, columns=titles, show="headings",
                             height=15)
        for title in titles:
            table.heading(title, text=title)
            table.column(title, width={"Saved": 150, "Notes": 380}.get(title, 95),
                         anchor="center")
        for saved, kw, weight, fault, strategy, on_time, co2, cost in rows:
            table.insert("", "end", values=(
                saved, f"{kw:.0f}", f"{weight:.0%}", fault,
                strategy.capitalize(), on_time, f"{co2:.1f}", f"{cost:.2f}"))
        scrollbar = ttk.Scrollbar(window, command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    # --- Playing the night --------------------------------------------------

    def play(self):
        self.stop()
        self.now = 0
        self.next_frame()

    def next_frame(self):
        self.draw()
        if self.now >= model.SLOTS:
            self.timer = None
            return
        self.now += 1
        self.timer = self.root.after(FRAME_MS, self.next_frame)

    def stop(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def show_all(self):
        """Show the finished night, without playing it."""
        self.stop()
        self.now = model.SLOTS
        self.draw()

    # --- Drawing -----------------------------------------------------------

    def draw(self):
        selected = self.table.selection()
        if not selected:
            return
        result = self.results[selected[0]]
        self.row_height = max(MIN_ROW_HEIGHT, min(
            MAX_ROW_HEIGHT, ROWS_HEIGHT // len(self.buses)))
        rows_bottom = TOP + len(self.buses) * self.row_height
        load_bottom = rows_bottom + 14 + LOAD_HEIGHT
        self.canvas.delete("all")
        self.canvas.config(width=slot_x(model.SLOTS) + 116,
                           height=load_bottom + 56)

        self.draw_values(12, "CO2 g/kWh", self.co2)
        self.draw_values(42, "Price c/kWh", self.price)
        self.draw_fault(TOP, load_bottom)
        for row, bus in enumerate(self.buses):
            self.draw_bus(row, bus, result)
        self.draw_load(load_bottom, result)
        self.draw_time_axis(load_bottom)
        self.draw_legend(load_bottom + 40)
        if self.now < model.SLOTS:
            self.draw_clock(load_bottom)
        self.write_log(result)

    def draw_values(self, top, label, values):
        """Draw one coloured row with a number for every hour."""
        self.canvas.create_text(LEFT - 8, top + 12, text=label, anchor="e",
                                fill=TEXT)
        shares = model.scale(values)
        for slot in range(0, model.SLOTS, model.SLOTS_PER_HOUR):
            x, end = slot_x(slot), slot_x(slot + model.SLOTS_PER_HOUR)
            self.canvas.create_rectangle(
                x, top, end, top + 24, outline="",
                fill=mix(GOOD, BAD, shares[slot]))
            self.canvas.create_text(
                (x + end) / 2, top + 12, text=f"{values[slot]:g}",
                fill="white" if shares[slot] > 0.5 else TEXT)

    def draw_fault(self, top, bottom):
        fault = self.scenario.fault
        if fault:
            self.canvas.create_rectangle(
                slot_x(fault.start), top, slot_x(fault.end), bottom,
                fill=FAULT, outline="")

    def draw_bus(self, row, bus, result):
        top = TOP + row * self.row_height
        middle = top + self.row_height / 2
        self.canvas.create_text(LEFT - 8, middle, text=bus.name, anchor="e",
                                fill=TEXT)
        self.canvas.create_rectangle(
            slot_x(bus.arrival), top + 2, slot_x(bus.departure),
            top + self.row_height - 2, fill=PARKED, outline="")
        if self.plug and self.plug.bus_name == bus.name:
            self.draw_loose_plug(bus, top)
        for slot, power in enumerate(result.power[:self.now]):
            if power[row] > planner.EPSILON:
                level = min(int(power[row] / bus.max_kw * len(POWER_COLORS)),
                            len(POWER_COLORS) - 1)
                self.canvas.create_rectangle(
                    slot_x(slot), top + 2, slot_x(slot + 1) - 1,
                    top + self.row_height - 2, fill=POWER_COLORS[level],
                    outline="")

        self.draw_battery(row, bus, result, middle)

    def draw_battery(self, row, bus, result, y):
        """Write the battery level at this moment of the night."""
        if self.now < bus.arrival:
            return
        charged = sum(power[row] for power in result.power[:self.now])
        soc = bus.soc_after(charged * model.SLOT_HOURS)
        late = self.now >= bus.departure and not result.on_time[row]
        self.canvas.create_text(
            slot_x(model.SLOTS) + 8, y, anchor="w",
            text=f"{soc:.0f} % of {bus.target_soc:.0f} %" if late
            else f"{soc:.0f} %",
            fill=RED if late else TEXT)

    def draw_loose_plug(self, bus, top):
        end = min(self.plug.connected_from(bus), self.now)
        if end <= bus.arrival:
            return
        self.canvas.create_rectangle(
            slot_x(bus.arrival), top + 2, slot_x(end), top + self.row_height - 2,
            fill="", outline=RED, width=2)
        if end - bus.arrival > 8:
            self.canvas.create_text(
                slot_x(bus.arrival) + 8, top + self.row_height / 2, anchor="w",
                text="not connected", fill=RED)

    def draw_clock(self, bottom):
        x = slot_x(self.now)
        self.canvas.create_line(x, TOP - 10, x, bottom, fill=TEXT, width=2)
        self.canvas.create_text(x, TOP - 5, text=model.slot_to_time(self.now),
                                fill=TEXT, anchor="w" if self.now < 4
                                else "e", font=("TkDefaultFont", 10, "bold"))

    def write_log(self, result):
        """List the events up to this moment. The newest one is visible."""
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        for event in watch.night_events(self.buses, result,
                                        self.scenario.fault, self.plug):
            if event.slot <= self.now:
                self.log.insert("end", watch.format_event(event) + "\n",
                                "alert" if event.alert else ())
        self.log.see("end")
        self.log.config(state="disabled")

    def draw_load(self, bottom, result):
        """Draw the total power of the depot and its limit."""
        self.canvas.create_text(LEFT - 8, bottom - LOAD_HEIGHT / 2,
                                text="Depot load", anchor="e", fill=TEXT)
        def level(kw):
            return bottom - kw / self.scenario.depot_kw * LOAD_HEIGHT

        for slot, power in enumerate(result.power[:self.now]):
            if sum(power) > planner.EPSILON:
                self.canvas.create_rectangle(
                    slot_x(slot), level(sum(power)), slot_x(slot + 1) - 1,
                    bottom, fill=LOAD, outline="")
        # The limit is drawn last, so the bars do not hide it.
        for slot, limit in enumerate(self.scenario.capacity()):
            self.canvas.create_line(slot_x(slot), level(limit),
                                    slot_x(slot + 1), level(limit),
                                    fill=RED, width=2)

    def draw_time_axis(self, y):
        for slot in range(0, model.SLOTS + 1, 2 * model.SLOTS_PER_HOUR):
            x = slot_x(slot)
            self.canvas.create_line(x, TOP, x, y + 4, fill=GRID)
            self.canvas.create_text(x, y + 14, fill=TEXT,
                                    text=model.slot_to_time(slot))

    def draw_legend(self, y):
        x = LEFT
        for color, label in ((PARKED, "parked"),
                             (POWER_COLORS[0], "low power"),
                             (POWER_COLORS[-1], "high power"),
                             (RED, "power limit")):
            self.canvas.create_rectangle(x, y - 6, x + 14, y + 6, fill=color,
                                         outline="")
            self.canvas.create_text(x + 20, y, text=label, anchor="w",
                                    fill=TEXT)
            x += 115


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
