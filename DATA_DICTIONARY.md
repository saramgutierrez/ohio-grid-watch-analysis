# data dictionary

derived columns only. raw columns keep the utility's own names, see
`docs/sources/<utility>_ohio.md` for what those mean.

## hosting capacity, shared columns

every table in `data/interim/hca/` has these, whatever the utility. made by
`uv run python -m ogw.transform.hca --utility <name>`.

| column | type | meaning |
| --- | --- | --- |
| `utility` | text | aes, aep, firstenergy, duke |
| `kind` | text | load (new demand), generation (new supply, e.g. solar), battery |
| `capacity_mw` | float, MW | available hosting capacity for the shape. null when not studied or the result is missing. never add these up, see below |
| `capacity_status` | text | what `capacity_mw` means, values below |
| `at_study_limit` | bool | value is the top of what the utility tested, so the real capacity is at least this much |
| `limiting_factor` | text | what runs out first, utility's own label. null for duke (no field) |
| `snapshot_id` | text | raw snapshot folder it came from, retrieval time in UTC |
| `source_last_edit_at` | timestamp, UTC | when the utility last changed the data. not the same as when it was pulled, or when the study was run |

### `capacity_status` values

| value | utilities | meaning | `capacity_mw` |
| --- | --- | --- | --- |
| `positive` | all | studied, some room | value |
| `zero_constrained` | aes, aep | studied, no room, limit given | 0 |
| `zero_no_reason` | aes, aep | 0 with no limit given | 0 |
| `zero` | duke | 0. duke has no limit field, so can't tell why | 0 |
| `not_analyzed` | aes | 1 or 2 phase line, aes didn't study it. shows as 0 in the raw data | null |
| `at_study_limit` | aep | 7,500 kW, aep's study limit | 7.5 |
| `missing_result` | firstenergy | the named limit's hidden result is 0, the map shows 0.16 instead | null |
| `missing` | aep, duke | raw value is null | null |

## per utility extras

| column | utility | meaning |
| --- | --- | --- |
| `analyzed` | aes | `phase_count == 3` |
| `ic_max_mw`, `ic_max_status` | aes | same as `capacity_mw`, `capacity_status`, older names |
| `si_der_in_queue_mw`, `circuit_max_hc_mw`, `station_max_hc_mw` | aes | kW fields / 1000 |
| `hcload_mw`, `hcgen_mw`, `circuit_max_*_mw`, `station_max_*_mw`, `max_*_mw`, `der_*_mw` | aep | kW fields / 1000 |
| `at_5` | firstenergy | value is exactly 5.0. most hidden limits top out at 5, may be a study limit, not confirmed |
| `quarter` | duke | quarter of the service, e.g. 2026Q4 |
| `circuit_capacity_mw` | duke | the circuit's capacity, same on every area of the circuit. `capacity_mw` is the area's own value (min load / max generation), which is what the map colors by |
| `queued_mw` | duke | load or generation in queue at that location, MW. per location, don't sum |

## rules for using these

- shapes differ: aes and firstenergy hexagons, aep grid cells, duke hexagons. each value is the best spot inside the shape, or (duke) the circuit's value. adding shapes together counts the same capacity many times.
- load and generation are different questions. don't mix them.
- zero shares can't be compared across utilities. aes 0 is mostly "not studied", aep 0 is a real result, firstenergy has no zeros.
- aep and possibly firstenergy cap their answers. a capped value is a floor, not the answer.

## own hexagons (`release/own-hexagons.zip`)

one GeoJSON feature per published hexagon, each utility's own outline, no shared grid. built by `ogw.transform.own_hexagons`. load and generation records are joined on the utility's id (aep: grid id + circuit, since it repeats a hexagon per circuit).

| column | type | meaning |
|---|---|---|
| `utility` | text | aep, aes, duke or firstenergy |
| `load_status`, `gen_status` | text | `value`, `at_least`, `not_analyzed`, `missing_result` or `no_data`, as in the grid CSV but for one hexagon. blank: no record for that scenario |
| `load_mw`, `gen_mw` | float | MW. blank when the status has no usable result. duke load is the area max, same as the grid (duke's own map shows the min) |
| `load_limit`, `gen_limit` | text | the utility's named physical limit. blank for duke |

`own_hexagons_summary.json` counts hexagons by status per utility and scenario; the map's percentages table reads it in the own-hexagon view.
