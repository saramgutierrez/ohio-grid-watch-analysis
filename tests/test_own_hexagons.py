"""Check the own-hexagon archive round trip and its tiles."""

import json

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from ogw.transform import own_hexagons as own


def _shapes():
    square = lambda x, y: Polygon([(x, y), (x + 0.01, y), (x + 0.01, y + 0.01), (x, y + 0.01)])  # noqa: E731
    rows = [
        ("aep", "value", 2.5, "Thermal", "at_least", 7.5, "Voltage"),
        ("aes", "not_analyzed", None, None, "value", 0.0, "Thermal"),
        ("duke", "value", 1.2, None, None, None, None),
        ("firstenergy", "missing_result", None, None, "value", 3.0, "Protection"),
    ]
    frame = gpd.GeoDataFrame(
        rows,
        columns=own.COLUMNS,
        geometry=[square(-83 + i * 0.02, 40) for i in range(len(rows))],
        crs=4326,
    )
    return frame


def _write(path, shapes, summary=None):
    from zipfile import ZipFile

    geojson = path.parent / own.SHAPES
    shapes.to_file(geojson, driver="GeoJSON", engine="pyogrio")
    with ZipFile(path, "w") as archive:
        archive.write(geojson, own.SHAPES)
        archive.writestr(own.SUMMARY, json.dumps(summary or own.summarize(shapes)))


def test_archive_counts_match_summary(tmp_path):
    """The summary is the status count of the shapes, per utility and scenario."""
    archive = tmp_path / "own.zip"
    _write(archive, _shapes())
    shapes, summary = own.read_archive(archive)
    assert len(shapes) == 4
    assert summary["sources"]["aes"]["load"]["cells"] == {"not_analyzed": 1}
    assert summary["sources"]["duke"]["generation"]["cells"] == {}


def test_archive_rejects_a_stale_summary(tmp_path):
    """A summary from different shapes fails the check."""
    shapes = _shapes()
    stale = own.summarize(shapes.iloc[:3])
    archive = tmp_path / "own.zip"
    _write(archive, shapes, {"sources": {**stale["sources"], "firstenergy": {}}})
    with pytest.raises(ValueError, match="summary"):
        own.read_archive(archive)


def test_tiles_carry_grid_fields(tmp_path):
    """Tiles use the grid's field names so popups read them unchanged."""
    archive = tmp_path / "own.zip"
    _write(archive, _shapes())
    index = own.build_own_tiles(tmp_path / "site", archive)
    manifest = json.loads(index.read_text())
    assert set(manifest["grids"]) == {"all", *own.UTILITIES}
    assert manifest["grids"]["all"]["counts"] == {"load": 4, "generation": 3}
    assert manifest["grids"]["aep"]["limits"] == ["Thermal", "Voltage"]
    tile = next((index.parent / manifest["version"] / "all").rglob("*.pbf"))
    layer = gpd.read_file(tile, engine="pyogrio", layer="hex")
    assert {"utility", "load_status", "load_mw", "load_limit"} <= set(layer.columns)
    # one utility per hexagon: the map reads color and source from utility
    assert not {"cell", "load_winner", "load_color"} & set(layer.columns)
    assert (tmp_path / "site" / own.SUMMARY).is_file()
