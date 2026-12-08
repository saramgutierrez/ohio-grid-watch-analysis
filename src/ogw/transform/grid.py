"""Put every utility's hosting capacity on one H3 hexagon grid.

Each source shape goes in the H3 cell holding its center. A cell's value is
the max of its shapes, never a sum (capacity on one circuit is shared, so
adding shapes counts it more than once). Load and generation stay separate.

Res 8 cells (~0.74 km2) are bigger than every source shape (0.15-0.32 km2),
so the grid never claims more detail than the sources have.

Output has only H3 ids and derived values, no utility shapes or raw fields.

Examples
--------
::

    uv run python -m ogw.transform.grid
"""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import h3
import pandas as pd

from ogw.settings import CRS_ALBERS, INTERIM, PROCESSED, ROOT
from ogw.transform import own_hexagons
from ogw.transform.capacity_tiles import build_capacity_tiles
from ogw.transform.grid_exports import KINDS, RES, comparison_summary, site_csv, site_json
from ogw.transform.hca import layer_folders

UTILITIES = ["aes", "aep", "duke", "firstenergy"]
SITE_DATA = ROOT / "site" / "data"
COMPARISON_FILE = ROOT / "site" / "public-data" / "capacity-comparisons.json"

# duke's map value is the area minimum for load (findings #30). use its max so
# it compares with the others, which all show the best spot.
VALUE_COL = {("duke", "load"): "max_load_v"}

NO_VALUE = {"not_analyzed", "missing_result", "missing"}


def latest_interim(utility: str, kind: str) -> Path:
    """Return the newest interim table for a utility and kind.

    Parameters
    ----------
    utility : str
        Utility key.
    kind : str
        load or generation.

    Returns
    -------
    pathlib.Path
        Parquet file.
    """
    folders = [f for f, k in layer_folders(utility).items() if k == kind]
    names = [kind if f.startswith("layer") else f for f in folders]
    files = [p for n in names for p in (INTERIM / "hca" / utility).glob(f"{n}_*.parquet")]
    if not files:
        raise FileNotFoundError(f"no interim {kind} table for {utility}")
    # duke: one file per quarter, latest quarter sorts last by name
    return sorted(files)[-1]


def shapes_to_cells(df: gpd.GeoDataFrame, utility: str, kind: str) -> pd.DataFrame:
    """Assign each shape to the H3 cell holding its center.

    Parameters
    ----------
    df : geopandas.GeoDataFrame
        Interim table with the shared columns.
    utility : str
        Utility key.
    kind : str
        load or generation.

    Returns
    -------
    pandas.DataFrame
        One row per shape: ``h3``, ``utility``, ``value``, ``status``,
        ``at_study_limit``, ``limit``, ``source_last_edit_at``.
    """
    # center in an equal-area crs, then back to lat/lon
    centers = df.geometry.to_crs(CRS_ALBERS).centroid.to_crs(4326)
    col = VALUE_COL.get((utility, kind), "capacity_mw")
    return pd.DataFrame(
        {
            "h3": [h3.latlng_to_cell(y, x, RES) for x, y in zip(centers.x, centers.y, strict=True)],
            "utility": utility,
            "value": df[col].to_numpy(),
            "status": df["capacity_status"].astype(str).to_numpy(),
            "at_study_limit": df["at_study_limit"].fillna(False).to_numpy(),
            "limit": df["limiting_factor"].astype("string").to_numpy(),
            "source_last_edit_at": df["source_last_edit_at"].to_numpy(),
        }
    )


def to_grid(shapes: pd.DataFrame) -> pd.DataFrame:
    """Roll shapes up to one row per H3 cell.

    Parameters
    ----------
    shapes : pandas.DataFrame
        Output of :func:`shapes_to_cells`, one kind.

    Returns
    -------
    pandas.DataFrame
        Per cell: ``max_mw``, ``status`` (``value``, ``at_least``,
        ``no_data``), ``n_shapes``, ``n_with_value``, ``utility``,
        ``value_utility``, ``limit`` (limiting factor of the shape with the
        top value).
    """
    has = shapes["value"].notna() & ~shapes["status"].isin(NO_VALUE)
    shapes = shapes.assign(has=has, value=shapes["value"].where(has))
    g = shapes.groupby("h3")
    out = pd.DataFrame(
        {
            "max_mw": g["value"].max(),
            "n_shapes": g.size(),
            "n_with_value": g["has"].sum(),
            "utility": g["utility"].agg(lambda s: "+".join(sorted(set(s)))),
        }
    )
    # on a tie, keep the capped result so the map still shows "at least"
    top = (
        shapes[has]
        .sort_values(["value", "at_study_limit", "utility"])
        .groupby("h3")
        .tail(1)
        .set_index("h3")
    )
    capped = top["at_study_limit"].reindex(out.index).fillna(False).astype(bool)
    out["value_utility"] = top["utility"].reindex(out.index)
    if "limit" in top:
        out["limit"] = top["limit"].reindex(out.index)
    out["status"] = "value"
    out.loc[capped, "status"] = "at_least"
    out.loc[out["n_with_value"] == 0, "status"] = "no_data"
    for status in ("not_analyzed", "missing_result"):
        all_match = shapes["status"].eq(status).groupby(shapes["h3"]).all()
        out.loc[(out["n_with_value"] == 0) & all_match, "status"] = status
    return out.reset_index()


def build() -> tuple[pd.DataFrame, dict, dict[str, pd.DataFrame]]:
    """Build the grid for every utility and kind.

    Returns
    -------
    tuple of (pandas.DataFrame, dict, dict)
        Combined grid, source metadata, and grids by utility.
    """
    frames, sources = [], {}
    by_utility = {u: [] for u in UTILITIES}
    for kind in KINDS:
        shapes = []
        for u in UTILITIES:
            path = latest_interim(u, kind)
            df = gpd.read_parquet(path)
            utility_shapes = shapes_to_cells(df, u, kind)
            shapes.append(utility_shapes)
            utility_grid = to_grid(utility_shapes)
            by_utility[u].append(utility_grid.assign(kind=kind))
            sources.setdefault(u, {})[kind] = {
                "file": path.name,
                "snapshot_id": str(df["snapshot_id"].iloc[0]),
                "source_last_edit_at": str(df["source_last_edit_at"].iloc[0].date()),
                "shapes": len(df),
                "cells": {k: int(v) for k, v in utility_grid["status"].value_counts().items()},
            }
            # aep's edit date moves daily with der, the study date is per circuit
            if "LAST_REFRESH_DATE" in df:
                dates = pd.to_datetime(df["LAST_REFRESH_DATE"].str[:10], format="%m-%d-%Y")
                sources[u][kind]["study_date"] = str(dates.mode().iloc[0].date())
                sources[u][kind]["study_date_latest"] = str(dates.max().date())
        grid = to_grid(pd.concat(shapes, ignore_index=True))
        grid["kind"] = kind
        frames.append(grid)
    return (
        pd.concat(frames, ignore_index=True),
        sources,
        {u: pd.concat(parts, ignore_index=True) for u, parts in by_utility.items()},
    )


def main() -> None:
    """Build the grid, write parquet + site json, print a summary."""
    argparse.ArgumentParser(description="Build the shared H3 grid.").parse_args()
    grid, sources, by_utility = build()

    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / f"hca_h3_r{RES}.parquet"
    grid.to_parquet(out, index=False)

    SITE_DATA.mkdir(parents=True, exist_ok=True)
    site = SITE_DATA / f"hca_h3_r{RES}.json"
    site.write_text(json.dumps(site_json(grid, sources), separators=(",", ":")))
    for utility, utility_grid in by_utility.items():
        layer = SITE_DATA / f"hca_h3_r{RES}_{utility}.json"
        layer.write_text(
            json.dumps(site_json(utility_grid, {utility: sources[utility]}), separators=(",", ":"))
        )
    # small file for the map's utility summary, so it doesn't need the grid
    summary = SITE_DATA / f"hca_h3_r{RES}_summary.json"
    summary.write_text(json.dumps({"h3_resolution": RES, "sources": sources}, indent=1))
    COMPARISON_FILE.parent.mkdir(parents=True, exist_ok=True)
    comparisons = comparison_summary(by_utility, sources)
    if own_hexagons.ARCHIVE.exists():
        # the page counts on each utility's own hexagons first, the grid second
        comparisons["own_scenarios"] = own_hexagons.comparison(own_hexagons.read_archive()[0])
    COMPARISON_FILE.write_text(json.dumps(comparisons, separators=(",", ":")) + "\n")
    csv = SITE_DATA / f"hca_h3_r{RES}.csv"
    site_csv(grid).to_csv(csv, index=False)
    build_capacity_tiles(SITE_DATA)

    print(f"{out.relative_to(ROOT)}: {len(grid)} rows")
    for f in (site, csv):
        print(f"{f.relative_to(ROOT)}: {f.stat().st_size / 1e6:.1f} MB")
    print(grid.groupby(["kind", "utility", "status"]).size().to_string())


if __name__ == "__main__":
    main()
