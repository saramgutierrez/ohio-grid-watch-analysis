# duke energy ohio hosting capacity

official. attribution confirmed 2026-11-30 (duke page opens the map, disclaimer text matches the app config).

checked: 2026-11-30

## where it lives

- arcgis org: https://services3.arcgis.com/oX5r75R7mapdoI2F/arcgis/rest/services (also holds duke outage, transmission easement, carolinas hosting capacity layers)
- app: https://experience.arcgis.com/experience/f1a86243e55f4215a9b0f1c4fb35b245 ("Experience Builder Ohio Map Template")
- web maps: `ff2d7a0a...` "Ohio Load Map May 2026", `df06d31c...` "Ohio Generation Capacity Map May 2026". names say may, both point at the november services.
- map page: https://www.duke-energy.com/Business/Products/Renewables/Generate-Your-Own/Utility-Scale-Interconnection/Grid-Hosting-Capacity . pick ohio, map link loads by javascript. map has Generation and Load buttons.
- job aid: https://www.duke-energy.com/-/media/pdfs/for-your-business/260221-oh-ghc-job-aid.pdf (v1.0, 05/2026, 9 pages, pages 5-7 are screenshots only)
- contact: CustomerOwnedGeneration@duke-energy.com
- public, no key. max 2000 rows per request.

## quarterly services

duke makes a new dated service each quarter and repoints the maps. old ones stay up.

| codebook key | service | layer name | rows | data last edit |
|---|---|---|---:|---|
| `load_2026_05` | `Ohio_Load_Map` | `ghc_load_hex_w90n36` | 7,451 | 2026-05-11 |
| `gen_2026_05` | `Ohio_Generation_Map` | `ghc_generation_hex_w90n36` | 7,451 | 2026-05-11 |
| `load_2026_08` | `Ohio_Load_Map_August_2026` | `ghc_load_hex_w90n36` | 7,587 | 2026-08-25 |
| `gen_2026_08` | `Ohio_Generation_Map_August_2026` | `ghc_generation_hex_w90n36` | 7,587 | 2026-08-25 |
| `load_2026_11` | `Ohio_Load_Map_November_2026` | `ghc_load_hex_w90n36` | 7,590 | 2026-11-11 |
| `gen_2026_11` | `Ohio_Generation_Map_November_2026` | `ghc_generation_hex_w90n36` | 7,590 | 2026-11-11 |

```bash
uv run python -m ogw.ingest.hca --utility duke                       # all six
uv run python -m ogw.ingest.hca --utility duke --layer load_2026_11
```

## what the job aid and disclaimer say

- each area is 1/8 sq mile. power flow results aggregated to the area.
- **map colors load by the minimum in the area, generation by the maximum.** aes / aep / firstenergy use the max for both. findings #30.
- popup: min / median / max load or gen, substation + circuit names and ids, circuit voltage class, circuit capacity, circuit rating, substation capacity, bank rating, load / gen in queue ("known future load / generation for the specific area"), updated on, substation location.
- only thermal limits: asset, feeder, substation. voltage and protection left to the interconnection study. findings #31.
- excluded: 1 and 2 phase taps, segments past a line voltage regulator, spare / generator / sensitive / planned banks and feeders, customer information.
- updates at least 4 times a year, about may, aug, nov, feb. next expected feb 2027.
- intended use names the statute items: capacity for new loads and DER, existing and queued loads or generation over 1 MW.

## fields

only duke sets field aliases. raw fields have a `_v` twin used for display.

| field | alias | unit |
|---|---|---|
| `grid_id_v` | Grid ID | |
| `circuit_ids_v`, `circuit_names_v` | Circuit IDs / Names | comma list if a hexagon covers several circuits |
| `circuit_rating_v` | Circuit Rating (MW) | MW, **text**, comma list |
| `circuit_voltage_class_v` | Circuit Voltage Class (kV) | kV |
| `circuit_load_capacity_v` | Circuit Load Capacity (MW) | MW, same on every hexagon of a circuit |
| `substation_bank_load_capacity_v` | Substation Load Capacity (MW) | MW |
| `substation_bank_rating_v` | Substation Bank Rating (MW) | MW |
| `min_load_v`, `median_load_v`, `max_load_v` | Minimum / Median / Maximum Load (MW) | MW, spread of node results inside the hexagon |
| `spot_load_v` | Load in Queue (MW) | MW, per location |
| `create_dttm_v` | Updated On | timestamp |
| gen layer: `circuit_generation_capacity_v`, `gen_in_queue_v`, `min/median/max_generation_v`, `substation_bank_generation_ca_v` | | MW |

- no limiting factor field.
- the only utility that gives min / median / max inside each hexagon, not just the max.

## full pull 2026-11-30

all six complete, 0 missing, 0 dupes, no edits during pull. ~45 MB raw.

| quarter | hexagons | circuit load capacity median | zero | hexagons with queued load | max queued |
|---|---:|---:|---:|---:|---:|
| may | 7,451 | 4.2 | 291 | 193 | 358.1 |
| aug | 7,587 | 3.6 | 338 | 434 | 577.2 |
| nov | 7,590 | 3.3 | 329 | 384 | 577.2 |

- may -> nov, same area: circuit load capacity down in 5,695 of 7,395 (avg 6.4 -> 5.6 MW), but the map's value (min load) barely moved (2,142 down, 1,813 up, avg 2.30 -> 2.39). findings #27.
- OTTERBEIN 32241 (rated 11 MW): 1.2 MW available, nothing queued in may. 0.0 available, up to 577.2 MW queued in nov. findings #28.
- 195 hexagons new since may, 56 gone.
- 5,066 of 7,590 hexagons are on one circuit, the rest span several.

## still open

- [x] confirm attribution
- [ ] queue: who / what, compare with data center announcements
- [ ] why capacity fell: queue, load growth, or method change
- [ ] pull next quarter (feb 2027?) when a new service shows up
