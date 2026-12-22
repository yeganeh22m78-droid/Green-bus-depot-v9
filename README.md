# Green Bus Depot Planner
#by : yeganeh maleki

**Will every electric bus leave on time in the morning, and what does the
night cost?**

A desktop app in Python that plans the night charging of electric buses. It
uses the real timetable of Lahti, Finland, and real electricity prices.

![All bus lines of the Lahti region on the map](screenshot_map.png)

## Main results

- **One battery is not enough for one day.** I followed 15 buses through the
  timetable of 22 December 2026. They drive 208 to 417 km a day. In the
  simulation, a 282 kWh battery used from 90 % to 20 % lasts about 95 km at
  -5 °C. So the buses must charge during the day, change with another bus, or
  have larger batteries.
- **Smart charging cut the cost from 261 € to 120 €** for that night, because
  the price fell from 18 to 3 cents. Other nights can save less.
- **The cheapest plan was not safe.** When half the power was lost for three
  hours, only 11 of 15 buses were ready. Planning with a margin of 120 minutes
  saved all of them and cost 22 € more.

| Strategy | Cost | Ready, normal night | Ready, half the power lost 01-04 |
|---|---|---|---|
| Equal: share the power equally | 261 € | 15 of 15 | 15 of 15 |
| Urgent: the bus that leaves first | 261 € | 15 of 15 | 15 of 15 |
| Smart, no margin: avoid expensive hours | 97 € | 15 of 15 | **11 of 15** |
| Smart, 120 minutes margin | **120 €** | 15 of 15 | **15 of 15** |

The depot power (600 kW), the type of the buses and the battery level at
arrival are assumptions. Grid fees are not included.

## What the app does

| Tab | What you can do |
|---|---|
| Charge at the depot | Compare four strategies. Add a power fault or a loose plug and play the night |
| Drive a bus | See how temperature, passengers and stops empty the battery |
| Live map | Drive any of 107 lines, get a battery alert and find a charger. Show the real buses on the road |
| What if | Test another fleet, temperature or depot power |

![The plan for the night](screenshot.png)

![One simulated trip](screenshot_drive.png)

It also saves nights in SQLite, exports the costs of each bus to CSV and has a
small read-only REST API.

## Run it

You need Python 3.10 or newer. The app starts without extra packages.

```
python app.py
```

Two features need a package:

```
python -m pip install tkintermapview            # the online map
python -m pip install gtfs-realtime-bindings    # the real buses
```

Other commands:

```
python planner.py                      # compare the strategies as text
python api.py                          # then open http://127.0.0.1:8000/plan
python gtfs.py 223.zip 2026-12-22      # read another timetable or day
```

The timetable package is
[223.zip](https://tvv.fra1.digitaloceanspaces.com/223.zip) from Waltti.

**Real buses:** make a free account at
[opendata.waltti.fi](https://opendata.waltti.fi/getting-started) and create a
Client ID and a secret. The app asks for them and does not save them. You can
also use the environment variables `WALTTI_ID` and `WALTTI_SECRET`.

**Tests:**

```
python -m pip install pytest
python -m pytest
```

## How the smart plan works

1. The night from 18:00 to 08:00 is split into 56 slots of 15 minutes.
2. Price and CO2 give every slot one value: how bad it is to charge then.
3. The plan pretends that every bus leaves earlier. This is the safety margin.
4. It goes through the slots from worst to best and closes a slot only if no
   bus becomes late and no energy is lost.
5. If the power fails, the rest of the night is planned again.

This is a greedy method. It is quick, but it may miss the best possible plan.

I also tried "least spare time first". It sounds smarter than "leaves first",
but on 900 random nights it was not better when the power was too low. On
average, fewer buses were ready (`experiment.py`).

## Where to look in the code

| Part | Files |
|---|---|
| Charging plan | `model.py`, `planner.py`, `watch.py`, `costs.py`, `whatif.py`, `experiment.py` |
| Bus and map | `vehicle.py`, `geo.py`, `tracker.py` |
| Real data | `gtfs.py` (timetable), `live.py` (positions), `kempower.py`, `data/` |
| Window | `app.py`, `vehicle_tab.py`, `map_tab.py`, `map_views.py`, `whatif_tab.py`, `theme.py` |
| Storage and API | `history.py`, `api.py` |
| Tests | `test_*.py`, `testdata/` (invented data) |

The calculations do not use the window code, so they can be tested alone.

## Data

- Lines, stops and working days of the buses: Waltti / LSL, CC BY 4.0
- Map: © OpenStreetMap contributors
- Hourly electricity prices of 22 to 23 December 2026, with VAT
- Energy use in winter: within 10 % of electric buses measured in Tampere

[data/SOURCES.md](data/SOURCES.md) lists every source and every assumption.

## Limitations

- The app is not connected to real chargers. The live data has no battery
  levels and does not say which buses are electric.
- The timetable does not say which bus drives which duty the next day. The bus
  that comes home first is planned to leave first.
- The margin does not cover everything. When all power was lost for three
  hours, it took 180 minutes to save every bus.
- CO2 is one measured value for the whole night until a Fingrid file is loaded.
- The road is flat, there is no other traffic, and cold batteries do not charge
  more slowly.

## Security

- The API listens only to this computer and can only read. It has no login, so
  do not open it to a network.
- SQL uses placeholders, and the CSV export does not let a spreadsheet run a
  bus name as a formula.
- There are no passwords or keys in the project.

## About

This is a student project, made with the help of an AI assistant. It is not
connected to Kempower, VDL, LSL or the bus operators.
