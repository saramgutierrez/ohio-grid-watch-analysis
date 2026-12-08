"""Clean FirstEnergy Ohio hosting capacity.

Keeps every raw column. Adds the shared columns (see
:mod:`ogw.transform.snapshot`) and ``at_5`` for values sitting at 5 MW.

``capacity_status`` values: ``positive``, ``missing_result``.
"""

import geopandas as gpd
import numpy as np
import pandas as pd

from ogw.transform.snapshot import add_provenance

UTILITY = "firstenergy"

FIELDS = {
    "load": {"cap": "LF_LOAD_CAPACITY", "cause": "LF_HOST_LOAD_CAUSE"},
    "generation": {"cap": "LF_HOSTING_CAPACIT", "cause": "LF_HOST_CAP_CAUSE"},
    "battery": {"cap": "LF_HOSTING_BATTERY", "cause": "LF_HOST_BATTERY_CAUSE"},
}

# limiting factor label -> hidden field with that limit's result. findings #29.
CAUSE_FIELD = {
    "Thermal for Gen": "THERMAL_FOR_GEN",
    "Ground Fault Overvoltage 3V0": "THREE_V0",
    "Primary Voltage Deviation": "PRIM_VOLT_DEVI",
    "Thermal for Load": "THERMAL_FOR_LOAD",
}

# shown when the named limit's result is 0 (missing). findings #29.
STAND_IN = 0.16


def named_result(df: pd.DataFrame, cause: str) -> pd.Series:
    """Return the hidden result for each row's own limiting factor.

    Parameters
    ----------
    df : pandas.DataFrame
        Raw FirstEnergy rows.
    cause : str
        Limiting factor column.

    Returns
    -------
    pandas.Series
        The hidden field named by the limiting factor, NaN if the label
        has no matching field (e.g. "Sub Thermal for Load").
    """
    out = pd.Series(np.nan, index=df.index)
    for label, field in CAUSE_FIELD.items():
        rows = df[cause] == label
        out[rows] = df.loc[rows, field]
    return out


def clean(raw: gpd.GeoDataFrame, kind: str, manifest: dict) -> gpd.GeoDataFrame:
    """Add shared columns, null out the 0.16 stand-ins.

    Parameters
    ----------
    raw : geopandas.GeoDataFrame
        Every feature from one snapshot, raw columns.
    kind : str
        ``load``, ``generation`` or ``battery``.
    manifest : dict
        The snapshot's manifest.

    Returns
    -------
    geopandas.GeoDataFrame
        Raw columns plus shared columns and ``at_5``.
    """
    f = FIELDS[kind]
    df = raw.copy()
    add_provenance(df, UTILITY, kind, manifest)

    # the named limit has no result, the map shows 0.16 instead
    stand_in = (named_result(df, f["cause"]) == 0) & np.isclose(df[f["cap"]], STAND_IN)
    df["capacity_status"] = pd.Series(
        np.where(stand_in, "missing_result", "positive"), index=df.index, dtype="string"
    )
    df["capacity_mw"] = df[f["cap"]].where(~stand_in)
    # most hidden limits top out at 5. may be a study limit, not confirmed. findings #16.
    df["at_5"] = np.isclose(df[f["cap"]], 5.0)
    df["at_study_limit"] = False
    df["limiting_factor"] = df[f["cause"]]
    return df
