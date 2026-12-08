# Ohio Grid Watch analysis

Code and data behind [Ohio Grid Watch](https://saramgutierrez.github.io/ohio-grid-watch/), a review of the hosting-capacity maps that AEP Ohio, AES Ohio, Duke Energy Ohio and FirstEnergy published under Ohio House Bill 15.

[![Ohio Grid Watch map of hexagons colored by electric utility across Ohio](docs/preview.png)](https://saramgutierrez.github.io/ohio-grid-watch/)

The site has the map, findings and the review of each map against Ohio's rules. This repository downloads the utilities' map data, sorts every record by result status and builds the shared grid behind those numbers.

## What is here

- `src/ogw/ingest/`: downloads each utility's ArcGIS layers with a manifest of row counts, checksums and dates.
- `src/ogw/transform/`: cleans each utility into one table with MW values and a status (result, modeled zero, unstudied, possible placeholder, study ceiling), then builds the shared H3 grid.
- `release/capacity.zip`: the shared grid CSV and summaries from the November 30, 2026 snapshot.
- `release/own-hexagons.zip`: each utility's own hexagons with status, MW and named limit.
- `conf/data_sources.yml`: source codebook. [DATA_DICTIONARY.md](DATA_DICTIONARY.md): derived fields. [docs/sources/](docs/sources/): notes on each utility's data.

## Run it

Python 3.12 and [uv](https://docs.astral.sh/uv/) are required.

```sh
uv sync --locked
uv run pytest
for utility in aep aes duke firstenergy; do
  uv run python -m ogw.ingest.hca --utility $utility
  uv run python -m ogw.transform.hca --utility $utility
done
uv run python -m ogw.transform.grid
```

The tests use offline fixtures. One optional test needs a local PostGIS database. A new download takes the utilities' current data, so counts can differ from the November 30, 2026 snapshot in `release/`. The [code guide](docs/code-guide.md) lists each step's inputs and outputs.

## Corrections

Use [the correction form](https://github.com/saramgutierrez/ohio-grid-watch-analysis/issues/new?template=correction.yml) for a specific published error, with the source and snapshot.

## Licence

Code is [MIT](LICENSE). Analysis and text are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [source credits](NOTICE.md).
