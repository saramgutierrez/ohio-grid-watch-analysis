# Code guide

The Python pipeline collects dated source snapshots and transforms them into tables. The [Ohio Grid Watch site](https://saramgutierrez.github.io/ohio-grid-watch/) shows the results.

| Stage | Entry point | Reads | Writes |
| --- | --- | --- | --- |
| Collect utility data | `uv run python -m ogw.ingest.hca --utility aes` | Source configuration and the utility’s ArcGIS layers | Original responses, IDs and manifest in `data/raw/hca/` |
| Normalize a utility | `uv run python -m ogw.transform.hca --utility aes` | Complete local snapshots | Per-utility Parquet with units, status and provenance in `data/interim/hca/` |
| Build the shared grid | `uv run python -m ogw.transform.grid` | All four utilities’ normalized tables | Shared Parquet, compact grids, CSV, summary, aggregate charts and vector tiles |

Repeat the first two commands for `aep`, `duke`, and `firstenergy` to build the full grid. Collecting snapshots requires network access. The transforms run against local files.

## Where to make a change

- **Source or schema.** Start at [conf/data_sources.yml](../conf/data_sources.yml) and the [utility source notes](sources/). Ingestion preserves the original responses and records completeness and provenance.
- **Unit or status.** Edit the relevant utility normalizer under `src/ogw/transform/`. Check the [data dictionary](../DATA_DICTIONARY.md). A modeled 0 MW has different meaning from an unstudied area.
- **Grid or output.** `grid.py` assigns source-area centers to H3 cells and chooses results. `grid_exports.py` produces the browser JSON, CSV and comparison aggregates. `capacity_tiles.py` builds the map tiles from the compact JSON.

## Verify locally

Run `uv sync --locked`, `uv run pytest`, `uv run ruff check src tests scripts`, and `uv run ruff format --check src tests scripts`. The database integration test is optional. For the saved AES load sample, the first 1,000 object IDs contain 119 positive values, 860 unstudied zero entries, and 21 modeled zeros with a constraint. New pulls may have different counts. [Worked example](https://saramgutierrez.github.io/ohio-grid-watch/replicate.html#aes-check)
