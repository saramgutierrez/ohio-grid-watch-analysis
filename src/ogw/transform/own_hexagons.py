"""Publish each utility's own hexagons and build map tiles from them.

The shared H3 grid rolls every utility onto one cell size. This keeps each
published hexagon as the utility drew it, with its own status and MW, so
nothing is merged or maxed. Load and generation records are joined by the
utility's own id.

Two steps, so the public build never needs the raw snapshots:

1. ``--archive`` (research checkout): interim tables → ``release/own-hexagons.zip``
   with one GeoJSON of shapes and a summary of counts by status.
2. ``--comparisons``: adds own-hexagon counts to Capacity comparisons.
3. ``--tiles`` (Pages build): that archive → vector tiles in ``own-tiles/``,
   read by the map's "Hexagons" switch.

Examples
--------
::

    uv run python -m ogw.transform.own_hexagons --archive
    uv run python -m ogw.transform.own_hexagons --tiles --site-data site/data
"""

import argparse
import hashlib
import json
import shutil
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import geopandas as gpd
import pandas as pd

from ogw.settings import ROOT
from ogw.transform import capacity_tiles as tiles
from ogw.transform.grid_exports import HISTOGRAM_EDGES

ARCHIVE = ROOT / "release" / "own-hexagons.zip"
COMPARISONS = ROOT / "site" / "public-data" / "capacity-comparisons.json"
SHAPES = "own_hexagons.geojson"
SUMMARY = "own_hexagons_summary.json"
FILES = (SHAPES, SUMMARY)
UTILITIES = ("aep", "aes", "duke", "firstenergy")
PREFIX = {"load": "load", "generation": "gen"}
STATUSES = ("value", "at_least", "not_analyzed", "missing_result", "no_data")
# interim status -> the site's status names (same as the shared grid CSV)
STATUS = {
    "positive": "value",
    "zero": "value",
    "zero_constrained": "value",
    "zero_no_reason": "value",
    "at_study_limit": "at_least",
    "not_analyzed": "not_analyzed",
    "missing_result": "missing_result",
    "missing": "no_data",
}
NO_VALUE = {"not_analyzed", "missing_result", "no_data"}
# record id shared by the load and gen layers. aep repeats a grid id once per
# circuit crossing it (1,515 ids), so it needs the circuit too.
JOIN_KEY = {
    "aep": ["GRID_ID", "CIRCUITID"],
    "aes": ["GRID_ID"],
    "firstenergy": ["GRID_ID"],
    "duke": ["grid_id_v"],
}
COLUMNS = [
    "utility",
    "load_status",
    "load_mw",
    "load_limit",
    "gen_status",
    "gen_mw",
    "gen_limit",
]
# tiny shapes all land in one tile at low zoom, allow every one of them
TILE_OPTIONS = {"MAX_FEATURES": 400_000, "MAX_SIZE": 64_000_000}


def own_shapes(utility: str) -> gpd.GeoDataFrame:
    """Return one row per published hexagon with load and generation fields.

    Parameters
    ----------
    utility : str
        Utility key.

    Returns
    -------
    geopandas.GeoDataFrame
        ``COLUMNS`` in lat/lon. MW is blank where there is no usable result.
    """
    from ogw.transform.grid import VALUE_COL, latest_interim

    parts = []
    for kind, prefix in PREFIX.items():
        df = gpd.read_parquet(latest_interim(utility, kind)).to_crs(4326)
        status = df["capacity_status"].astype(str).map(STATUS)
        if status.isna().any():
            raise ValueError(f"{utility} {kind}: unmapped status {df['capacity_status'].unique()}")
        mw = df[VALUE_COL.get((utility, kind), "capacity_mw")].astype(float)
        has = ~status.isin(NO_VALUE)
        parts.append(
            gpd.GeoDataFrame(
                {
                    "key": df[JOIN_KEY[utility]].astype(str).agg("|".join, axis=1),
                    f"{prefix}_status": status,
                    f"{prefix}_mw": mw.where(has),
                    f"{prefix}_limit": df["limiting_factor"].astype("string").where(has),
                },
                geometry=df.geometry,
                crs=4326,
            )
        )
    load, gen = parts
    out = load.merge(gen.drop(columns="geometry"), on="key", how="outer", validate="one_to_one")
    missing = out["geometry"].isna()
    if missing.any():
        # gen-only records have no load geometry, take it from the gen table
        out.loc[missing, "geometry"] = (
            gen.set_index("key").loc[out.loc[missing, "key"], "geometry"].to_numpy()
        )
    out.insert(0, "utility", utility)
    return gpd.GeoDataFrame(out[COLUMNS], geometry=out["geometry"], crs=4326)


def summarize(shapes: gpd.GeoDataFrame) -> dict:
    """Count hexagons by status for each utility and kind.

    Parameters
    ----------
    shapes : geopandas.GeoDataFrame
        Rows from ``own_shapes``.

    Returns
    -------
    dict
        ``{"sources": {utility: {kind: {"cells": {status: n}}}}}``, the shape
        the map's percentages table reads.
    """
    sources = {}
    for utility, frame in shapes.groupby("utility"):
        sources[utility] = {
            kind: {
                "cells": {
                    status: int(n) for status, n in frame[f"{prefix}_status"].value_counts().items()
                }
            }
            for kind, prefix in PREFIX.items()
        }
    return {"shapes": "each utility's own hexagons", "sources": sources}


def export_archive(path: Path = ARCHIVE) -> Path:
    """Write the reviewed own-hexagon archive from the local interim tables.

    Parameters
    ----------
    path : pathlib.Path
        Zip to write.

    Returns
    -------
    pathlib.Path
        The archive.
    """
    shapes = pd.concat([own_shapes(u) for u in UTILITIES], ignore_index=True)
    shapes = gpd.GeoDataFrame(shapes, geometry="geometry", crs=4326)
    with TemporaryDirectory() as directory:
        geojson = Path(directory) / SHAPES
        shapes.to_file(
            geojson,
            driver="GeoJSON",
            engine="pyogrio",
            layer_options={"COORDINATE_PRECISION": 6, "RFC7946": "YES"},
        )
        contents = {
            SHAPES: geojson.read_bytes(),
            SUMMARY: json.dumps(summarize(shapes), indent=1).encode(),
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w", ZIP_DEFLATED, compresslevel=9) as archive:
        for name in FILES:
            # fixed dates, so the same data gives the same zip
            archive.writestr(ZipInfo(name, (2026, 1, 1, 0, 0, 0)), contents[name], ZIP_DEFLATED)
    return path


def read_archive(path: Path = ARCHIVE) -> tuple[gpd.GeoDataFrame, dict]:
    """Read and check the archive.

    Parameters
    ----------
    path : pathlib.Path
        Zip from ``export_archive``.

    Returns
    -------
    tuple
        Shapes and summary. Raises ``ValueError`` if the counts disagree.
    """
    with ZipFile(path) as archive:
        if sorted(archive.namelist()) != sorted(FILES):
            raise ValueError("The own-hexagon archive has unexpected files")
        shapes = gpd.read_file(BytesIO(archive.read(SHAPES)), engine="pyogrio")
        summary = json.loads(archive.read(SUMMARY))
    if list(shapes.columns[:-1]) != COLUMNS or set(shapes["utility"]) != set(UTILITIES):
        raise ValueError("The own-hexagon shapes have unexpected columns or utilities")
    for prefix in PREFIX.values():
        unknown = set(shapes[f"{prefix}_status"].dropna()) - set(STATUSES)
        if unknown:
            raise ValueError(f"Unknown {prefix} statuses: {sorted(unknown)}")
    if summarize(shapes)["sources"] != summary["sources"]:
        raise ValueError("The own-hexagon summary does not match the shapes")
    return shapes, summary


def comparison(shapes: gpd.GeoDataFrame) -> dict:
    """Count results on each utility's own hexagons for Capacity comparisons.

    Parameters
    ----------
    shapes : geopandas.GeoDataFrame
        Rows from the archive.

    Returns
    -------
    dict
        Same layout as ``scenarios`` in ``grid_exports.comparison_summary``,
        one hexagon per published record.
    """
    bins = [*HISTOGRAM_EDGES, float("inf")]
    scenarios = {}
    for kind, prefix in PREFIX.items():
        scenarios[kind] = {}
        for utility, frame in shapes.groupby("utility"):
            status = frame[f"{prefix}_status"]
            mw = frame[f"{prefix}_mw"]
            exact = mw[status == "value"]
            positive = exact[exact > 0]
            histogram = pd.cut(positive, bins=bins, right=False).value_counts(sort=False)
            ceilings = mw[status == "at_least"].value_counts().sort_index()
            counts = status.value_counts()
            scenarios[kind][utility] = {
                "counts": {
                    "positive": len(positive),
                    "zero": int(exact.eq(0).sum()),
                    **{s: int(counts.get(s, 0)) for s in STATUSES if s != "value"},
                },
                "histogram": [int(n) for n in histogram],
                "ceilings": [[float(v), int(n)] for v, n in ceilings.items()],
            }
    return scenarios


def update_comparisons(path: Path = COMPARISONS, archive: Path = ARCHIVE) -> Path:
    """Add the own-hexagon counts to the Capacity comparisons file.

    Parameters
    ----------
    path : pathlib.Path
        ``capacity-comparisons.json`` from ``ogw.transform.grid``.
    archive : pathlib.Path
        Zip from ``export_archive``.

    Returns
    -------
    pathlib.Path
        The updated file.
    """
    data = json.loads(path.read_text())
    data["own_scenarios"] = comparison(read_archive(archive)[0])
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    return path


def _tile_frame(frame: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, list[str], dict]:
    # the grid's field names, minus what one utility per hexagon makes redundant:
    # no cell id, and the map takes color and source from ``utility``. keeps the
    # statewide tiles small, which is most of the time a switch takes.
    names = sorted(set(frame["load_limit"].dropna()) | set(frame["gen_limit"].dropna()))
    code = {name: i for i, name in enumerate(names)}
    out = gpd.GeoDataFrame({"utility": frame["utility"]}, geometry=frame.geometry, crs=4326)
    counts = {}
    for kind, prefix in PREFIX.items():
        status = frame[f"{prefix}_status"]
        out[f"{prefix}_status"] = status
        out[f"{prefix}_mw"] = frame[f"{prefix}_mw"]
        out[f"{prefix}_limit"] = frame[f"{prefix}_limit"].map(code).fillna(-1).astype(int)
        counts[kind] = int(status.notna().sum())
    return out, names, counts


def _write_tiles(frame: gpd.GeoDataFrame, path: Path) -> None:
    frame.to_file(
        path,
        layer="hex",
        engine="pyogrio",
        driver="MVT",
        index=False,
        dataset_options={
            "MINZOOM": tiles.MIN_ZOOM,
            "MAXZOOM": tiles.MAX_ZOOM,
            "COMPRESS": "YES",
            "EXTENT": 8192,
            "SIMPLIFICATION": 0,
            **TILE_OPTIONS,
        },
    )


def build_own_tiles(site_data: Path, archive: Path = ARCHIVE) -> Path:
    """Build own-hexagon tiles and the summary into a site data folder.

    Parameters
    ----------
    site_data : pathlib.Path
        Folder the map reads (``site/data`` or ``public-capacity``).
    archive : pathlib.Path
        Zip from ``export_archive``.

    Returns
    -------
    pathlib.Path
        ``own-tiles/index.json``.
    """
    shapes, summary = read_archive(archive)
    digest = hashlib.sha256(f"{tiles.TILE_VERSION}".encode() + archive.read_bytes())
    version = digest.hexdigest()[:16]
    root = site_data / "own-tiles"
    root.mkdir(parents=True, exist_ok=True)
    published = root / version
    with TemporaryDirectory(dir=root) as directory:
        scratch = Path(directory)
        if not published.exists():
            build = scratch / version
            build.mkdir()
            grids = {}
            selections = {"all": shapes, **{u: shapes[shapes["utility"] == u] for u in UTILITIES}}
            for name, frame in selections.items():
                frame, limits, counts = _tile_frame(frame.reset_index(drop=True))
                _write_tiles(frame, build / name)
                grids[name] = {"counts": counts, "limits": limits}
            bounds = json.loads((build / "all" / "metadata.json").read_text())["bounds"]
            manifest = {
                "schema": tiles.TILE_VERSION,
                "version": version,
                "minzoom": tiles.MIN_ZOOM,
                "maxzoom": tiles.MAX_ZOOM,
                "grids": grids,
                "bounds": [float(value) for value in bounds.split(",")],
            }
            (build / "index.json").write_text(json.dumps(manifest, separators=(",", ":")))
            build.rename(published)
        manifest_file = scratch / "index.json"
        shutil.copyfile(published / "index.json", manifest_file)
        manifest_file.replace(root / "index.json")
    (site_data / SUMMARY).write_text(json.dumps(summary, indent=1))
    return root / "index.json"


def main() -> None:
    """Write the archive, build tiles from it, or both."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true", help="write release/own-hexagons.zip")
    parser.add_argument("--tiles", action="store_true", help="build tiles from the archive")
    parser.add_argument(
        "--comparisons", action="store_true", help="add own counts to capacity-comparisons.json"
    )
    parser.add_argument("--site-data", type=Path, default=ROOT / "site" / "data")
    parser.add_argument("--from", dest="source", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if not (args.archive or args.tiles or args.comparisons):
        parser.error("choose --archive, --tiles and/or --comparisons")
    if args.archive:
        print(export_archive(args.source))
    if args.comparisons:
        print(update_comparisons(archive=args.source))
    if args.tiles:
        print(build_own_tiles(args.site_data, args.source))


if __name__ == "__main__":
    main()
