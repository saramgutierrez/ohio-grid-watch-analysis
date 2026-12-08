"""Clean AES Ohio hosting capacity.

Keeps every raw column. Adds the shared columns (see
:mod:`ogw.transform.snapshot`) plus ``analyzed``, ``ic_max_status``,
``ic_max_mw`` and ``*_mw`` for the kW fields.

``capacity_status`` values: ``not_analyzed``, ``positive``,
``zero_constrained``, ``zero_no_reason``.
"""

import geopandas as gpd
import numpy as np
import pandas as pd

from ogw.transform.snapshot import add_provenance, latest_complete  # noqa: F401

UTILITY = "aes"
LAYERS = {"layer0": "generation", "layer1": "load"}

# stored in kW, see findings #7 and #14. dashboard labels don't match.
KW_FIELDS = ["si_der_in_queue", "circuit_max_hc", "station_max_hc"]


def ic_max_status(df: pd.DataFrame) -> pd.Series:
    """Label what each ``ic_max`` value means.

    Parameters
    ----------
    df : pandas.DataFrame
        Raw AES rows with ``ic_max``, ``phase_count``, ``ic_max_constr``.

    Returns
    -------
    pandas.Series
        One of ``not_analyzed``, ``positive``, ``zero_constrained``,
        ``zero_no_reason``.

    Notes
    -----
    AES only analyzes 3 phase lines. Everything under 3 phase comes back as
    0 with no constraint, which means not studied, not no capacity.
    """
    analyzed = df["phase_count"] == 3
    zero = df["ic_max"] == 0
    # blank labels count as missing, same as NULLIF(TRIM(...), '') in the sql
    has_constr = df["ic_max_constr"].fillna("").astype(str).str.strip() != ""
    return pd.Series(
        np.select(
            [~analyzed, df["ic_max"] > 0, zero & has_constr, zero & ~has_constr],
            ["not_analyzed", "positive", "zero_constrained", "zero_no_reason"],
            default=None,
        ),
        index=df.index,
        dtype="string",
    )


def clean(raw: gpd.GeoDataFrame, kind: str, manifest: dict) -> gpd.GeoDataFrame:
    """Add shared, unit-fixed and flag columns to raw AES rows.

    Parameters
    ----------
    raw : geopandas.GeoDataFrame
        Every feature from one snapshot, raw columns.
    kind : str
        ``generation`` or ``load``.
    manifest : dict
        The snapshot's manifest.

    Returns
    -------
    geopandas.GeoDataFrame
        Raw columns plus shared and AES-specific columns.
    """
    df = raw.copy()
    add_provenance(df, UTILITY, kind, manifest)
    df["layer"] = kind
    df["analyzed"] = df["phase_count"] == 3
    df["ic_max_status"] = ic_max_status(df)
    # null where not analyzed, so a 0 always means a real 0
    df["ic_max_mw"] = df["ic_max"].where(df["analyzed"])
    for f in KW_FIELDS:
        df[f"{f}_mw"] = df[f] / 1000

    df["capacity_mw"] = df["ic_max_mw"]
    df["capacity_status"] = df["ic_max_status"]
    df["at_study_limit"] = False
    df["limiting_factor"] = df["ic_max_constr"]
    return df
