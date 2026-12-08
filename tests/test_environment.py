# tests/test_environment.py
"""Smoke tests for the package and its local dependencies."""

import json
import os

import pytest


def test_package_imports():
    """The package resolves its snapshot path in a clean checkout."""
    import ogw  # noqa: F401
    from ogw.settings import RAW, ROOT

    assert (ROOT / "pyproject.toml").is_file()
    assert RAW == ROOT / "data" / "raw"


def test_geospatial_stack():
    """GeoPandas can build a frame and reproject it."""
    import geopandas as gpd
    from shapely.geometry import Point

    gdf = gpd.GeoDataFrame(geometry=[Point(-82.99, 39.96)], crs=4326)
    assert gdf.to_crs(3857).crs.to_epsg() == 3857


def test_codebook_parses():
    """The required utility entries pass source validation."""
    from ogw.sources import load_sources

    assert {"hca_aep", "hca_aes", "hca_duke", "hca_firstenergy"} <= set(load_sources())


@pytest.mark.skipif(not os.environ.get("PGPASSWORD"), reason="no db env")
def test_postgis_alive():
    """Local PostGIS container answers and has the extension enabled."""
    import sqlalchemy as sa

    from ogw.settings import pg_url

    engine = sa.create_engine(pg_url())
    with engine.connect() as conn:
        version = conn.execute(sa.text("SELECT PostGIS_Version()")).scalar()
    assert version, "PostGIS extension is not enabled"


def test_duckdb_sample_query(tmp_path):
    """DuckDB can run the documented AES check on a local response."""
    import duckdb

    from ogw.settings import ROOT

    sample = tmp_path / "load.json"
    attributes = {
        "OBJECTID": 1,
        "GRID_ID": "example",
        "phase_count": 1,
        "ic_max": 0,
        "ic_max_constr": "",
    }
    sample.write_text(json.dumps({"features": [{"attributes": attributes}]}), encoding="utf-8")
    query = (ROOT / "docs/sources/aes_load_sample.sql").read_text(encoding="utf-8")
    with duckdb.connect() as connection:
        result = connection.execute(query, [str(sample)])
        row = dict(
            zip([column[0] for column in result.description], result.fetchone(), strict=True)
        )
    assert row["zero_rows"] == 1
    assert row["zero_without_analysis"] == 1
