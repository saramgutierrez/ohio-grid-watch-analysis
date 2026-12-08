# src

python package `ogw`. run modules from the repo root with `uv run python -m ...`.

```
src/
└── ogw/
    ├── settings.py      paths, states, crs, bbox, env vars / api keys
    ├── sources.py       reads and checks conf/data_sources.yml
    ├── ingest/          download from sources into data/raw
    │   ├── arcgis.py    shared arcgis client: ids first, batches, retries, resume, manifest
    │   ├── files.py     plain file downloads (parquet, zip, overpass) as snapshots with a manifest
    │   ├── hca.py       hosting capacity, any utility in the codebook (--utility aes|aep|duke|firstenergy)
    │   ├── check.py     checks each hca service for changes (rows, edit date, fields, new duke quarter), logs to docs/source_changes.md
    │   └── infra.py     plants, lines, substations, data centers, census (--source <codebook key>)
    ├── transform/       data/raw -> data/interim, data/processed
    │   ├── hca.py       one command for every utility (--utility ...)
    │   ├── snapshot.py  reads complete snapshots only, shared columns, writes geoparquet
    │   ├── aes.py, aep.py, firstenergy.py, duke.py   how to clean each one
    │   └── grid.py      every utility on one h3 grid, site json + csv
    └── viz/             maps and charts (empty so far)
```

## rules

- ingest only writes to `data/raw`, transform never touches the network.
- source urls come from `conf/data_sources.yml` through `sources.py`, not hardcoded.
- shared download code in `arcgis.py` and `files.py`. how to get each source is in its codebook entry (`access:`).
- docstrings are numpy style, ruff checks them.
