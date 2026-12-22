"""What does the electricity of each bus cost?"""

import csv

COLUMNS = ("Bus", "Energy kWh", "Cost EUR", "c per kWh", "EUR per 100 km",
           "Ready")


def report(buses, result):
    """Return one row for every bus, and a total as the last row."""
    rows = []
    for i, bus in enumerate(buses):
        rows.append(make_row(bus.name, result.charged_kwh[i],
                             result.bus_cost_eur[i], bus.km,
                             "yes" if result.on_time[i] else "NO"))
    rows.append(make_row("Total", result.total_kwh, result.cost_eur,
                         sum(bus.km for bus in buses),
                         f"{sum(result.on_time)} of {len(buses)}"))
    return rows


def make_row(name, kwh, euros, km, ready):
    # A bus can have no energy or no kilometres, so never divide by zero.
    return (name, f"{kwh:.0f}", f"{euros:.2f}",
            f"{euros * 100 / kwh:.1f}" if kwh > 0 else "-",
            f"{euros / km * 100:.2f}" if km > 0 else "-", ready)


def safe_text(text):
    """Excel runs a cell that starts like a formula. The quote stops it."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") and text != "-" \
        else text


def export(rows, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        writer.writerows([safe_text(cell) for cell in row] for row in rows)
