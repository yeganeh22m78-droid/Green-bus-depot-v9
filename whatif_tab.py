"""The "What if" tab: change the depot and see if the buses still leave."""

import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from theme import (BLUE, DARK_ORANGE, GREEN, GRID, MUTED, PAPER, RED, TEXT)
from whatif import Lab, Question

WIDTH, HEIGHT = 940, 430
LEFT, RIGHT, TOP, BOTTOM = 70, WIDTH - 150, 40, HEIGHT - 60
POLL_MS = 60
LINES = (("urgent", "Urgent, Smart", DARK_ORANGE), ("equal", "Equal", BLUE))


class WhatIfTab:
    def __init__(self, parent, get_depot):
        """get_depot() returns (buses, co2, price) of the depot tab."""
        self.parent = parent
        self.get_depot = get_depot
        self.job = 0                    # number of the newest calculation

        row = ttk.Frame(parent)
        row.pack(fill="x")
        self.inputs = {}
        for key, label, value in (("buses", "Buses", "30"),
                                  ("temperature", "Temperature (°C)", "-20"),
                                  ("km", "Km per bus and day", "90"),
                                  ("kw", "Depot power (kW)", "600")):
            ttk.Label(row, text=label).pack(side="left", padx=(0, 4))
            self.inputs[key] = tk.StringVar(value=value)
            entry = ttk.Entry(row, textvariable=self.inputs[key], width=6)
            entry.pack(side="left", padx=(0, 14))
            entry.bind("<Return>", lambda event: self.ask())
        self.button = ttk.Button(row, text="What happens?", command=self.ask)
        self.button.pack(side="left")
        self.status = ttk.Label(row)
        self.status.pack(side="left", padx=12)

        self.banner = tk.Label(parent, anchor="w", padx=10, pady=8, bg=PAPER,
                               fg=TEXT, font=("TkDefaultFont", 12, "bold"),
                               text="Imagine a depot and press the button.")
        self.banner.pack(fill="x", pady=(10, 0))
        self.details = ttk.Label(parent, justify="left")
        self.details.pack(anchor="w", pady=(8, 0))
        self.canvas = tk.Canvas(parent, width=WIDTH, height=HEIGHT, bg=PAPER,
                                highlightthickness=0)
        self.canvas.pack(pady=(10, 0))

    # --- Calculating in the background --------------------------------------

    def ask(self):
        try:
            question = Question(int(self.inputs["buses"].get()),
                                float(self.inputs["temperature"].get()),
                                float(self.inputs["km"].get()),
                                float(self.inputs["kw"].get()))
        except ValueError as error:
            text = str(error)
            if "convert" in text or "literal" in text:
                text = "All settings must be numbers"
            messagebox.showerror("Check the settings", text)
            return

        # Hundreds of nights are simulated, so a worker thread does it. It
        # never touches the window. The queue brings the results back.
        self.job += 1
        self.button.config(state="disabled")
        results = queue.Queue()
        lab = Lab(*self.get_depot())
        threading.Thread(target=self.work, args=(lab, question, results),
                         daemon=True).start()
        self.poll(self.job, question, results)

    @staticmethod
    def work(lab, question, results):
        try:
            answer = lab.answer(
                question, lambda percent: results.put(("progress", percent)))
            results.put(("done", answer))
        except Exception as error:     # show every problem in the window
            results.put(("error", str(error)))

    def poll(self, job, question, results):
        try:
            while True:
                kind, value = results.get_nowait()
                if kind == "progress":
                    self.status.config(text=f"Calculating ... {value} %")
                    continue
                self.status.config(text="")
                self.button.config(state="normal")
                if kind == "done":
                    self.show(question, value)
                else:
                    messagebox.showerror("Calculation failed", value)
                return
        except queue.Empty:
            self.parent.after(POLL_MS, self.poll, job, question, results)

    # --- Showing the answer -------------------------------------------------

    def show(self, question, answer):
        self.canvas.delete("all")
        if answer.arrival_soc < 0:
            self.show_banner("NO. The batteries are empty before the day "
                             "is over.", RED)
            self.details.config(text="Try fewer kilometres per day.")
            return

        ready, most = answer.on_time["urgent"], answer.most_buses
        if ready == question.buses:
            self.show_banner(f"YES. All {ready} buses leave on time.", GREEN)
        else:
            self.show_banner(
                f"NO. Only {ready} of {question.buses} buses are ready. "
                f"With equal sharing only {answer.on_time['equal']}.", RED)
        needed = (f"{answer.needed_kw:.0f} kW" if answer.needed_kw
                  else "more time, not more power")
        self.details.config(text=(
            f"The buses return with {answer.arrival_soc:.0f} % battery.   "
            f"This fleet needs at least: {needed}.\n"
            f"Largest fleet with {question.depot_kw:.0f} kW:   "
            f"{most['urgent']} buses if the most urgent bus is first,   "
            f"{most['equal']} buses if the power is shared equally."))
        self.draw_chart(question, answer)

    def show_banner(self, text, color):
        self.banner.config(text=text, bg=color, fg=PAPER)

    def draw_chart(self, question, answer):
        canvas = self.canvas
        largest = answer.curve["urgent"][-1][0]
        step = 5 if largest <= 40 else 10 if largest <= 90 else 25
        top_value = (largest // step + 1) * step

        def xy(fleet, ready):
            return (LEFT + fleet / top_value * (RIGHT - LEFT),
                    BOTTOM - ready / top_value * (BOTTOM - TOP))

        canvas.create_text(LEFT, 18, anchor="w", fill=MUTED,
                           text="Buses ready in the morning")
        canvas.create_text((LEFT + RIGHT) / 2, BOTTOM + 38, fill=MUTED,
                           text="Buses in the fleet")
        for value in range(0, top_value + 1, step):
            x, y = xy(0, value)
            canvas.create_line(x, y, RIGHT, y, fill=GRID)
            canvas.create_text(x - 8, y, text=value, anchor="e", fill=MUTED)
            canvas.create_text(xy(value, 0)[0], BOTTOM + 14, text=value,
                               fill=MUTED)
        canvas.create_line(*xy(0, 0), *xy(top_value, top_value), fill=MUTED,
                           dash=(4, 4))
        canvas.create_text(RIGHT + 10, xy(0, top_value)[1], anchor="w",
                           text="everybody ready", fill=MUTED)

        for name, label, color in LINES:
            points = [xy(*point) for point in answer.curve[name]]
            canvas.create_line(*[v for point in points for v in point],
                               fill=color, width=3)
            canvas.create_text(points[-1][0] + 10, points[-1][1], text=label,
                               anchor="w", fill=color)

        ready = answer.on_time["urgent"]
        for name, _, color in LINES:
            x, y = xy(question.buses, answer.on_time[name])
            canvas.create_oval(x - 7, y - 7, x + 7, y + 7, outline=color,
                               fill=PAPER, width=3)
            if name == "urgent" or answer.on_time[name] != ready:
                canvas.create_text(x, y - 18 if name == "urgent" else y + 18,
                                   text=answer.on_time[name],
                                   fill=color,
                                   font=("TkDefaultFont", 11, "bold"))
