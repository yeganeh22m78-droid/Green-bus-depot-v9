"""All colours of the app in one place."""

from tkinter import ttk

ORANGE = "#f58220"
DARK_ORANGE = "#b9540a"
LIGHT_ORANGE = "#fbc58f"
WINDOW = "#fddfc0"        # background of the window
PAPER = "#fff8f0"         # background of the charts and the table
TEXT = "#2b1a0c"
MUTED = "#75604f"
GRID = "#e6d5c4"

PARKED = "#eee3d8"
LOAD = "#b8a797"
FAULT = "#d5dde8"         # blue-grey, so it stands out from the orange
RED = "#b3191f"
GREEN = "#2a7548"
BLUE = "#33597a"
POWER_COLORS = ("#fbd3a8", "#f7ae66", "#ee8326", DARK_ORANGE)  # low to high
WATER = "#cfe3ef"
LAND = "#f7f1e8"
ROAD = "#e3cdb5"
GOOD, BAD = (238, 243, 230), (94, 78, 66)   # RGB, for the CO2 and price rows


def apply(root):
    """Colour the window. "clam" allows custom colours on every system."""
    root.configure(bg=WINDOW)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=WINDOW, foreground=TEXT)
    style.configure("TEntry", fieldbackground=PAPER)
    style.configure("TButton", background=ORANGE, padding=5)
    style.map("TButton", background=[("active", LIGHT_ORANGE)])
    style.configure("TNotebook", background=WINDOW)
    style.configure("TNotebook.Tab", background=LIGHT_ORANGE, padding=(14, 6))
    style.map("TNotebook.Tab", background=[("selected", ORANGE)],
              padding=[("selected", (14, 6))])
    style.map("TCheckbutton", background=[("active", WINDOW)])
    style.configure("TCombobox", fieldbackground=PAPER, background=ORANGE)
    style.map("TCombobox", fieldbackground=[("readonly", PAPER)],
              foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", PAPER)],
              selectforeground=[("readonly", TEXT)])
    style.configure("Horizontal.TScale", background=ORANGE,
                    troughcolor=PAPER)
    style.configure("Treeview", background=PAPER, fieldbackground=PAPER)
    style.map("Treeview", background=[("selected", LIGHT_ORANGE)],
              foreground=[("selected", TEXT)])
    style.configure("Treeview.Heading", background=ORANGE)
    style.map("Treeview.Heading", background=[("active", ORANGE)])
