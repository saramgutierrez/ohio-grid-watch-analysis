# aep ohio hosting capacity

ohio power company (incl. former columbus southern). the service also holds indiana michigan power.

checked: 2026-11-30

## where it lives

- service: https://services.arcgis.com/ZnwBsu4Q8SvSAofV/arcgis/rest/services/PROD_MI_HC_GRID/FeatureServer
- dashboard: https://aepgis.maps.arcgis.com/apps/dashboards/15d8050c7d434a4e8780fdec02899640 ("Distribution System Hosting Capacity Map (OH)")
- map page: https://www.aepohio.com/company/about/hosting-capacity
- terms: https://www.aep.com/terms/
- contact: AEPOH-HostingCapacity@aep.com
- public, no key, read only (`capabilities: Query`). max 2000 rows per request.
- traced from the official page: page -> dashboard -> 2 web maps -> layers.

## layers

| id | name | dashboard web map | rows | data last edit |
|---|---|---|---:|---|
| 0 | `PROD_MAXLOAD_BYGRID` | PROD LOAD Hosting Capacity Map (OH) | 118,735 | 2026-11-30 11:04 UTC |
| 1 | `PROD_MAXGEN_BYGRID` | PROD GEN Hosting Capacity Map (OH) | 118,735 | 2026-11-30 11:04 UTC |

- service description: "Prod Michigan Hosting Capacity Data. Generation and Load." name says MI, has ohio too. filter on `STATE_ABBR` / `OPCO`.
- the old `src/check_pull.py` only pulled layer 1 = generation.
- last edit was today. page says existing DER refreshes daily, so expect a new edit date every day.
- 40 fields. only alias set is `GRID_ID` -> "GRID ID".

## what the page says

- analysis at every node on a circuit, repeated until every node is done. outputs max hosting capacity in **kW** and the limiting constraint, map shows **MW**.
- only DER from 150 kW to 7,500 kW evaluated. thermal limits at 100% of summer ratings.
- refresh: existing DER daily. hosting capacity per circuit, on triggering events (topology changes etc). date varies by circuit (`LAST_REFRESH_DATE`).
- "preliminary review purposes only", "taken from a previous point in time".

## fields (from the dashboard)

labels from the dashboard popup html and arcade expressions.

| field | label | stored | shown |
|---|---|---|---|
| `GRID_ID` | Grid ID | | |
| `ADDRESS` | Area Description | | check what's in it |
| `OPCO` | Operating Company | | |
| `SUBSTATION` | Station Name | | |
| `CIRCUITID` | Circuit ID | | |
| `CIRCUIT_VOLTAGE_CLASS` | Circuit Voltage Class | kV | kV |
| `LOCATIONVOLTAGE` | Location Voltage | | |
| `PHASING` | Phasing | | |
| `WIRESIZE` | Wire Size and Type | | |
| `STATION_MAX_HCLOAD` / `_HCGEN` | Station Max Hosting Capacity | kW | MW (/1000) |
| `CIRCUIT_MAX_HCLOAD` / `_HCGEN` | Circuit Max Hosting Capacity | kW | MW (/1000) |
| `HCLOAD` / `HCGEN` | Grid Hosting Capacity | kW | MW (/1000) |
| `ICMAX_CON_LOAD` / `_GEN` | Limiting Constraint | | |
| `DER_QUEUED_CAPACITY` | Circuit DER In-Queue | kW | kW |
| `DER_APPROVED_CAPACITY` | Circuit DER Approved-to-Connect | kW | kW |
| `DER_INSERVICE_CAPACITY` | Circuit DER In-Service | kW | kW |
| `DER_TOTAL_CAPACITY` | (total DER) | kW | kW |
| `LAST_REFRESH_DATE`, `DERDATAREFRESHDATE` | refresh dates | | |

not in the popup: `FEEDER_RATING`, `TRANSFORMER_CAPACITY`, `QUEUED_CAPACITY`, `TOTAL_CIRCUIT_CAPACITY`, `TOTAL_STATION_CAPACITY`, `TOTAL_TRANSFORMER_CAPACITY`, `MAX_HCLOAD` / `MAX_HCGEN`, `MEMBER_CNT`, `AGG_*` lists.

- unlike aes, the dashboard converts units in code (`/ 1000`), so stored and shown units are stated. still check the values.
- no load queue field in the popup. `QUEUED_CAPACITY` exists but isn't shown, and (B)(4) asks for queued load.

## full pull 2026-11-30

`uv run python -m ogw.ingest.hca --utility aep`. both layers complete, 118,735 each, 0 missing, 0 dupes, ~315 MB raw.
snapshots: `layer0/2026-11-30T184532Z`, `layer1/2026-11-30T184800Z`.

ohio rows (`STATE_ABBR = 'OH'`): 105,763. ohio power 68,754, columbus southern 36,991, wheeling 12, 'CUSTOMER' 4, indiana michigan 2.

| field | null | zero | positive | max | median | at 7,500 |
|---|---:|---:|---:|---:|---:|---:|
| `HCLOAD` (kW) | 1,465 | 50,072 | 54,226 | 7,500 | 17.5 | 2,592 |
| `HCGEN` (kW) | 1,464 | 20,548 | 83,751 | 7,500 | 218.2 | 7,348 |

- 7,500 = no constraint found up to the 7.5 MW study limit. 749 of 1,512 circuits hit it. findings #21.
- `LAST_REFRESH_DATE`: may 27-28 on 99.8%. DER refresh today. findings #22.
- `QUEUED_CAPACITY`, `FEEDER_RATING`, `TRANSFORMER_CAPACITY` empty on every row. findings #23.
- zeros carry a constraint, single phase lines are analyzed. findings #24.
- `ADDRESS` = zip + town or block range. findings #25.

## still open

- [x] full pull + profile, ohio rows only
- [x] what `ADDRESS` holds
- [ ] `HCLOAD` vs `MAX_HCLOAD` (equal on 103,091 of 104,298), what `AGG_*` and `MEMBER_CNT` mean
- [ ] october note on DER fields counting as load, recheck against page
