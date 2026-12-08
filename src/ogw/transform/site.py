"""Write the web map's infrastructure layers and CSV downloads.

Reads ``data/interim/infra/*.parquet``, keeps Ohio plus a small border
buffer, and writes to ``site/data/``:

- ``<layer>.geojson``: small, rounded, only the fields the popup shows.
- ``<layer>.csv``: the same rows with every published field and lat/lon.
- ``layers.json``: row counts, sources, licences and dates for the page.

Peeringdb rows are left out until its terms are checked, and the public
release also drops peeringdb from ``also_in``. The public release leaves out
the 2021 HIFLD substation mirror.

Examples
--------
::

    uv run python -m ogw.transform.site
"""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

from ogw.settings import CRS_ALBERS, CRS_WGS84, INTERIM, ROOT
from ogw.sources import source

SITE_DATA = ROOT / "site" / "data"
INFRA = INTERIM / "infra"
BUFFER_M = 5_000  # keep things just over the border, lines cross it
PRECISION = 1e-5  # ~1 m, enough for a web map

# layer -> (interim file, codebook keys, fields for the popup)
LAYERS = {
    "counties": ("counties", ["census_tiger"], ["geoid", "county", "state"]),
    "plants": (
        "plants",
        ["pudl_eia860"],
        [
            "plant_name",
            "plant_id_eia",
            "mapped_county",
            "status_group",
            "fuel",
            "fuels",
            "capacity_mw",
            "utility",
            "first_planned_date",
        ],
    ),
    "transmission": (
        "transmission",
        ["hifld_transmission"],
        ["voltage_kv", "volt_class", "owner", "status", "sub_1", "sub_2"],
    ),
    "substations": (
        "substations_osm",
        ["osm_substations"],
        ["name", "operator", "substation", "max_kv"],
    ),
    "substations_hifld": (
        "substations_hifld",
        ["hifld_substations"],
        ["name", "city", "type", "status", "lines", "max_kv", "min_kv"],
    ),
    "datacenters": (
        "datacenters",
        ["osm_datacenters", "epa_echo_datacenters"],
        ["name", "operator", "source", "city", "also_in"],
    ),
}


def ohio_area() -> shapely.Geometry:
    """Return Ohio buffered by ``BUFFER_M``, in WGS84."""
    states = gpd.read_parquet(INFRA / "states.parquet")
    oh = states[states["state"] == "OH"].to_crs(CRS_ALBERS).buffer(BUFFER_M)
    return oh.to_crs(CRS_WGS84).iloc[0]


def clip(gdf: gpd.GeoDataFrame, area: shapely.Geometry) -> gpd.GeoDataFrame:
    """Keep rows touching ``area``. Whole features, lines aren't cut."""
    return gdf[gdf.intersects(area)].reset_index(drop=True)


def _plain(v):
    """Make a value json safe: dates to iso text, NaN to None."""
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    if hasattr(v, "item"):
        return v.item()
    return v


def to_geojson(gdf: gpd.GeoDataFrame, fields: list[str]) -> dict:
    """Small geojson: rounded coordinates, only ``fields``, nulls dropped."""
    geoms = shapely.set_precision(gdf.geometry.values, PRECISION)
    feats = []
    for i, geom in enumerate(geoms):
        props = {f: _plain(gdf[f].iat[i]) for f in fields}
        feats.append(
            {
                "type": "Feature",
                "geometry": json.loads(shapely.to_geojson(geom)),
                "properties": {k: v for k, v in props.items() if v is not None},
            }
        )
    return {"type": "FeatureCollection", "features": feats}


def to_csv(gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    """Table for download: lat/lon for points, wkt dropped for lines."""
    df = pd.DataFrame(gdf.drop(columns="geometry"))
    if (gdf.geom_type == "Point").all() and "latitude" not in df:
        df["lat"] = gdf.geometry.y.round(5)
        df["lon"] = gdf.geometry.x.round(5)
    return df


PUBLIC_LAYERS = ("counties", "plants", "transmission", "substations", "datacenters")


def _drop_source(also_in: pd.Series, name: str) -> pd.Series:
    """Remove one source from the comma-separated ``also_in`` lists."""
    parts = also_in.fillna("").str.split(", ")
    kept = parts.map(lambda s: ", ".join(x for x in s if x and x != name))
    return kept.where(kept != "")


def build_layer(
    name: str, area: shapely.Geometry, out_dir: Path = SITE_DATA, public: bool = False
) -> dict:
    """Write one layer's geojson + csv and return its info for layers.json."""
    file, keys, fields = LAYERS[name]
    gdf = clip(gpd.read_parquet(INFRA / f"{file}.parquet"), area)
    if name == "counties":
        gdf = gdf.loc[gdf["state"] == "OH"].reset_index(drop=True)
        gdf = gdf.assign(geometry=gdf.geometry.simplify(0.0008))
    if name == "plants":
        counties = gpd.read_parquet(INFRA / "counties.parquet")
        matches = gpd.sjoin(gdf[["geometry"]], counties, predicate="within")
        single_matches = matches.loc[~matches.index.duplicated(keep=False), "county"]
        gdf["mapped_county"] = single_matches.reindex(gdf.index)
    if name == "datacenters":
        gdf = gdf[gdf["source"] != "peeringdb"].reset_index(drop=True)
        if public:
            gdf["also_in"] = _drop_source(gdf["also_in"], "peeringdb")
    if name == "transmission":
        # ~20 m simplify keeps the shape and cuts the file a lot
        gdf = gdf.assign(geometry=gdf.geometry.simplify(0.0002))

    gj = out_dir / f"{name}.geojson"
    gj.write_text(json.dumps(to_geojson(gdf, fields), separators=(",", ":")))
    csv = out_dir / f"{name}.csv"
    to_csv(gdf).to_csv(csv, index=False)

    srcs = [source(k) for k in keys]
    return {
        "rows": len(gdf),
        "geojson": gj.name,
        "csv": csv.name,
        "csv_mb": round(csv.stat().st_size / 1e6, 2),
        "sources": [
            {
                "name": s["name"],
                "publisher": s.get("publisher"),
                "licence": s.get("licence"),
                "vintage": s.get("vintage"),
                "landing_page": s.get("landing_page", s.get("url")),
            }
            for s in srcs
        ],
        "snapshot_ids": sorted(set(gdf["snapshot_id"].astype(str))) if "snapshot_id" in gdf else [],
    }


def main() -> None:
    """Write every layer and ``layers.json``, print sizes."""
    parser = argparse.ArgumentParser(description="Write site layers.")
    parser.add_argument(
        "--public-baseline", action="store_true", help="export the public release layers"
    )
    args = parser.parse_args()
    out_dir = SITE_DATA.with_name("public-data") if args.public_baseline else SITE_DATA
    names = PUBLIC_LAYERS if args.public_baseline else LAYERS
    out_dir.mkdir(parents=True, exist_ok=True)
    area = ohio_area()
    info = {name: build_layer(name, area, out_dir, args.public_baseline) for name in names}
    (out_dir / "layers.json").write_text(json.dumps(info, indent=1) + "\n")
    for name, i in info.items():
        gj = out_dir / i["geojson"]
        print(
            f"{name}: {i['rows']:,} rows, geojson {gj.stat().st_size / 1e6:.1f} MB, "
            f"csv {i['csv_mb']} MB"
        )


if __name__ == "__main__":
    main()
