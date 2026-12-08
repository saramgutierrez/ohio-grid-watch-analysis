"""Offline tests for the aep, firstenergy and duke cleaners, on made-up rows."""

import geopandas as gpd
import pytest
from shapely.geometry import Point

from ogw.transform import aep, duke, firstenergy

MANIFEST = {
    "snapshot_id": "2026-01-01T000000Z",
    "source_last_edit_at": "2026-11-11T00:00:00+00:00",
}


def _gdf(rows):
    return gpd.GeoDataFrame(rows, geometry=[Point(-83, 40)] * len(rows), crs=4326)


def test_aep():
    """Ohio only, 7,500 kW = study limit, kW -> MW, zeros by cause."""
    base = {
        "STATION_MAX_HCLOAD": 7500.0,
        "CIRCUIT_MAX_HCLOAD": 7500.0,
        "MAX_HCLOAD": 0.0,
        "DER_APPROVED_CAPACITY": 0.0,
        "DER_INSERVICE_CAPACITY": 250.0,
        "DER_QUEUED_CAPACITY": 0.0,
        "DER_TOTAL_CAPACITY": 250.0,
    }
    rows = [
        {**base, "STATE_ABBR": "OH", "HCLOAD": 7500.0, "ICMAX_CON_LOAD": "No Limiting Constraint"},
        {**base, "STATE_ABBR": "OH", "HCLOAD": 1200.0, "ICMAX_CON_LOAD": "Thermal Loading"},
        {**base, "STATE_ABBR": "OH", "HCLOAD": 0.0, "ICMAX_CON_LOAD": "Abnormal Voltages"},
        {**base, "STATE_ABBR": "OH", "HCLOAD": 0.0, "ICMAX_CON_LOAD": "No Limiting Constraint"},
        {**base, "STATE_ABBR": "OH", "HCLOAD": None, "ICMAX_CON_LOAD": None},
        {**base, "STATE_ABBR": "MI", "HCLOAD": 500.0, "ICMAX_CON_LOAD": "Thermal Loading"},
    ]
    df = aep.clean(_gdf(rows), "load", MANIFEST)

    assert len(df) == 5
    assert df["capacity_status"].tolist() == [
        "at_study_limit",
        "positive",
        "zero_constrained",
        "zero_no_reason",
        "missing",
    ]
    assert df["at_study_limit"].tolist() == [True, False, False, False, False]
    assert df["capacity_mw"].iloc[1] == 1.2
    assert df["der_inservice_capacity_mw"].iloc[0] == 0.25


def test_firstenergy():
    """0.16 with the named limit at 0 -> missing_result, null. real 0.16 kept."""
    hidden = {"THERMAL_FOR_GEN": 5.0, "THREE_V0": 1.7, "PRIM_VOLT_DEVI": 5.0}
    cols = ["THERMAL_FOR_LOAD", "LF_LOAD_CAPACITY", "LF_HOST_LOAD_CAUSE"]
    vals = [
        (3.3, 3.3, "Thermal for Load"),
        (0.0, 0.16, "Thermal for Load"),
        (0.16, 0.16, "Thermal for Load"),
        (0.0, 0.16, "Sub Thermal for Load"),
        (5.0, 5.0, "Thermal for Load"),
    ]
    rows = [{**hidden, **dict(zip(cols, v, strict=True))} for v in vals]
    df = firstenergy.clean(_gdf(rows), "load", MANIFEST)

    assert df["capacity_status"].tolist() == [
        "positive",
        "missing_result",
        "positive",
        "positive",  # sub thermal: the limit isn't in the data, can't tell
        "positive",
    ]
    assert df["capacity_mw"].isna().tolist() == [False, True, False, False, False]
    assert df["at_5"].tolist() == [False, False, False, False, True]


def test_duke():
    """Map value = area minimum, zero / positive / missing, quarter, queue."""
    rows = [
        {"min_load_v": 1.5, "circuit_load_capacity_v": 3.6, "spot_load_v": 0.0},
        {"min_load_v": 0.0, "circuit_load_capacity_v": 1.2, "spot_load_v": 577.2},
        {"min_load_v": None, "circuit_load_capacity_v": None, "spot_load_v": None},
    ]
    df = duke.clean(_gdf(rows), "load", MANIFEST)

    assert df["capacity_status"].tolist() == ["positive", "zero", "missing"]
    assert (df["quarter"] == "2026Q4").all()
    assert df["queued_mw"].iloc[1] == pytest.approx(577.2)
    # map value is the area minimum, circuit value kept separately
    assert df["capacity_mw"].iloc[0] == 1.5
    assert df["circuit_capacity_mw"].iloc[0] == 3.6
