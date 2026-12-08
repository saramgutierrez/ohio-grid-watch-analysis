"""Check that prebuilt tiles preserve grid properties and utility boundaries."""

import json

import geopandas as gpd
import h3

from ogw.transform.capacity_tiles import SELECTIONS, build_capacity_tiles


def test_prebuilt_grid_combines_hexagons_and_edges(tmp_path):
    """The statewide tile carries both layers with their original meaning."""
    cell = h3.latlng_to_cell(39.9612, -83.0017, 8)
    neighbor = min(set(h3.grid_disk(cell, 1)) - {cell})
    snapshot = {
        "meta": {
            "utilities": ["aep", "aes"],
            "limits": ["Thermal Loading"],
            "status_codes": {"0": "value", "3": "not_analyzed"},
        },
        "h3": [cell, neighbor],
        "utility": [0, 1],
        "load_status": [0, 3],
        "load_mw": [2.25, None],
        "load_value_utility": ["aep", None],
        "load_limit": [0, None],
        "gen_status": [None, 0],
        "gen_mw": [None, 3.5],
        "gen_value_utility": [None, "aes"],
    }
    for name in SELECTIONS:
        suffix = "" if name == "all" else f"_{name}"
        (tmp_path / f"hca_h3_r8{suffix}.json").write_text(json.dumps(snapshot))
    index = build_capacity_tiles(tmp_path)
    manifest = json.loads(index.read_text())
    assert manifest["grids"]["all"] == {
        "counts": {"load": 2, "generation": 1},
        "limits": ["Thermal Loading"],
    }

    tile_root = index.parent / manifest["version"] / "all" / "6"
    tile = max(tile_root.rglob("*.pbf"), key=lambda path: path.stat().st_size)
    hexes = gpd.read_file(tile, layer="hex", engine="pyogrio").set_index("cell")
    assert hexes.loc[cell, "load_mw"] == 2.25
    assert hexes.loc[cell, "load_limit"] == 0
    assert hexes.loc[neighbor, "load_status"] == "not_analyzed"
    assert hexes.loc[neighbor, "load_color"] == "aes"
    assert hexes.loc[neighbor, "gen_mw"] == 3.5
    edges = gpd.read_file(tile, layer="utility_edges", engine="pyogrio")
    assert len(edges) == 1
    assert edges["load"].all()
    assert not edges["gen"].any()

    assert build_capacity_tiles(tmp_path) == index
    assert json.loads(index.read_text()) == manifest
