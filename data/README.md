# data

nothing in here is committed except this file. everything can be rebuilt
from the commands below and the source entries in `conf/data_sources.yml`.

## layout

```
data/
├── raw/          source responses exactly as downloaded. never edited.
│   ├── hca/<utility>/<layer>/<snapshot_id>/
│   └── <source key>/<snapshot_id>/     infrastructure, e.g. pudl_eia860, hifld_transmission
├── interim/      cleaned per-utility tables, rebuilt from raw
└── processed/    final tables (shared hexagon grid, joins)
```

`raw` is read-only. transforms read from `raw` and write to `interim` or
`processed`, never back into `raw`. rerunning a transform needs no internet.

## hosting capacity snapshots

one folder per pull, named by retrieval time in UTC (`2026-11-30T174922Z`).
a new pull makes a new folder, old ones are never overwritten.

| file | what it is |
| --- | --- |
| `metadata.json` | layer metadata from the service at pull time (fields, limits, edit dates) |
| `ids.json` | every object id the service said exists, fetched before downloading |
| `batches/*.json` | raw esri json responses, one file per batch |
| `manifest.json` | what was pulled, when, counts, missing / duplicate ids, schema hash, checksums, git commit, `status` |

only use a snapshot with `"status": "complete"`. `source_last_edit_at` is when
the utility last changed the data, `retrieval_*_at` is when it was pulled.
these are different dates.

## current snapshots

all pulled 2026-11-30, all complete.

| utility | layer | snapshot | rows |
| --- | --- | --- | ---: |
| aes | 0 generation | `aes/layer0/2026-11-30T174901Z` | 18,724 |
| aes | 1 load | `aes/layer1/2026-11-30T174922Z` | 18,724 |
| aes | 1 load, sample | `aes/layer1/2026-11-30T174509Z` | 1,000 |
| aep | 0 load | `aep/layer0/2026-11-30T184532Z` | 118,735 |
| aep | 1 generation | `aep/layer1/2026-11-30T184800Z` | 118,735 |
| firstenergy | 3 battery | `firstenergy/layer3/2026-11-30T184135Z` | 70,952 |
| firstenergy | 4 generation | `firstenergy/layer4/2026-11-30T184251Z` | 70,952 |
| firstenergy | 5 load | `firstenergy/layer5/2026-11-30T184412Z` | 70,952 |
| firstenergy | 6 substations | `firstenergy/layer6/2026-11-30T184527Z` | 574 |
| duke | load / gen, may 2026 | `duke/load_2026_05/...`, `duke/gen_2026_05/...` | 7,451 each |
| duke | load / gen, aug 2026 | `duke/load_2026_08/...`, `duke/gen_2026_08/...` | 7,587 each |
| duke | load / gen, nov 2026 | `duke/load_2026_11/...`, `duke/gen_2026_11/...` | 7,590 each |

aep includes indiana michigan power, filter on `STATE_ABBR`. duke keeps each
quarter as its own service, so older quarters can still be pulled.

## rebuild

```bash
uv run python -m ogw.ingest.hca --utility aes          # raw, every layer in the codebook
uv run python -m ogw.ingest.hca --utility aep
uv run python -m ogw.ingest.hca --utility firstenergy
uv run python -m ogw.ingest.hca --utility duke

uv run python -m ogw.transform.hca --utility aes       # interim, from latest complete raw
uv run python -m ogw.transform.hca --utility aep
uv run python -m ogw.transform.hca --utility firstenergy
uv run python -m ogw.transform.hca --utility duke
```

interim files are `data/interim/hca/<utility>/<kind>_<snapshot_id>.parquet` (duke: `<quarter key>_<snapshot_id>`), so each one traces back to its raw snapshot. every interim table has the same shared columns, see `DATA_DICTIONARY.md`.

## checking for changes

```bash
uv run python -m ogw.ingest.check
```

asks each service for its row count, data edit date, fields and layer name
(no download), compares with the latest complete snapshot and the last
check. changes go to `docs/source_changes.md`, every check to
`data/checks/hca_checks.jsonl`. exit code 2 = something changed. also
lists new duke quarterly services. aep's edit date moves daily, so for aep
only the study dates in `LAST_REFRESH_DATE` count.

## infrastructure snapshots

same idea. arcgis sources (hifld) have the same files as above. file
downloads (pudl, census, openstreetmap) have the files as downloaded plus a
`manifest.json` with url, size, server last-modified date and checksums.

| codebook key | what | how |
| --- | --- | --- |
| `pudl_eia860` | power plants and generators, whole US | parquet files, pudl release v2026.11.0 |
| `census_tiger` | counties (US), tracts (6 states) | census zips |
| `hifld_transmission` | transmission lines | arcgis mirror, box around the 6 states |
| `hifld_substations` | substations | arcgis mirror, 6 states |
| `osm_substations` | substations | openstreetmap overpass query |
| `osm_datacenters` | data centers | openstreetmap overpass query |
| `pnnl_datacenters` | data centers | manual download, needs an msd-live login |

```bash
uv run python -m ogw.ingest.infra                       # all of them
uv run python -m ogw.ingest.infra --source hifld_substations
```

## terms

raw utility data stays local and is not redistributed. published outputs are
derived tables on a shared hexagon grid. per-source terms are in
`conf/data_sources.yml`.
