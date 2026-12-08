"""Clean Duke Energy Ohio hosting capacity.

One table per quarterly service. Keeps every raw column. Adds the shared
columns (see :mod:`ogw.transform.snapshot`) and ``quarter``.

``capacity_mw`` is the value the map colors each area by: the minimum load
capacity, or the maximum generation capacity, inside the 1/8 sq mi area
(duke job aid, 05/2026). the circuit's value is ``circuit_capacity_mw``.

``capacity_status`` values: ``missing``, ``positive``, ``zero``. duke has no
limiting factor field, so a zero can't be explained.
"""

import geopandas as gpd
import numpy as np
import pandas as pd

from ogw.transform.snapshot import add_provenance

UTILITY = "duke"

FIELDS = {
    "load": {"cap": "min_load_v", "circuit": "circuit_load_capacity_v", "queue": "spot_load_v"},
    "generation": {
        "cap": "max_generation_v",
        "circuit": "circuit_generation_capacity_v",
        "queue": "gen_in_queue_v",
    },
}


def clean(raw: gpd.GeoDataFrame, kind: str, manifest: dict) -> gpd.GeoDataFrame:
    """Add shared columns, ``quarter``, circuit capacity and ``queued_mw``.

    Parameters
    ----------
    raw : geopandas.GeoDataFrame
        Every feature from one snapshot, raw columns.
    kind : str
        ``load`` or ``generation``.
    manifest : dict
        The snapshot's manifest. ``source_last_edit_at`` sets ``quarter``.

    Returns
    -------
    geopandas.GeoDataFrame
        Raw columns plus shared columns, ``quarter``, ``circuit_capacity_mw``
        and ``queued_mw``.
    """
    f = FIELDS[kind]
    df = raw.copy()
    add_provenance(df, UTILITY, kind, manifest)
    df["quarter"] = df["source_last_edit_at"].dt.tz_convert(None).dt.to_period("Q").astype(str)

    cap = df[f["cap"]]
    df["capacity_status"] = pd.Series(
        np.select([cap.isna(), cap > 0], ["missing", "positive"], default="zero"),
        index=df.index,
        dtype="string",
    )
    df["capacity_mw"] = cap
    df["circuit_capacity_mw"] = df[f["circuit"]]
    df["at_study_limit"] = False
    df["limiting_factor"] = pd.Series(pd.NA, index=df.index, dtype="string")
    # per location, don't add up across hexagons. findings #28.
    df["queued_mw"] = df[f["queue"]]
    return df
