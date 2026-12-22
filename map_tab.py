"""The "Live map" tab: the lines, a simulated bus and the real buses."""

import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import geo
import live
from map_views import OfflineMap, OnlineMap, online_problem
from theme import GREEN, MUTED, PAPER, RED, TEXT
from tracker import Tracker

FRAME_MS = 50
FIRST_LINE = "1K"
LIVE_MS = 5000                    # ask for new positions this often
POLL_MS = 100
SPEEDS = {"Slow": 5, "Normal": 15, "Fast": 60}   # seconds per picture



def ask_login(parent):
    """Ask for the Waltti login. It stays in memory until the app closes."""
    window = tk.Toplevel(parent)
    window.title("Waltti open data")
    window.configure(padx=14, pady=12)
    window.transient(parent.winfo_toplevel())
    ttk.Label(window, justify="left", text=(
        "Real positions need a free account:\n"
        "opendata.waltti.fi/getting-started\n\n"
        "The login is not saved to a file.")).pack(anchor="w")
    values = []
    for label, sign in (("Client ID", ""), ("Client secret", "*")):
        ttk.Label(window, text=label).pack(anchor="w", pady=(8, 2))
        values.append(tk.StringVar())
        ttk.Entry(window, textvariable=values[-1], show=sign, width=44).pack()
    answer = ["", ""]

    def connect():
        answer[:] = [value.get().strip() for value in values]
        window.destroy()

    ttk.Button(window, text="Connect", command=connect).pack(pady=(12, 0))
    window.bind("<Return>", lambda event: connect())
    window.wait_visibility()
    window.grab_set()
    window.wait_window()
    return tuple(answer)


class MapTab:
    def __init__(self, parent, get_buses):
        self.parent = parent
        self.get_buses = get_buses
        self.lines = geo.load_lines()
        self.line_names = {route_id: number
                           for number, line in self.lines.items()
                           for route_id in line.route_ids}
        self.login = live.saved_login()
        self.live_job = 0           # number of the newest live connection
        self.live_timer = None
        self.chargers = geo.load_chargers()
        self.timer = None
        self.live_buses = []
        self.shown_events = 0

        self.build_controls()
        self.banner = tk.Label(parent, anchor="w", padx=10, pady=6,
                               font=("TkDefaultFont", 11, "bold"))
        self.banner.pack(fill="x", pady=(8, 0))
        self.body = ttk.Frame(parent)
        self.body.pack(pady=(8, 0))
        self.build_side_panel()
        self.maps = {"offline": OfflineMap(self.body, self.lines)}
        self.view = self.maps["offline"]
        self.view.widget.pack(side="left")
        self.restart()

    # --- Building the tab ---------------------------------------------------

    def build_controls(self):
        row = ttk.Frame(self.parent)
        row.pack(fill="x")
        self.map_choice = tk.StringVar(value="offline")
        for value in ("offline", "online"):
            ttk.Radiobutton(row, text=f"{value.capitalize()} map", value=value,
                            variable=self.map_choice,
                            command=self.change_map).pack(side="left",
                                                          padx=(0, 8))
        ttk.Label(row, text="Line").pack(side="left", padx=(12, 4))
        self.line_box = ttk.Combobox(row, width=30, state="readonly", values=[
            f"{number}  {line.name}" for number, line in self.lines.items()])
        self.line_box.current(list(self.lines).index(FIRST_LINE))
        self.line_box.pack(side="left")
        self.line_box.bind("<<ComboboxSelected>>",
                           lambda event: self.change_line())
        self.all_lines = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Show all lines", variable=self.all_lines,
                        command=self.redraw).pack(side="left", padx=12)
        self.live_on = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Real buses now", variable=self.live_on,
                        command=self.toggle_live).pack(side="left")
        self.live_text = ttk.Label(row)
        self.live_text.pack(side="left", padx=8)

        row = ttk.Frame(self.parent)
        row.pack(fill="x", pady=(8, 0))
        self.inputs = {}
        for key, label, value in (("soc", "Battery (%)", "45"),
                                  ("alert", "Alert below (%)", "30"),
                                  ("temperature", "Temperature (°C)", "-5")):
            ttk.Label(row, text=label).pack(side="left", padx=(12, 4))
            self.inputs[key] = tk.StringVar(value=value)
            entry = ttk.Entry(row, textvariable=self.inputs[key], width=5)
            entry.pack(side="left")
            entry.bind("<Return>", lambda event: self.start())
        self.auto_charge = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Charge automatically",
                        variable=self.auto_charge,
                        command=self.change_rules).pack(side="left", padx=12)
        self.use_public = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Public chargers too",
                        variable=self.use_public,
                        command=self.change_rules).pack(side="left")

        self.play_button = ttk.Button(row, text="Start", width=8,
                                      command=self.toggle)
        self.play_button.pack(side="right")
        ttk.Button(row, text="Restart", command=self.start).pack(
            side="right", padx=6)
        self.speed = tk.StringVar(value="Normal")
        ttk.Combobox(row, textvariable=self.speed, values=list(SPEEDS),
                     width=8, state="readonly").pack(side="right")

    def build_side_panel(self):
        side = ttk.Frame(self.body)
        side.pack(side="right", fill="y", padx=(10, 0))
        self.status = tk.Label(side, justify="left", anchor="nw", bg=PAPER,
                               fg=TEXT, padx=10, pady=8, width=44, height=6)
        self.status.pack(fill="x")
        ttk.Label(side, text="Kempower chargers").pack(anchor="w",
                                                       pady=(10, 4))
        self.table = ttk.Treeview(side, columns=("name", "km", "reach"),
                                  show="headings", selectmode="none",
                                  height=len(self.chargers))
        for key, title, width in (("name", "Place", 190), ("km", "km", 50),
                                  ("reach", "In reach", 80)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width,
                              anchor="w" if key == "name" else "center")
        self.table.tag_configure("bus", foreground=GREEN)
        self.table.pack(fill="x")
        tk.Label(side, justify="left", anchor="w", fg=MUTED,
                 bg=ttk.Style().lookup(".", "background"),
                 text="Green: made for buses.\nOthers are public. Nobody has "
                      "confirmed that a\nbus fits there.").pack(
            anchor="w", pady=(4, 8))
        self.log = tk.Text(side, width=40, height=8, bg=PAPER, fg=TEXT,
                           relief="flat", padx=10, pady=8, wrap="word",
                           font="TkDefaultFont", state="disabled")
        self.log.tag_configure("alert", foreground=RED)
        self.log.pack(fill="both", expand=True)

    # --- Actions ------------------------------------------------------------

    def restart(self):
        """Create a new trip. Returns False if a setting is wrong."""
        self.pause()
        try:
            values = {key: float(variable.get())
                      for key, variable in self.inputs.items()}
        except ValueError:
            messagebox.showerror("Check the settings",
                                 "All settings must be numbers")
            return False
        try:
            self.tracker = Tracker(
                self.line, self.chargers, self.get_buses()[0], values["soc"],
                values["alert"], values["temperature"],
                use_public=self.use_public.get(),
                auto_charge=self.auto_charge.get())
        except ValueError as error:
            messagebox.showerror("Check the settings", str(error))
            return False
        self.shown_events = 0
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        self.redraw()
        self.update_panel()
        return True

    def start(self):
        if self.restart():
            self.play()

    def toggle(self):
        if self.timer is None:
            self.play()
        else:
            self.pause()

    def play(self):
        self.play_button.config(text="Pause")
        self.timer = self.parent.after(FRAME_MS, self.next_frame)

    def pause(self):
        if self.timer is not None:
            self.parent.after_cancel(self.timer)
            self.timer = None
        self.play_button.config(text="Start")

    def next_frame(self):
        self.tracker.step(SPEEDS[self.speed.get()])
        self.view.move(self.tracker)
        self.update_panel()
        if self.tracker.state == "empty":
            self.pause()
        else:
            self.timer = self.parent.after(FRAME_MS, self.next_frame)

    def change_rules(self):
        """The two check boxes also work while the bus is driving."""
        self.tracker.auto_charge = self.auto_charge.get()
        self.tracker.use_public = self.use_public.get()
        self.update_panel()

    def change_map(self):
        choice = self.map_choice.get()
        if choice == "online":
            problem = online_problem()
            if problem:
                messagebox.showinfo("Online map", problem)
                self.map_choice.set("offline")
                choice = "offline"
        if choice not in self.maps:
            self.maps[choice] = OnlineMap(self.body, self.lines)
        self.view.widget.pack_forget()
        self.view = self.maps[choice]
        self.view.widget.pack(side="left")
        self.view.live_buses = self.live_buses
        self.redraw()

    @property
    def line(self):
        """The line that is chosen in the list."""
        return list(self.lines.values())[self.line_box.current()]

    def change_line(self):
        self.view.fit(self.line.points)
        self.restart()

    def redraw(self):
        self.view.show_lines = self.all_lines.get()
        self.view.show(self.tracker)

    # --- Real buses ---------------------------------------------------------

    def toggle_live(self):
        self.stop_live()
        if not self.live_on.get():
            return
        if not all(self.login):
            self.login = ask_login(self.parent)
        if not all(self.login):
            self.live_on.set(False)
            return
        self.live_text.config(text="Connecting ...")
        self.ask_live()

    def stop_live(self):
        self.live_job += 1          # answers of older jobs are ignored
        if self.live_timer is not None:
            self.parent.after_cancel(self.live_timer)
            self.live_timer = None
        self.live_text.config(text="")
        self.show_live([])

    def show_live(self, buses):
        self.live_buses = buses
        self.view.show_live(buses)

    def ask_live(self):
        """Download in a worker thread, so that the window does not freeze."""
        answers = queue.Queue()
        login = self.login

        def work():
            try:
                answers.put(live.decode(live.fetch(*login), self.line_names))
            except live.LiveError as error:
                answers.put(error)

        threading.Thread(target=work, daemon=True).start()
        self.poll_live(self.live_job, answers)

    def poll_live(self, job, answers):
        if job != self.live_job:
            return
        try:
            answer = answers.get_nowait()
        except queue.Empty:
            self.live_timer = self.parent.after(POLL_MS, self.poll_live, job,
                                                answers)
            return
        if isinstance(answer, live.LiveError):
            self.live_on.set(False)
            self.stop_live()
            self.login = live.saved_login()     # ask again next time
            messagebox.showerror("Real buses", str(answer))
            return
        self.show_live(answer)
        self.live_text.config(text=f"{len(answer)} buses on the road")
        self.live_timer = self.parent.after(LIVE_MS, self.ask_live)

    # --- Showing the state --------------------------------------------------

    def update_panel(self):
        t = self.tracker
        self.status.config(text=(
            f"Line {list(self.lines)[self.line_box.current()]}, {t.clock}\n"
            f"State: {t.state}\n"
            f"Battery: {t.soc:.1f} %\n"
            f"Speed: {t.speed_kmh:.0f} km/h\n"
            f"Power: {t.power_kw:.0f} kW"
            + ("  (charging)" if t.power_kw < 0 else "")))
        self.show_banner()

        self.table.delete(*self.table.get_children())
        for charger in sorted(t.chargers, key=t.road_km):
            values = (charger.name, f"{t.road_km(charger):.1f}",
                      "yes" if t.can_reach(charger) else "NO")
            if t.charger and charger is not t.charger:
                values = (charger.name, "-", "-")   # already chose one
            self.table.insert("", "end", values=values,
                              tags=("bus",) if charger.for_buses else ())

        self.log.config(state="normal")
        for clock, text, alert in t.events[self.shown_events:]:
            self.log.insert("end", f"{clock}  {text}\n",
                            "alert" if alert else ())
            if alert:
                self.parent.bell()
        self.shown_events = len(t.events)
        self.log.see("end")
        self.log.config(state="disabled")

    def show_banner(self):
        t = self.tracker
        if t.state == "empty":
            text, color = "BATTERY EMPTY. The bus has stopped.", RED
        elif t.state == "charging":
            text = f"Charging at {t.charger.name}: {t.soc:.0f} %"
            color = GREEN
        elif t.low:
            place = t.charger or t.best_charger()
            text = f"LOW BATTERY: {t.soc:.0f} %.  "
            text += (f"Charge at {place.name}, {t.road_km(place):.1f} km away"
                     if place else "No charger in reach!")
            color = RED
        else:
            text, color = f"Battery OK: {t.soc:.0f} %", GREEN
        self.banner.config(text=text, bg=color, fg=PAPER)
