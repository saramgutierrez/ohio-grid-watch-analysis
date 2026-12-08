# firstenergy ohio hosting capacity

ohio edison, the illuminating company (cei), toledo edison. one map, one service.

checked: 2026-11-30

## where it lives

- service: https://services9.arcgis.com/QhIvHlqYDjdoPWZG/arcgis/rest/services/Hosting_Polygon_Map_WFL1/FeatureServer
- app: https://experience.arcgis.com/experience/48c0a5e1d9f64ea5aa77388b0a2399d9 (experience builder, 3 sub-apps: load, battery, generation)
- map page: https://www.firstenergycorp.com/feconnect/ohio-interconnection/oh-hosting-capacity-map.html
- terms: https://www.firstenergycorp.com/corporate/website-terms.html
- public, no key, read only (`capabilities: Query`). max 2000 rows per request.
- traced from the official page: page -> experience -> web maps -> layers. no guessing.

## layers

| id | name | what | rows | data last edit |
|---|---|---|---:|---|
| 3 | `HOST_CAPACITY_BAT` | battery | 70,952 | 2026-11-02 |
| 4 | `HOST_CAPACITY_GEN` | generation | 70,952 | 2026-11-02 |
| 5 | `HOST_CAPACITY_LOAD` | load | 70,952 | 2026-11-02 |
| 6 | `HOST_CAP_SUBS_OH` | substations (polygons) | 574 | 2026-11-02 |

- october count was 70,912 for load, now 70,952.
- each web map shows its hexagon layer plus layer 6.
- 30 fields on the hexagon layers, mostly the same across all three. each has its own limiting factor field: `LF_HOST_LOAD_CAUSE`, `LF_HOST_CAP_CAUSE` (gen), `LF_HOST_BATTERY_CAUSE`.
- service description: "Hosting capacity map for Ohio". no layer descriptions, no field aliases.

## what the page says

- method: power flow software. only thermal, voltage deviation, and ground fault overvoltage (3V0) limits.
- excluded: networks dedicated to individual customers or critical infrastructure.
- updates: each quarter, queued load / gen / battery and circuits with big topology changes. full analysis yearly.
- "This map should not be used for other purposes." queued applications may take capacity and not show on the map. 1 and 2 phase sections may not be able to host.
- hexagons show the estimated max.

## fields (from the popups)

labels and units only exist in the web map popups.

| field | popup label | unit | layers |
|---|---|---|---|
| `GRID_ID` | Grid Id | | all |
| `FEEDER` | Feeder (Dist.) | | all |
| `FEEDER_VOLTAGE` | Feeder Voltage (Dist.) | kV | all |
| `LF_LOAD_CAPACITY` | Available Capacity (Dist.) | MW | load |
| `LF_HOSTING_CAPACIT` | Available Capacity (Dist.) | MW | gen |
| `LF_HOSTING_BATTERY` | Available Capacity (Dist.) | MW | battery |
| `LF_HOST_*_CAUSE` | Limiting Factor (Dist.) | | one per layer |
| `REQUESTED_SIZE_DX` | In Queue Load (Dist.) | MW | load, battery |
| `RATED_CAP_GEN` | In Queue Generation (Dist.) | MW | gen, battery |
| `IN_SERVICE_GEN` | Total In Service Generation (Dist.) | MW | gen |
| `AVAIL_LOAD_TX` | Available Capacity (Sub-Trans.) | MW | **load, gen and battery**, see below |
| `AVAIL_GEN_TX` | not shown | | |
| `TRANSMISSIONLINENAME` | Line Name (Sub-Trans.) | | all |
| `INSERT_DATE` | Feeder Last Update | date | all |
| substations: `SUBSTATION_NAME_DISPLAY`, `NOM_VOLT` (kV), `LF_LOAD_CAPACITY` / `LF_HOST_CAP_MAX` / `LF_HOST_BAT_MAX` (MW, dist.), `TX_LOAD_CAP` / `TX_GEN_CAP` (MW, sub-trans.) | | | 6 |

not in any popup: the per-constraint fields (`PRIM_OVER_VOLT`, `THERMAL_FOR_GEN`, `THREE_V0`, `FLICKER`, ...), `REQUESTED_NAME_DX`.

- the generation and battery popups show `AVAIL_LOAD_TX` for sub-transmission capacity, not `AVAIL_GEN_TX`. the substation popup on the gen map does use `TX_GEN_CAP`. check if the two fields differ.

## full pull 2026-11-30

`uv run python -m ogw.ingest.hca --utility firstenergy`. all 4 layers complete, 0 missing, 0 dupes, no edits during the pull. ~210 MB raw.

| layer | snapshot | rows |
|---|---|---:|
| 3 battery | `layer3/2026-11-30T184135Z` | 70,952 |
| 4 gen | `layer4/2026-11-30T184251Z` | 70,952 |
| 5 load | `layer5/2026-11-30T184412Z` | 70,952 |
| 6 substations | `layer6/2026-11-30T184527Z` | 574 |

| field | null | zero | positive | max | median | limiting factors |
|---|---:|---:|---:|---:|---:|---|
| `LF_LOAD_CAPACITY` | 0 | 0 | 70,952 | 20.0 | 0.2 | thermal for load 61,810, sub thermal for load 9,142 |
| `LF_HOSTING_CAPACIT` (gen) | 0 | 0 | 70,952 | 8.93 | 0.4 | thermal for gen 31,238, 3V0 23,369, voltage deviation 16,345 |
| `LF_HOSTING_BATTERY` | 0 | 0 | 70,952 | 5.99 | 0.16 | thermal for load 35,592, thermal for gen 28,062, 3V0 5,109, voltage 2,189 |

- same 70,952 GRID_IDs on all three. 1,808 / 1,872 / 1,988 feeders.
- load: 4,077 at exactly 5.0, gap to 5.7, 80 above 5. 312 distinct values, 0.16 = 27%. findings #16.
- sub-transmission: only 1,151 hexagons have a line, the rest 0. gen popup shows load value, differs on 1,084. findings #15.
- `INSERT_DATE` 2026-10-20 on every row. findings #18.
- queue: `REQUESTED_SIZE_DX` max 30 MW, median 0. `RATED_CAP_GEN` max 10. `IN_SERVICE_GEN` max 4.0. units look like MW.
- substations: 571 names, 472 of 574 have 0 sub-transmission capacity.

## the hidden fields

every hexagon has a result per limit (`THERMAL_FOR_GEN`, `THREE_V0`, `PRIM_VOLT_DEVI`, `REV_POWER_FLOW`, `FLICKER`, `THERMAL_FOR_LOAD`, ...). none are in the popups.

| cause | published = named hidden field | named field is 0 -> published 0.16 |
|---|---:|---:|
| Thermal for Gen -> `THERMAL_FOR_GEN` | 31,210 | 28 |
| Ground Fault Overvoltage 3V0 -> `THREE_V0` | 22,704 | 355 |
| Primary Voltage Deviation -> `PRIM_VOLT_DEVI` | 15,878 | 467 |
| Thermal for Load -> `THERMAL_FOR_LOAD` | 47,702 | 14,108 |

- "Sub Thermal for Load" (9,142) isn't in the hexagon fields.
- battery = min(gen, load) on 89%.
- the load, gen and battery layers hold the same values in every field except the cause.
- most hidden fields top out at 5.0, a few go to 20.

## still open

- [x] full pull + profile
- [x] `AVAIL_GEN_TX` differs from `AVAIL_LOAD_TX` on 1,084 gen hexagons
- [x] what 0.16 means: stand-in when the study result is missing (findings #29)
- [x] per-constraint fields: published = the hidden field named as limiting factor (gen 98.8%), 0 in a hidden field = missing
- [ ] what 5.0 means (hidden limits top out at 5)
- [ ] where "Sub Thermal for Load" numbers come from (substation layer?)
- [ ] which hexagons belong to which of the 3 companies (no company field)
- [ ] are 1/2 phase lines in the map (no phase field)
