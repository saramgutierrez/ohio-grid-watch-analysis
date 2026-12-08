"""Serialize derived capacity grids and aggregate comparisons."""

import h3
import pandas as pd

RES = 8
KINDS = ["load", "generation"]
STATUS_CODES = {"value": 0, "at_least": 1, "no_data": 2, "not_analyzed": 3, "missing_result": 4}
# narrow bins below 2 MW, where most estimates fall; ogw.transform.own_hexagons uses the same
HISTOGRAM_EDGES = (0, 0.25, 0.5, 1, 2, 3, 4, 5, 7.5, 10, 15, 20, 25)
HISTOGRAM_LIMIT = HISTOGRAM_EDGES[-1]


def _join_utilities(s: pd.Series) -> str:
    """Join utility names like ``aep+aes``, no repeats."""
    return "+".join(sorted(set("+".join(s).split("+"))))


def site_json(grid: pd.DataFrame, sources: dict) -> dict:
    """Pack the grid into a small columnar json for the web map.

    Parameters
    ----------
    grid : pandas.DataFrame
        Output of :func:`build`.
    sources : dict
        Source info per utility.

    Returns
    -------
    dict
        ``meta`` plus one entry per cell: h3 id, utility, then load and
        generation value, status, source utility and limiting factor (index
        into ``meta.limits``). Missing values are null.
    """
    if "limit" not in grid:
        grid = grid.assign(limit=None)
    fields = ["max_mw", "status", "value_utility", "limit"]
    wide = grid.pivot(index="h3", columns="kind", values=fields)
    limits = sorted({v for v in grid["limit"] if isinstance(v, str) and v.strip()})
    # a cell on a utility border can have shapes from two utilities
    util = grid.groupby("h3")["utility"].agg(_join_utilities)
    utils = sorted(set(util))

    def col(field, kind):
        s = wide[(field, kind)]
        if field == "status":
            return [None if pd.isna(v) else STATUS_CODES[v] for v in s]
        if field == "value_utility":
            return [None if pd.isna(v) else v for v in s]
        if field == "limit":
            return [limits.index(v) if v in limits else None for v in s]
        return [None if pd.isna(v) else float(v) for v in s]

    return {
        "meta": {
            "h3_resolution": RES,
            "value": "max available hosting capacity of the utility shapes in the cell, MW",
            "status_codes": {v: k for k, v in STATUS_CODES.items()},
            "utilities": utils,
            "limits": limits,
            "sources": sources,
        },
        "h3": list(wide.index),
        "utility": [utils.index(util[h]) for h in wide.index],
        "load_mw": col("max_mw", "load"),
        "load_status": col("status", "load"),
        "load_value_utility": col("value_utility", "load"),
        "load_limit": col("limit", "load"),
        "gen_mw": col("max_mw", "generation"),
        "gen_status": col("status", "generation"),
        "gen_value_utility": col("value_utility", "generation"),
        "gen_limit": col("limit", "generation"),
    }


def site_csv(grid: pd.DataFrame) -> pd.DataFrame:
    """Wide table for download, one row per cell.

    Parameters
    ----------
    grid : pandas.DataFrame
        Output of :func:`build`.

    Returns
    -------
    pandas.DataFrame
        ``h3``, ``lat``, ``lon``, ``utility``, then ``load_mw``,
        ``load_status``, ``gen_mw``, ``gen_status``, ``load_shapes``,
        ``gen_shapes``.
    """
    kinds = {"load": "load", "generation": "gen"}
    out = None
    for kind, short in kinds.items():
        k = grid[grid["kind"] == kind].set_index("h3")
        part = pd.DataFrame(
            {
                f"{short}_mw": k["max_mw"],
                f"{short}_status": k["status"],
                f"{short}_shapes": k["n_shapes"],
                f"{short}_value_utility": k["value_utility"],
            }
        )
        out = part if out is None else out.join(part, how="outer")
    out["utility"] = grid.groupby("h3")["utility"].agg(_join_utilities)
    out = out.reset_index()
    latlng = [h3.cell_to_latlng(c) for c in out["h3"]]
    out.insert(1, "lat", [round(a, 5) for a, _ in latlng])
    out.insert(2, "lon", [round(b, 5) for _, b in latlng])
    cols = ["h3", "lat", "lon", "utility", "load_mw", "load_status", "gen_mw", "gen_status"]
    return out[cols + ["load_value_utility", "gen_value_utility", "load_shapes", "gen_shapes"]]


def comparison_summary(by_utility: dict[str, pd.DataFrame], sources: dict) -> dict:
    """Aggregate utility-specific grid counts for the public comparisons.

    Parameters
    ----------
    by_utility : dict[str, pandas.DataFrame]
        Separate load and generation grids for each utility from :func:`build`.
    sources : dict
        Snapshot metadata from :func:`build`.

    Returns
    -------
    dict
        Snapshot dates and result counts by scenario and utility. Positive
        estimates use ``HISTOGRAM_EDGES`` bins, with a final overflow bin. Capped values
        retain their thresholds and stay outside the histogram.
    """
    dates = sorted(
        {source["snapshot_id"][:10] for group in sources.values() for source in group.values()}
    )
    bins = [*HISTOGRAM_EDGES, float("inf")]
    scenarios = {kind: {} for kind in KINDS}
    for utility, grid in by_utility.items():
        for kind, cells in grid.groupby("kind"):
            status_counts = cells["status"].value_counts()
            exact = cells.loc[cells["status"] == "value", "max_mw"]
            positive = exact[exact > 0]
            histogram = pd.cut(positive, bins=bins, right=False).value_counts(sort=False)
            capped = cells.loc[cells["status"] == "at_least", "max_mw"]
            other_statuses = {
                status: int(status_counts.get(status, 0))
                for status in STATUS_CODES
                if status != "value"
            }
            ceilings = capped.value_counts().sort_index()
            scenarios[kind][utility] = {
                "counts": {
                    "positive": len(positive),
                    "zero": int(exact.eq(0).sum()),
                    **other_statuses,
                },
                "histogram": [int(count) for count in histogram],
                "ceilings": [[float(mw), int(count)] for mw, count in ceilings.items()],
            }
    return {
        "snapshot_dates": dates,
        "histogram_limit_mw": HISTOGRAM_LIMIT,
        "histogram_edges_mw": list(HISTOGRAM_EDGES),
        "scenarios": scenarios,
    }
