# Where the data comes from

## Real, published values

| Value | Used in | Source |
|---|---|---|
| Working days of the buses on 22 and 23 December 2026 | `lahti_buses.csv` | [Waltti GTFS package 223](https://opendata.waltti.fi/docs), version 202612160833, CC BY 4.0 |
| Electric buses in Lahti (18 in 2021) charge with Kempower equipment | the idea of the depot | [Kempower](https://kempower.com/news/koiviston-auto-group-kempower-finnish-ebus/) |
| Lines 1, 5 and 6 were planned for the electric buses | `gtfs.py` | [Kuljetusnet](https://kuljetusnet.fi/lahteen-17-uutta-s%C3%A4hk%C3%B6bussia.html), about the contract that started in 2021 |
| VDL Citea LLE-115 Electric, 282 kWh battery | `lahti_buses.csv` | [VDL Bus & Coach](https://www.vdlbuscoach.com/en/news/archive/finnish-cities-lahti-and-kuopio-taking-a-step-towards-sustainable-electric-public-transport-with-vdl-bus-coach) |
| Motor 153 kW | `vehicle.py` | [Híbridos y Eléctricos](https://www.hibridosyelectricos.com/articulo/actualidad/citea-lle-115-electric-completa-gama-autobuses-electricos-vdl/20190201095700025152.html) |
| Power Unit with three cabinets: 600 kW, shared in 25 kW steps | `kempower.py` | [Kempower](https://kempower.com/charging-solutions/) |
| Kempower Satellite: up to 240 kW continuous | `lahti_buses.csv` | [Kempower](https://kempower.com/charging-solutions/) |
| Electricity price per hour, 22 to 23 December 2026, with 25.5 % VAT | `night_2026-12-22.csv` | [sähkönhinnat.fi](https://www.xn--shknhinnat-q5a2t.fi/) |
| Measured energy use of electric buses at different temperatures, empty mass 14 t | `vehicle.py` | [Vehviläinen et al. 2022](https://www.mdpi.com/2076-3417/12/6/2762) |

## Map

| Data | File | Source |
|---|---|---|
| 107 lines with their stops | `lines.json` | [Waltti GTFS package 223](https://opendata.waltti.fi/docs), CC BY 4.0. The most common route of each line, simplified to about 6 m |
| Depot in Metsä-Pietilä, charged with a Kempower system | `chargers.csv` | [LSL](https://www.lsl.fi/ajankohtaista/sahkobussien-maara-kasvaa-lahdessa-jalleen/), address from [Koiviston Auto](https://www.koivistonauto.fi/ota-yhteytta/yhteystiedot/) |
| ABC-lataus stations use Kempower equipment | `chargers.csv` | [S Group](https://www.sttinfo.fi/tiedote/69904904/s-ryhma-rakentaa-valtakunnallisen-abc-latausverkoston-sahkoautoille?publisherId=68574024) |
| ABC Renkomäki, 400 kW | `chargers.csv` | [Sähkörepolainen](https://sahkorepolainen.fi/latausasemat) |
| Kauppakeskus Maili, 44 kW Kempower charger | `chargers.csv` | [Chargemap](https://chargemap.com/en-gb/kauppakeskus-maili-kempower.html). It is listed there as out of service |
| Lakes, roads, railway and coordinates | `lahti_outline.json` | © OpenStreetMap contributors, simplified by hand |

Not confirmed: the charging power at the depot (240 kW is the limit of one
Satellite), the power of ABC Prisma Laune (50 kW is a careful guess), and
whether a city bus can use any of the public stations. K-Lataus stations in
Lahti are left out, because it is not confirmed that they use Kempower.

## CO2

`night_2026-12-22.csv` has 28 g/kWh for every hour. This is the value Fingrid
measured on 22 December 2026 at about 23:00 (dataset 265). The other hours
are not measured values yet. To use real hourly values:

1. Open https://data.fingrid.fi/en/data?datasets=265
2. Choose a time from 18:00 to 08:00 the next morning
3. Choose JSON and "Each observation on its own row", then download
4. In the app, click "Load Fingrid CO2"

Fingrid Open Data is licensed under CC BY 4.0.

## Assumptions, because nothing is published

- Which buses are electric today. The contract changed in 2024, and the
  timetable does not say what kind of bus drives. The app uses every bus that
  drives at least one trip on line 1, 1K, 5 or 6. Some of them also drive on
  other lines.
- The model and the battery size are those of the buses from 2021.
- All buses come home with 20 % battery. Their real days are 208 to 417 km,
  much more than one battery lasts at -5 °C, so they must get energy during
  the day in some way that is not published.
- The bus that comes home first leaves first the next morning.
- The trip between the last stop and the depot is a straight line with 30 %
  added, at 35 km/h.
- Buses that come home before 18:00 are planned from 18:00, and buses that
  leave after 08:00 as if they left at 08:00.
- The depot has one 600 kW Power Unit, and all buses charge there by cable.
  In reality, the buses in Lahti can also use a pantograph.
- 90 % as the target level in the morning

`testdata/` is invented on purpose. Only the automated tests use it.
