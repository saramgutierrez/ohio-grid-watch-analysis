"""Clean AEP Ohio hosting capacity.

Ohio rows only (``STATE_ABBR == 'OH'``). Keeps every raw column. Adds the
shared columns (see :mod:`ogw.transform.snapshot`) and ``*_mw`` for the kW
fields.

``capacity_status`` values: ``missing``, ``at_study_limit``, ``positive``,
``zero_constrained``, ``zero_no_reason``.
"""

import geopandas as gpd
import numpy as np
import pandas as pd

from ogw.transform.snapshot import add_provenance

UTILITY = "aep"

# aep only studies up to 7,500 kW. a cell at 7,500 has no limit found below
# that, so the real capacity is at least 7.5 MW. findings #21.
STUDY_LIMIT_KW = 7500

FIELDS = {
    "load": {"hc": "HCLOAD", "cause": "ICMAX_CON_LOAD", "suffix": "HCLOAD"},
    "generation": {"hc": "HCGEN", "cause": "ICMAX_CON_GEN", "suffix": "HCGEN"},
}
DER_KW = [
    "DER_APPROVED_CAPACITY",
    "DER_INSERVICE_CAPACITY",
    "DER_QUEUED_CAPACITY",
    "DER_TOTAL_CAPACITY",
]


def capacity_status(hc: pd.Series, cause: pd.Series) -> pd.Series:
    """Label what each AEP capacity value means.

    Parameters
    ----------
    hc : pandas.Series
        ``HCLOAD`` or ``HCGEN``, kW.
    cause : pandas.Series
        Matching limiting constraint.

    Returns
    -------
    pandas.Series
        One of ``missing``, ``at_study_limit``, ``positive``,
        ``zero_constrained``, ``zero_no_reason``.
    """
    label = cause.fillna("").astype(str).str.strip()
    has_cause = (label != "") & (label != "No Limiting Constraint")
    return pd.Series(
        np.select(
            [hc.isna(), hc >= STUDY_LIMIT_KW, hc > 0, (hc == 0) & has_cause, hc == 0],
            ["missing", "at_study_limit", "positive", "zero_constrained", "zero_no_reason"],
            default=None,
        ),
        index=hc.index,
        dtype="string",
    )


def clean(raw: gpd.GeoDataFrame, kind: str, manifest: dict) -> gpd.GeoDataFrame:
    """Keep Ohio rows, add shared and MW columns.

    Parameters
    ----------
    raw : geopandas.GeoDataFrame
        Every feature from one snapshot, raw columns.
    kind : str
        ``load`` or ``generation``.
    manifest : dict
        The snapshot's manifest.

    Returns
    -------
    geopandas.GeoDataFrame
        Ohio rows, raw columns plus shared and ``*_mw`` columns.
    """
    f = FIELDS[kind]
    # service also has indiana michigan power
    df = raw[raw["STATE_ABBR"] == "OH"].copy()
    add_provenance(df, UTILITY, kind, manifest)

    for col in [f["hc"], f"MAX_{f['suffix']}", f"CIRCUIT_MAX_{f['suffix']}"]:
        df[f"{col.lower()}_mw"] = df[col] / 1000
    df[f"station_max_{f['suffix'].lower()}_mw"] = df[f"STATION_MAX_{f['suffix']}"] / 1000
    for col in DER_KW:
        df[f"{col.lower()}_mw"] = df[col] / 1000

    df["capacity_status"] = capacity_status(df[f["hc"]], df[f["cause"]])
    df["capacity_mw"] = df[f["hc"]] / 1000
    df["at_study_limit"] = df["capacity_status"] == "at_study_limit"
    df["limiting_factor"] = df[f["cause"]]
    return df
