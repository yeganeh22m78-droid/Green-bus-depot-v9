# Green Bus Depot Planner


A desktop app for electric buses, with four connected parts:

1. **Drive a bus:** a simulation of one trip, second by second. It shows how
   temperature, passengers and stops empty the battery.
2. **Charge at the depot:** a plan for the night, so that every bus leaves on
   time with electricity that is as clean and cheap as possible.
3. **Live map:** all 107 bus lines of the Lahti region. A simulated bus drives
   any of them, warns when the battery falls below 30 % and goes to the nearest
   Kempower charger for buses. The real buses on the road can be shown too.
4. **What if:** an imaginary depot. How many buses can it serve, and how much
   power does a fleet need?

![The live map with all lines](screenshot_map.png)

![Driving a bus](screenshot_drive.png)

## The problem

Buses return to the depot in the evening and all need charging, but the depot
cannot give every bus full power at once. Something has to decide which bus
gets power, when, and how much. Waiting for clean and cheap hours saves CO2
and money, but it leaves less time if something goes wrong.

![The plan for the night with times from the real timetable](screenshot.png)

## Features

- A map that works offline (drawn from data files) and online (OpenStreetMap)
- All lines from the official timetable package (GTFS)
- Live positions of the real buses (needs a free Waltti account)
- Battery alerts, and which chargers are still in reach
- An electric bus simulation with live speed, power and battery level
- Winter and summer: heating and cooling use battery power
- The day's driving sets how much charge each bus needs at night
- Four charging strategies compared side by side
- A safety margin that protects the plan against a power fault
- Costs per bus and per 100 km, with CSV export
- A small read-only REST API
- A slider between the cheapest and the cleanest plan
- Batteries that charge more slowly above 80 %
- An animated night with a list of events and alerts
- A loose charging plug, with and without monitoring
- A simulated power fault, with a new plan from the moment it happens
- Saved nights in a SQLite database
- Automated tests

| Strategy | Idea |
|---|---|
| Equal | Share the power equally between all connected buses |
| Urgent | Charge the bus that leaves first |
| Slack | Charge the bus with the least spare time |
| Smart | Like urgent, but avoid dirty and expensive hours |

## Real data

The lines, the stops and the working days of the buses come from the official
timetable package of Lahti, Finland. `gtfs.py` follows every bus through
22 December 2026 and calculates when it comes to the depot and when it must
leave. The default depot has the 15 buses that drive on lines 1, 1K, 5 and 6
that day. The electricity
prices are the real hourly prices of the night 22 to 23 December 2026. Winter
energy use is within 10 % of buses measured in Tampere.

The depot power, the battery level at arrival and the type of the buses are
assumptions. [data/SOURCES.md](data/SOURCES.md) lists every source and every
assumption.

## What the real timetable showed

- **One battery is not enough for one day.** The 15 duties are 208 to 417 km
  long with the trips to the depot. In the simulation, 70 % of a 282 kWh
  battery lasts about 95 km at -5 °C. So these buses must charge during the
  day, change with another bus, or have larger batteries. The timetable does
  not tell which.
- **The night is short.** Four buses come home at 02:15, and the first one
  leaves at 03:30.
- **The depot needs at least 250 kW** to get every bus ready with the urgent
  strategy, and 300 kW with equal sharing. This was tested in steps of 25 kW.

## Results for that night

15 buses, 600 kW, 2961 kWh. In the fault, half the power is lost from 01:00 to
04:00.

| Strategy | Cost | Ready, normal night | Ready, with the fault |
|---|---|---|---|
| Equal | 261 € | 15 of 15 | 15 of 15 |
| Urgent | 261 € | 15 of 15 | 15 of 15 |
| Smart, no safety margin | 97 € | 15 of 15 | **11 of 15** |
| Smart, 90 minutes margin | 108 € | 15 of 15 | 14 of 15 |
| Smart, 120 minutes margin | **120 €** | 15 of 15 | **15 of 15** |

The price fell from 18 to 3 cents during the night, so waiting was much
cheaper. But without a margin, a fault left four buses behind. Planning as if
every bus leaves 120 minutes earlier cost 22 € and fixed that. With invented
schedules, 90 minutes looked like enough. The real ones showed it is not.

The margin is not a guarantee. It held when half the power was lost for three
hours at three different times. When all power was lost from 01:00 to 04:00,
only 8 buses were ready, and it took a 180-minute margin to save all 15. Most
nights also have smaller price differences. Grid fees are not included.

## A test that did not go as expected

"Least spare time first" sounds smarter than "leaves first". `experiment.py`
compares them on 900 random nights. With enough power there is almost no
difference. With too little power, slack has more nights where every bus is
ready, but on average fewer buses are ready. So the smart strategy still uses
"leaves first".

## What if the fleet grows?

At -20 °C, 90 km a day and 600 kW:

| Fleet | Urgent | Equal |
|---|---|---|
| 20 buses | 20 ready | 20 ready |
| 30 buses | 29 ready | 22 ready |
| 40 buses | 28 ready | 18 ready |

Everybody is ready up to 28 buses with urgent and up to 25 with equal
sharing. The bigger difference shows when the depot is too small: equal sharing leaves
many buses a little short, while urgent keeps most of them ready. The times
are spread like in the real timetable, but the depot power is an assumption.

![An imaginary depot that is too small](screenshot_whatif.png)

## Why monitoring matters

A plug that is not fully connected looks fine from a distance, but the bus
gets no power. With monitoring, somebody gets an alert and fixes it, here
after 30 minutes. Without monitoring, nobody knows until the driver arrives
in the morning. No charging strategy can save a bus that is not connected.

## Run it

Python 3.10 or newer. The app needs no extra packages. Two features do:

```
pip install tkintermapview            # the online map
pip install gtfs-realtime-bindings    # the real buses
```

```
python app.py        # the window
python planner.py    # the comparison in the terminal
```

For the real buses, make a free account at
[opendata.waltti.fi](https://opendata.waltti.fi/getting-started) and create a
Client ID and a secret. The app asks for them and does not save them. You can
also put them in the environment variables `WALTTI_ID` and `WALTTI_SECRET`.

To use another day or a newer timetable, download
[223.zip](https://tvv.fra1.digitaloceanspaces.com/223.zip) and run
`python gtfs.py 223.zip 2026-12-22`.

You can open your own bus list with the same columns as `data/lahti_buses.csv`.
SOC (state of charge) means how full the battery is, in percent.

The API: run `python api.py` and open http://127.0.0.1:8000/plan in a browser.
Settings go into the address, for example `/plan?strategy=urgent&depot_kw=400`.

To run the tests:

```
pip install pytest
python -m pytest
```

## How the driving simulation works

Every second it calculates the force the bus needs for rolling resistance, air
resistance and acceleration. Force times speed gives the power. Losses are
added when driving, and part of the energy comes back when braking. Heating,
cooling and lights use power all the time, also at the stops.

The heating power is chosen so that winter use matches the measurements from
Tampere. The app shows the simulated and the measured values together.

## How the charging plan works

1. The night (18:00 to 08:00) is split into 56 slots of 15 minutes.
2. In every slot, each parked bus asks for power, and the strategy shares out
   what the depot has.
3. CO2 and price are scaled to the range 0 to 1 and combined with the slider
   into one value: how bad it is to charge in that slot.
4. The smart strategy first pretends that every bus leaves earlier. This is
   the safety margin. Then it starts from the urgent plan and goes through the slots
   from worst to best. It stops charging in a slot only if no bus becomes
   late, no energy is lost and the total does not get worse.
5. When a fault starts, the hours before it stay as they were. The rest of
   the night is planned again with the power that is left.

## Files

- `model.py`: time slots, buses, faults and reading the CSV files
- `planner.py`: the strategies and the simulation
- `watch.py`: loose plugs, alerts and the list of events
- `costs.py`: costs per bus and the CSV export
- `api.py`: the REST API
- `experiment.py`: urgent against slack on random nights
- `history.py`: the SQLite database
- `vehicle.py`: the physics of the electric bus
- `vehicle_tab.py`: the "Drive a bus" tab
- `geo.py`: the bus lines, the chargers and distances
- `gtfs.py`: reads the official timetable package
- `live.py`: positions of the real buses
- `tracker.py`: one bus on the map: driving, alerts and charging
- `map_views.py`, `map_tab.py`: the two maps and the "Live map" tab
- `whatif.py`, `whatif_tab.py`: the imaginary depot and its tab
- `theme.py`: the colours
- `app.py`: the main window and the depot tab
- `kempower.py`: published facts about the charging system
- `test_*.py`: automated tests
- `data/`: real data, with a list of sources
- `testdata/`: invented data for the tests

## Security and privacy

- The API listens only to this computer, can only read, and checks every
  setting. It has no login, so it must not be opened to a network.
- SQL commands use placeholders, so text from a file cannot change them.
- The CSV export does not let a spreadsheet run a bus name as a formula.
- The Waltti login stays in memory. It is not written to a file or shown in an
  error message.
- There are no passwords, keys or personal data in the project. The history
  database stays on the computer and is not uploaded to Git.

## Known limitations

- Depot power, bus type and battery at arrival are assumptions, see
  `data/SOURCES.md`.
- The app is not connected to real chargers, and the live data has no battery
  levels.
- The live positions were tested with a pretend server, not yet with Waltti.
- The timetable does not say which bus drives which duty the next day. The bus
  that comes home first is planned to leave first.
- On regional lines the simulated bus still drives at most 50 km/h.
- CO2 is one measured value for the whole night until a Fingrid file is
  loaded.
- The smart method is greedy, so it may miss the best possible plan.
- Prices and CO2 values are known in advance. A real depot would need a
  forecast for CO2.
- The planner knows about a loose plug from the start of the night.
- When a fault starts, the planner knows how long it will last.
- On the map, the bus follows its line to a turn-off point. The last part to
  the charger is a straight line, with 30 % added for the real roads.
- The road is flat and there is no other traffic.
- In mild weather the simulation uses more energy than the Tampere curve.
- Cold batteries also charge more slowly. This is not included.

## Future ideas

- Swap buses between routes when a battery is low
- Learn the normal energy use of each bus and notice changes. This needs
  real data from many days
- Choose parking places, so that no bus has to be moved in the morning
- A battery store at the depot, for example from used bus batteries
- Replay past nights with real prices and compare the decisions
-worked done by : yeganeh maleki

This is a student project. It was inspired by distributed EV charging systems
and is not connected to
Kempower, VDL or the bus operator.
