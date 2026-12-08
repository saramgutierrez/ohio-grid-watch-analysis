"""Offline tests for the infrastructure transform helpers."""

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point, box

from ogw.transform import infra, site


def test_osm_voltage_max_kv():
    """Free text volts -> highest value in kV, junk ignored."""
    assert infra._max_kv("138000;69000") == 138
    assert infra._max_kv("345000, 138000") == 345
    assert infra._max_kv("medium") is None
    assert infra._max_kv(None) is None


def test_hifld_unknown_voltage_is_null():
    """-999999 and 0 mean unknown."""
    out = infra._clean_volts(pd.Series([-999999, 0, 138]))
    assert out.isna().tolist() == [True, True, False]


def test_plants_split_by_status_and_main_fuel():
    """Running units and a planned expansion are separate rows, fuel = most MW."""
    gens = pd.DataFrame(
        {
            "plant_id_eia": [1, 1, 1, 2],
            "status_group": ["operating", "operating", "proposed", "operating"],
            "fuel_type_code_pudl": ["gas", "oil", "gas", "solar"],
            "capacity_mw": [500.0, 20.0, 300.0, 50.0],
            "plant_name_eia": ["a", "a", "a", "b"],
            "current_planned_generator_operating_date": [None, None, "2028-06-01", None],
            "utility_name_eia": ["u"] * 4,
            "state": ["OH"] * 4,
            "county": ["c"] * 4,
            "latitude": [40.0] * 4,
            "longitude": [-82.0] * 4,
            "report_date": ["2026-01-01"] * 4,
            "data_maturity": ["monthly_update"] * 4,
        }
    )
    out = infra.plants(gens, "snap").set_index(["plant_id_eia", "status_group"])
    assert len(out) == 3
    assert out.loc[(1, "operating"), "capacity_mw"] == 520
    assert out.loc[(1, "operating"), "fuel"] == "gas"
    assert out.loc[(1, "operating"), "fuels"] == "gas, oil"
    assert out.loc[(1, "proposed"), "first_planned_date"] == "2028-06-01"


def test_clip_keeps_whole_features():
    """Points outside the area go, nothing is cut."""
    gdf = gpd.GeoDataFrame({"a": [1, 2]}, geometry=[Point(0.5, 0.5), Point(5, 5)], crs=4326)
    assert site.clip(gdf, box(0, 0, 1, 1))["a"].tolist() == [1]
