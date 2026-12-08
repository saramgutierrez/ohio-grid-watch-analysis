# aes ohio hosting capacity

what the aes ohio map is actually serving. from arcgis metadata, the dashboard config, the aes map page, and a 1,000-row sample of the load layer.

checked: 2026-11-30

## where it lives

- service: https://services8.arcgis.com/Xpu5n3AV11yxkhZu/arcgis/rest/services/AesOhioCapacityDataView/FeatureServer
- dashboard: https://aesohio.maps.arcgis.com/apps/dashboards/c860ca4f410241bca364a139806c8b04
- map page: https://www.aes-ohio.com/hosting-capacity-map
- terms: https://www.aes-ohio.com/terms-use (see "terms" below)
- public, no api key. read only (`capabilities: Query`). max 1000 rows per request.

## the two layers

| id | service name | dashboard web map | what it is | rows |
|---|---|---|---|---|
| 0 | `AES_Ohio_DML_Hex` | PROD GEN Hosting Capacity Map | generation (daytime minimum load) | 18,724 |
| 1 | `AES_Ohio_SP_Hex` | PROD LOAD Hosting Capacity Map | load (summer peak) | 18,724 |

- same 34 fields on both. same 18,724 hexagons (all `GRID_ID`s match). 377 circuits, 106 substations.
- per-layer `maxRecordCount` is 2000 (the service says 1000).
- use `dataLastEditDate`, not `lastEditDate`. the second one changes between requests.
- `network_id` = `si_circuit_id` on every row.
- service `lastEditDate`: 2026-08-18 00:07 UTC. dashboard says refreshed 08-17-2026 (EST).
- aes: queues + changed circuits refreshed quarterly, full analysis yearly. only thermal and voltage limits. each feeder analyzed separately. power flow software, not named.
- excluded on purpose: 1 and 2 phase lines, customer-dedicated networks, critical infrastructure networks.

## the simple version

the map is a honeycomb over aes's area. each hexagon shows the most new stuff that can be added at the best spot inside it before wires overheat or voltage goes out of range. one honeycomb for adding generation (solar etc, worst case = sunny day with low use), one for adding load (worst case = hottest day).

## fields

labels and units come from the dashboard popup code. the service itself has none.

| field | dashboard label | unit shown | note |
|---|---|---|---|
| `OBJECTID` | ObjectID | | row id, page by this |
| `GRID_ID` | Grid ID | | hexagon id |
| `network_id` | Circuit ID | | shown as circuit id, same as `si_circuit_id`? |
| `ic_max` | Grid Hosting Capacity | MW | the main answer. max in the hexagon |
| `ic_loading` | IC Loading | none | capacity before thermal limit |
| `ic_volt_limit` | IC Volt Limit | none | capacity before voltage limit |
| `distance` | Distance | none | |
| `phase`, `phase_count` | Phase, Phase Count | | |
| `ic_max_limtr` | IC Max Limiter | | which equipment limits it |
| `ic_max_constr` | Limiting Constraint | | thermal or voltage |
| `kvll` | KVLL | none | |
| `kvln` | Location Voltage | none | |
| `si_substation` | Station Name | | |
| `si_circuit_id` | Circuit ID | | |
| `si_volt_class` | Circuit Voltage | kV | |
| `si_tot_circ_cap_mw` | Total Circuit Capacity | MW | |
| `si_tot_xfmr_cap_mw` | Total Transformer Capacity | MW | |
| `si_tot_stat_cap_mw` | Total Station Capacity | MW | |
| `si_der_pto_mw` | Circuit DER In Service | **kW** | name says mw |
| `si_queued_ld_mw` | Circuit Load in Queue | **kW** | name says mw |
| `si_der_in_queue` | Circuit DER in Queue | **kW** | |
| `station_max_hc` | Station Max Hosting Capacity | MW | actually **kW**, up to 21,085. same as `circuit_max_hc` on ~half the rows |
| `circuit_max_hc` | Circuit Max Hosting Capacity | MW | actually **kW**, up to 21,085 on circuits rated under 19 MW. empty on ~40% of rows |
| `cond_a/b/c` | Cond A/B/C, Wire Size and Type | | wire type = first non-empty of a, b, c |
| `max_icmax`, `node_id`, `winner_point_oid`, `latitude`, `longitude` | not shown | | |

## takeaways

1. source is alive and matches october (18,724 rows each).
2. layer 0 = generation, layer 1 = load. confirmed from the dashboard. each map's popup reads only its own layer, so no load / gen mix-up like firstenergy's (findings #15).
3. hexagons, not circuits. each shows the max inside it, so never add them up.
4. ic_max is MW. `si_queued_ld_mw` and `si_der_pto_mw` are MW, `si_der_in_queue` is kW, the dashboard calls all three kW. `circuit_max_hc` and `station_max_hc` are kW, the dashboard calls them MW (findings #14).
5. meanings and units only live in dashboard code and the web page, not with the data.
6. aes site terms say personal, non-commercial, no copying, no bots. they cover aes-ohio.com, the arcgis service has no terms of its own. saving data locally for non-commercial research, pulling from the public rest endpoint, paced. not republishing raw data or shapes.
7. 1 and 2 phase lines aren't dropped, they're in the data as `ic_max = 0` with no constraint. full pull: 70% of load hexagons, 65% of generation. zero doesn't always mean zero.

full list of issues: `findings and issues.md` in the project notes.

## how to download

```bash
uv run python -m ogw.ingest.hca --utility aes              # both layers, full
uv run python -m ogw.ingest.hca --utility aes --layer 1 --sample
uv run python -m ogw.ingest.hca --utility aes --layer 0 --resume data/raw/hca/aes/layer0/<snapshot_id>
```

## clean

```bash
uv run python -m ogw.transform.hca --utility aes    # latest complete snapshot, both layers
```

writes `data/interim/hca/aes/<layer>_<snapshot_id>.parquet`. all raw columns kept, plus:

| column | what |
| --- | --- |
| `layer` | generation or load |
| `analyzed` | `phase_count == 3` |
| `ic_max_status` | `not_analyzed`, `positive`, `zero_constrained`, `zero_no_reason` |
| `ic_max_mw` | `ic_max`, null where not analyzed |
| `si_der_in_queue_mw`, `circuit_max_hc_mw`, `station_max_hc_mw` | kW field / 1000 |
| `snapshot_id`, `source_last_edit_at` | which pull, and when aes last changed the data |

## sample check

rerun the counts on the 1000-row load sample:

```sh
.venv/bin/python - <<'EOF'
from pathlib import Path

import duckdb

snapshot = Path("data/raw/hca/aes/layer1/2026-11-30T174509Z")
query = Path("docs/sources/aes_load_sample.sql").read_text()
result = duckdb.connect().sql(query, params=[str(snapshot / "batches/page_0000.json")])
print(dict(zip(result.columns, result.fetchone(), strict=True)))
EOF
```

should get: 1000 unique object ids, 1000 unique grid ids, `ic_max` 0 null, 881 zero, 119 positive, 0 negative, `counts_reconcile = True`. 860 of the zeros are under 3 phase with no constraint (not analyzed). other 21 are 3 phase with a thermal constraint. sample = first 1000 object ids, 22 circuits, not representative of the whole area.

## full snapshot check

same query works on a full snapshot, pass `batches/*.json` as the path. both layers: 18,724 unique object ids and grid ids, match the saved id lists. no null or negative `ic_max`.

| layer | positive | zero, under 3 phase, no constraint | zero, 3 phase, constraint | zero, 3 phase, no constraint |
| --- | ---: | ---: | ---: | ---: |
| generation, `layer0/2026-11-30T174901Z` | 6,467 | 12,228 | 24 | 5 |
| load, `layer1/2026-11-30T174922Z` | 5,006 | 13,107 | 605 | 6 |

the 3 phase zeros with no constraint (5 gen, 6 load) are unexplained, ask aes. check how the map legend and popups show each kind of zero.

## still open

- [x] rerun count for layer 1 (18,724)
- [x] field meanings (aes page + dashboard)
- [x] confirm DML = generation, SP = load
- [x] kW vs MW, from the sample + full pull: `si_queued_ld_mw`, `si_der_pto_mw` look like MW (dashboard wrong), `si_der_in_queue` looks like kW (dashboard right). confirm on full pull
- [x] treat `ic_max = 0` on 0/1/2 phase lines as not analyzed, not zero (`ogw.transform.hca --utility aes`)
- [ ] why `station_max_hc` = `circuit_max_hc` on ~half the rows, and why `circuit_max_hc` is empty on ~40%
- [x] terms of use: saving for non-commercial research, no raw redistribution
- [ ] find puco's uniform reporting standards (hb 15 docket)
