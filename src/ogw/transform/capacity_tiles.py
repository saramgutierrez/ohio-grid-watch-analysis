"""Prebuild web vector tiles from the compact hosting-capacity exports."""

import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import h3
from shapely.geometry import LineString, Polygon

from ogw.settings import ROOT

MIN_ZOOM = 4
MAX_ZOOM = 12
TILE_VERSION = 1
SELECTIONS = ("all", "aep", "aes", "duke", "firstenergy")
SCENARIOS = {"load": "load", "gen": "generation"}


def _features(snapshot):
    meta = snapshot["meta"]
    records, polygons = [], []
    counts = dict.fromkeys(SCENARIOS.values(), 0)
    for i, cell in enumerate(snapshot["h3"]):
        if all(snapshot[f"{prefix}_status"][i] is None for prefix in SCENARIOS):
            continue
        utility = meta["utilities"][snapshot["utility"][i]]
        properties = {"cell": cell, "utility": utility}
        for prefix, kind in SCENARIOS.items():
            code = snapshot[f"{prefix}_status"][i]
            if code is None:
                continue
            counts[kind] += 1
            winner = snapshot[f"{prefix}_value_utility"][i] or ""
            limits = snapshot.get(f"{prefix}_limit")
            limit = limits[i] if limits is not None else None
            properties.update(
                {
                    f"{prefix}_winner": winner,
                    f"{prefix}_color": winner or ("multiple" if "+" in utility else utility),
                    f"{prefix}_status": meta["status_codes"][str(code)],
                    f"{prefix}_mw": snapshot[f"{prefix}_mw"][i],
                    f"{prefix}_limit": -1 if limit is None else limit,
                }
            )
        records.append(properties)
        polygons.append(Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(cell)]))
    return records, polygons, counts


def _boundaries(records):
    cells = {record["cell"]: record for record in records}
    for cell, first in cells.items():
        for neighbor in h3.grid_disk(cell, 1):
            if neighbor <= cell or neighbor not in cells:
                continue
            second = cells[neighbor]
            flags = {}
            for prefix in SCENARIOS:
                key = f"{prefix}_color"
                flags[prefix] = key in first and key in second and first[key] != second[key]
            if any(flags.values()):
                edge = h3.cells_to_directed_edge(cell, neighbor)
                yield {
                    **flags,
                    "geometry": LineString(
                        [(lng, lat) for lat, lng in h3.directed_edge_to_boundary(edge)]
                    ),
                }


def _write_tiles(frame, path, layer):
    frame.to_file(
        path,
        layer=layer,
        engine="pyogrio",
        driver="MVT",
        index=False,
        dataset_options={
            "MINZOOM": MIN_ZOOM,
            "MAXZOOM": MAX_ZOOM,
            "COMPRESS": "YES",
            # Keep every feature and use the same coordinate grid as MapLibre.
            "MAX_SIZE": 16_000_000,
            "MAX_FEATURES": 200_000,
            "EXTENT": 8192,
            "SIMPLIFICATION": 0,
        },
    )


def _write_grid(snapshot, target, scratch):
    records, polygons, counts = _features(snapshot)
    frame = gpd.GeoDataFrame(records, geometry=polygons, crs=4326)
    _write_tiles(frame, target, "hex")
    edges = list(_boundaries(records)) if len(snapshot["meta"]["utilities"]) > 1 else []
    if edges:
        edge_frame = gpd.GeoDataFrame(edges, geometry="geometry", crs=4326)
        _write_tiles(edge_frame, scratch, "utility_edges")
        for tile in scratch.rglob("*.pbf"):
            output = target / tile.relative_to(scratch)
            if output.exists():
                # MVT stores its layers as repeated protobuf fields. Joining two
                # messages yields one tile with both layers.
                merged = gzip.decompress(output.read_bytes()) + gzip.decompress(tile.read_bytes())
                output.write_bytes(gzip.compress(merged, mtime=0))
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tile, output)
    return {"counts": counts, "limits": snapshot["meta"].get("limits", [])}


def build_capacity_tiles(site_data: Path) -> Path:
    """Export a versioned tile directory and publish its index after the build."""
    sources = {
        selection: (
            site_data / ("hca_h3_r8.json" if selection == "all" else f"hca_h3_r8_{selection}.json")
        ).read_bytes()
        for selection in SELECTIONS
    }
    fingerprint = hashlib.sha256(str(TILE_VERSION).encode())
    for content in sources.values():
        fingerprint.update(content)
    version = fingerprint.hexdigest()[:16]
    root = site_data / "capacity-tiles"
    root.mkdir(exist_ok=True)
    published = root / version
    with TemporaryDirectory(dir=root) as directory:
        scratch = Path(directory)
        if not published.exists():
            build = scratch / version
            build.mkdir()
            grids = {
                name: _write_grid(json.loads(content), build / name, scratch / f"{name}-edges")
                for name, content in sources.items()
            }
            manifest = {
                "schema": TILE_VERSION,
                "version": version,
                "minzoom": MIN_ZOOM,
                "maxzoom": MAX_ZOOM,
                "grids": grids,
            }
            bounds = json.loads((build / "all" / "metadata.json").read_text())["bounds"]
            manifest["bounds"] = [float(value) for value in bounds.split(",")]
            (build / "index.json").write_text(json.dumps(manifest, separators=(",", ":")))
            try:
                build.rename(published)
            except OSError:
                # An identical concurrent build may have published its complete directory.
                if not (published / "index.json").is_file():
                    raise
        manifest_file = scratch / "index.json"
        shutil.copyfile(published / "index.json", manifest_file)
        manifest_file.replace(root / "index.json")
    return root / "index.json"


def main() -> None:
    """Build tiles from the existing research exports without refetching data."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-data", type=Path, default=ROOT / "site" / "data")
    print(build_capacity_tiles(parser.parse_args().site_data))


if __name__ == "__main__":
    main()
