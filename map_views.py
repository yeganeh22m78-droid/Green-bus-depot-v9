"""Two maps with the same functions: offline (drawn) and online (tiles).

Both have show(tracker), which draws everything, and move(tracker), which
only updates the moving parts.
"""

import sys
import tkinter as tk
from math import cos, radians

import geo
from theme import (BLUE, DARK_ORANGE, GREEN, LAND, LIGHT_ORANGE, MUTED, ORANGE,
                   PAPER, RED, ROAD, TEXT, WATER)

try:
    import requests             # is installed together with tkintermapview
    import tkintermapview
except ImportError as error:    # the offline map works without them
    tkintermapview = None
    IMPORT_PROBLEM = str(error)

WIDTH, HEIGHT = 900, 560
CENTER = (60.981, 25.655)
TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
# OpenStreetMap blocks programs that do not say who they are.
USER_AGENT = "GreenBusDepotPlanner/1.0 (student project)"
OTHER_LINES = "#d9a67c"         # all lines except the chosen one
NAME_WIDTH, NAME_HEIGHT = 150, 16   # room for the name of one stop


def charger_color(charger):
    return GREEN if charger.for_buses else ORANGE


def online_problem():
    """Return why the online map cannot be used, or None if it can."""
    if tkintermapview is None:
        # The computer can have several Pythons. This names the right one.
        return ("The map package is missing in the Python that runs this app "
                f"({IMPORT_PROBLEM}).\n\nRun this in the terminal, then start "
                f'the app again:\n\n"{sys.executable}" -m pip install '
                "tkintermapview")
    try:
        answer = requests.get(TILES.format(z=12, x=2339, y=1166), timeout=6,
                              headers={"User-Agent": USER_AGENT})
    except requests.RequestException as error:
        return ("Could not reach the map server. The offline map still works."
                f"\n\n{type(error).__name__}: {error}")
    if answer.status_code != 200:
        return ("The map server refused the request (code "
                f"{answer.status_code}). The offline map still works.")
    return None


class OfflineMap:
    """Drawn from data files, so it needs no internet. Zoom with the wheel."""

    def __init__(self, parent, lines):
        self.lines = lines
        self.show_lines = True
        self.live_buses = []
        self.widget = tk.Canvas(parent, width=WIDTH, height=HEIGHT, bg=LAND,
                                highlightthickness=0)
        self.outline = geo.load_outline()
        self.center = CENTER
        self.scale = 4900           # pixels per degree of latitude
        self.start_scale = self.scale
        self.tracker = None
        self.widget.bind("<MouseWheel>",
                         lambda e: self.zoom(1.2 if e.delta > 0 else 1 / 1.2))
        self.widget.bind("<Button-4>", lambda e: self.zoom(1.2))      # Linux
        self.widget.bind("<Button-5>", lambda e: self.zoom(1 / 1.2))
        self.widget.bind("<ButtonPress-1>", self.start_drag)
        self.widget.bind("<B1-Motion>", self.drag)

    def xy(self, point):
        """Convert (latitude, longitude) to a place on the canvas."""
        x = (point[1] - self.center[1]) * self.scale * cos(radians(CENTER[0]))
        y = (self.center[0] - point[0]) * self.scale
        return WIDTH / 2 + x, HEIGHT / 2 + y

    def line_xy(self, points):
        return [value for point in points for value in self.xy(point)]

    def zoom(self, factor):
        self.scale = min(max(self.scale * factor, self.start_scale / 8),
                         self.start_scale * 8)
        self.show(self.tracker)

    def fit(self, points):
        """Move and zoom so that all these points are visible."""
        lats = [point[0] for point in points]
        lons = [point[1] for point in points]
        self.center = ((min(lats) + max(lats)) / 2,
                       (min(lons) + max(lons)) / 2)
        high = max(lats) - min(lats)
        wide = (max(lons) - min(lons)) * cos(radians(CENTER[0]))
        self.scale = min(0.85 * HEIGHT / max(high, 0.001),
                         0.7 * WIDTH / max(wide, 0.001),
                         self.start_scale * 2)

    def start_drag(self, event):
        self.last_mouse = (event.x, event.y)

    def drag(self, event):
        dx = event.x - self.last_mouse[0]
        dy = event.y - self.last_mouse[1]
        self.last_mouse = (event.x, event.y)
        self.center = (
            self.center[0] + dy / self.scale,
            self.center[1] - dx / self.scale / cos(radians(CENTER[0])))
        self.show(self.tracker)

    def show(self, tracker):
        self.tracker = tracker
        canvas = self.widget
        canvas.delete("all")
        show_all = self.scale > self.start_scale * 2
        for name, points in self.outline["lakes"].items():
            canvas.create_polygon(self.line_xy(points), fill=WATER,
                                  outline="", smooth=True)
            x = sum(p[0] for p in points) / len(points)
            y = sum(p[1] for p in points) / len(points)
            if show_all or name != "Joutjärvi":     # too small for its name
                canvas.create_text(self.xy((x, y)), text=name, fill="#5c8299")
        for name, points in self.outline["roads"].items():
            canvas.create_line(self.line_xy(points), fill=ROAD, width=5,
                               smooth=True)
            canvas.create_text(self.xy(points[len(points) // 2]), text=name,
                               fill=MUTED)
        canvas.create_line(self.line_xy(self.outline["railway"]),
                           fill="#b5aaa0", width=2, dash=(8, 4), smooth=True)

        if self.show_lines:
            for line in self.lines.values():
                canvas.create_line(self.line_xy(line.points),
                                   fill=OTHER_LINES, width=2)
        canvas.create_line(self.line_xy(tracker.line.points),
                           fill=DARK_ORANGE, width=5, joinstyle="round")
        stops = tracker.line.stops
        named = []                # places of the names that are drawn already
        # The two ends come first, so they always get their names.
        for name, point, _ in (stops[0], stops[-1], *stops[1:-1]):
            x, y = self.xy(point)
            canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=PAPER,
                               outline=DARK_ORANGE)
            if all(abs(x - other_x) > NAME_WIDTH
                   or abs(y - other_y) > NAME_HEIGHT * (1 if show_all else 4)
                   for other_x, other_y in named):
                named.append((x, y))
                canvas.create_text(x + 9, y, text=name, anchor="w", fill=TEXT)
        for charger in tracker.chargers:
            self.draw_charger(charger)
        canvas.create_text(8, HEIGHT - 10, anchor="w", fill=MUTED,
                           text="Map data © OpenStreetMap contributors. "
                                "Lines: LSL, CC BY 4.0. "
                                "Wheel = zoom, drag = move")
        self.draw_live()
        self.move(tracker)

    def show_live(self, buses):
        """Show the real buses that are on the road now."""
        self.live_buses = buses
        self.draw_live()

    def draw_live(self):
        self.widget.delete("live")
        for bus in self.live_buses:
            x, y = self.xy(bus.position)
            self.widget.create_oval(x - 11, y - 9, x + 11, y + 9, fill=BLUE,
                                    outline=PAPER, tags="live")
            self.widget.create_text(x, y, text=bus.line, fill=PAPER,
                                    tags="live", font=("TkDefaultFont", 8))

    def draw_charger(self, charger):
        x, y = self.xy(charger.position)
        self.widget.create_oval(x - 11, y - 11, x + 11, y + 11,
                                fill=charger_color(charger), outline=PAPER,
                                width=2)
        # A small lightning bolt
        self.widget.create_polygon(
            x + 2, y - 8, x - 5, y + 1, x - 1, y + 1, x - 2, y + 8,
            x + 5, y - 1, x + 1, y - 1, fill=PAPER, outline="")
        self.widget.create_text(
            x - 16, y, anchor="e", fill=TEXT,
            text=f"{charger.name}, {charger.kw:.0f} kW")

    def move(self, tracker):
        canvas = self.widget
        canvas.delete("moving")
        if tracker.charger:
            canvas.create_line(
                self.line_xy(tracker.detour.points),
                fill=GREEN, width=3, dash=(6, 4), tags="moving")
        x, y = self.xy(tracker.position)
        color = RED if tracker.low else ORANGE
        if tracker.low:
            canvas.create_oval(x - 24, y - 24, x + 24, y + 24, outline=RED,
                               width=3, tags="moving")
        canvas.create_rectangle(x - 17, y - 10, x + 17, y + 8, fill=color,
                                outline=TEXT, tags="moving")
        for wheel in (x - 9, x + 9):
            canvas.create_oval(wheel - 4, y + 4, wheel + 4, y + 12, fill=TEXT,
                               outline="", tags="moving")
        canvas.create_text(x, y - 2, text=f"{tracker.soc:.0f}%", fill=PAPER
                           if tracker.low else TEXT, tags="moving",
                           font=("TkDefaultFont", 9, "bold"))


class OnlineMap:
    """OpenStreetMap tiles from the internet, with the package
    tkintermapview."""

    def __init__(self, parent, lines):
        self.lines = lines
        self.show_lines = True
        self.live_markers = []
        self.live_buses = []
        self.widget = tkintermapview.TkinterMapView(
            parent, width=WIDTH, height=HEIGHT, corner_radius=0)
        self.widget.user_agent = USER_AGENT
        self.widget.set_tile_server(TILES)
        self.bus = None
        self.detour = None

    def show(self, tracker):
        if self.bus is None:              # first time: the size is now known
            # The widget needs a moment to get its real size.
            self.widget.after(300, self.go_to_lahti)
        self.widget.delete_all_marker()
        self.widget.delete_all_path()
        self.detour = None
        self.live_markers = []            # they were deleted just above
        if self.show_lines:
            for line in self.lines.values():
                self.widget.set_path(line.points, color=OTHER_LINES, width=2)
        self.widget.set_path(tracker.line.points, color=DARK_ORANGE, width=5)
        for charger in tracker.chargers:
            self.widget.set_marker(
                *charger.position, text=f"{charger.name}, {charger.kw:.0f} kW",
                marker_color_circle=PAPER,
                marker_color_outside=charger_color(charger))
        self.bus = self.widget.set_marker(
            *tracker.position, marker_color_circle=PAPER,
            marker_color_outside=LIGHT_ORANGE)
        self.show_live(self.live_buses)
        self.move(tracker)

    def show_live(self, buses):
        """Show the real buses that are on the road now."""
        for marker in self.live_markers:
            marker.delete()
        self.live_buses = buses
        self.live_markers = [self.widget.set_marker(
            *bus.position, text=bus.line, marker_color_circle=PAPER,
            marker_color_outside=BLUE) for bus in buses]

    def fit(self, points):
        lats = [point[0] for point in points]
        lons = [point[1] for point in points]
        self.widget.fit_bounding_box((max(lats) + 0.001, min(lons) - 0.001),
                                     (min(lats) - 0.001, max(lons) + 0.001))

    def go_to_lahti(self):
        self.widget.set_zoom(12)
        self.widget.set_position(*CENTER)

    def move(self, tracker):
        self.bus.set_position(*tracker.position)
        warning = "LOW " if tracker.low else ""
        self.bus.set_text(f"Bus {warning}{tracker.soc:.0f}%")
        if tracker.charger and self.detour is None:
            self.detour = self.widget.set_path(
                tracker.detour.points, color=GREEN, width=3)
        elif not tracker.charger and self.detour is not None:
            self.detour.delete()
            self.detour = None
