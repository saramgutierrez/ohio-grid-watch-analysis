"""Clean infrastructure data: power plants, lines, substations, data centers.

Reads the latest complete raw snapshot of each source, writes one table per
layer to ``data/interim/infra/<layer>.parquet`` covering the six states.
Each table keeps ``source`` and ``snapshot_id`` so rows trace back to raw.

Examples
--------
::

    uv run python -m ogw.transform.infra
"""

import argparse
import json
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

from ogw.settings import CRS_ALBERS, CRS_WGS84, INTERIM, RAW, ROOT, STATE_FIPS, STATES
from ogw.transform.snapshot import latest_complete, read_snapshot

OUT = INTERIM / "infra"

# eia operational status codes -> plain groups
STATUS_GROUP = {
    "OP": "operating",
    "SB": "operating",  # standby, can run
    "OA": "out_of_service",
    "OS": "out_of_service",
    "RE": "retired",
}
# everything else in eia's 'proposed' bucket: P, L, T, U, V, TS, OT, CN, IP
PROPOSED = "proposed"

# sources within this distance count as the same data center
MATCH_M = 500


def snap(key: str) -> Path:
    """Return the latest complete raw snapshot for a codebook key."""
    return latest_complete(RAW / key, kinds=("full", "files"))


def _manifest(folder: Path) -> dict:
    return json.loads((folder / "manifest.json").read_text())


def region() -> gpd.GeoDataFrame:
    """Return the six study states as polygons, from census counties.

    Returns
    -------
    geopandas.GeoDataFrame
        One row per state, ``state`` (postal code) and geometry, WGS84.
    """
    return counties().dissolve("state", as_index=False)[["state", "geometry"]]


def counties() -> gpd.GeoDataFrame:
    """Return counties in the six states.

    Returns
    -------
    geopandas.GeoDataFrame
        ``geoid``, ``state``, ``county``, geometry, WGS84.
    """
    folder = snap("census_tiger")
    zf = folder / "tl_2025_us_county.zip"
    with zipfile.ZipFile(zf) as z:
        shp = next(n for n in z.namelist() if n.endswith(".shp"))
    df = gpd.read_file(f"zip://{zf}!{shp}")
    by_fips = {v: k for k, v in STATE_FIPS.items()}
    df = df[df["STATEFP"].isin(by_fips)]
    out = gpd.GeoDataFrame(
        {
            "geoid": df["GEOID"],
            "state": df["STATEFP"].map(by_fips),
            "county": df["NAMELSAD"],
        },
        geometry=df.geometry,
    ).to_crs(CRS_WGS84)
    n_ohio = (out["state"] == "OH").sum()
    if n_ohio != 88:
        raise ValueError(f"ohio should have 88 counties, got {n_ohio}")
    return out.reset_index(drop=True)


def _in_region(gdf: gpd.GeoDataFrame, states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Keep points inside the six states and add their ``state``."""
    j = gpd.sjoin(gdf, states, predicate="within", how="inner").drop(columns="index_right")
    return j.reset_index(drop=True)


def generators() -> tuple[pd.DataFrame, str]:
    """Return eia generators in the six states for the latest report year.

    Returns
    -------
    tuple of (pandas.DataFrame, str)
        Generators with ``status_group`` added, and the snapshot id.

    Notes
    -----
    The latest year in pudl comes from EIA-860M (``data_maturity`` is
    ``monthly_update`` or ``incremental_ytd``), newer than the last annual
    860. Kept, it has proposed plants the annual file doesn't.
    """
    folder = snap("pudl_eia860")
    cols = [
        "plant_id_eia",
        "generator_id",
        "report_date",
        "data_maturity",
        "plant_name_eia",
        "utility_name_eia",
        "state",
        "county",
        "latitude",
        "longitude",
        "capacity_mw",
        "fuel_type_code_pudl",
        "technology_description",
        "energy_source_code_1",
        "operational_status_code",
        "operational_status",
        "generator_operating_date",
        "current_planned_generator_operating_date",
        "planned_generator_retirement_date",
        "balancing_authority_code_eia",
    ]
    df = pd.read_parquet(folder / "out_eia__yearly_generators.parquet", columns=cols)
    df = df[df["state"].isin(STATES)]
    df = df[df["report_date"] == df["report_date"].max()].copy()
    df["status_group"] = df["operational_status_code"].map(STATUS_GROUP).fillna(PROPOSED)
    return df.reset_index(drop=True), folder.name


def plants(gens: pd.DataFrame, snapshot_id: str) -> gpd.GeoDataFrame:
    """Roll generators up to one row per plant and status group.

    A plant with running units and a planned expansion gets two rows, so a
    proposed gas plant next to a data center shows up as proposed.

    Parameters
    ----------
    gens : pandas.DataFrame
        Output of :func:`generators`.
    snapshot_id : str
        Raw snapshot id, kept on every row.

    Returns
    -------
    geopandas.GeoDataFrame
        ``plant_id_eia``, ``plant_name``, ``status_group``, ``capacity_mw``,
        ``fuel`` (fuel with the most MW), ``fuels``, ``n_generators``,
        ``first_planned_date``, ``utility``, ``state``, ``county``, WGS84 points.
    """
    gens = gens.dropna(subset=["latitude", "longitude"])
    keys = ["plant_id_eia", "status_group"]
    by_fuel = gens.groupby([*keys, "fuel_type_code_pudl"], dropna=False)["capacity_mw"].sum()
    main_fuel = by_fuel.sort_values().groupby(level=keys).tail(1).reset_index(level=2)
    g = gens.groupby(keys)
    out = pd.DataFrame(
        {
            "plant_name": g["plant_name_eia"].first(),
            "capacity_mw": g["capacity_mw"].sum().round(1),
            "fuels": g["fuel_type_code_pudl"].agg(lambda s: ", ".join(sorted(set(s.dropna())))),
            "n_generators": g.size(),
            "first_planned_date": g["current_planned_generator_operating_date"].min(),
            "utility": g["utility_name_eia"].first(),
            "state": g["state"].first(),
            "county": g["county"].first(),
            "latitude": g["latitude"].first(),
            "longitude": g["longitude"].first(),
            "report_date": g["report_date"].first(),
            "data_maturity": g["data_maturity"].first(),
        }
    )
    out["fuel"] = main_fuel["fuel_type_code_pudl"]
    out = out.reset_index()
    out["source"] = "eia860 (pudl)"
    out["snapshot_id"] = snapshot_id
    return gpd.GeoDataFrame(
        out, geometry=gpd.points_from_xy(out["longitude"], out["latitude"]), crs=CRS_WGS84
    )


def _clean_volts(s: pd.Series) -> pd.Series:
    """Hifld uses -999999 and 0 for unknown voltage. Make those null."""
    s = pd.to_numeric(s, errors="coerce")
    return s.where(s > 0)


def _epoch_date(s: pd.Series) -> pd.Series:
    """Hifld dates come as epoch ms or datetimes depending on the reader."""
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_datetime(s, unit="ms").dt.date
    return pd.to_datetime(s).dt.date


def transmission() -> gpd.GeoDataFrame:
    """Return hifld transmission lines touching the six state box.

    Returns
    -------
    geopandas.GeoDataFrame
        ``line_id``, ``voltage_kv`` (null if unknown), ``volt_class``,
        ``owner``, ``status``, ``type``, ``sub_1``, ``sub_2``, ``inferred``,
        ``source_date``, ``val_date``, lines in WGS84.
    """
    raw, m = read_snapshot(snap("hifld_transmission"))
    out = gpd.GeoDataFrame(
        {
            "line_id": raw["ID"].astype(str),
            "voltage_kv": _clean_volts(raw["VOLTAGE"]),
            "volt_class": raw["VOLT_CLASS"],
            "owner": raw["OWNER"],
            "status": raw["STATUS"],
            "type": raw["TYPE"],
            "sub_1": raw["SUB_1"],
            "sub_2": raw["SUB_2"],
            "inferred": raw["INFERRED"],
            "source_date": _epoch_date(raw["SOURCEDATE"]),
            "val_date": _epoch_date(raw["VAL_DATE"]),
            "source": "hifld",
            "snapshot_id": m["snapshot_id"],
        },
        geometry=raw.geometry,
        crs=CRS_WGS84,
    )
    return out


def substations_hifld(states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Return hifld substations in the six states.

    Returns
    -------
    geopandas.GeoDataFrame
        ``sub_id``, ``name``, ``city``, ``county``, ``type``, ``status``,
        ``lines``, ``max_kv``, ``min_kv``, ``source_date``, ``val_date``, points.
    """
    raw, m = read_snapshot(snap("hifld_substations"))
    out = gpd.GeoDataFrame(
        {
            "sub_id": raw["ID"].astype(str),
            "name": raw["NAME"],
            "city": raw["CITY"],
            "county": raw["COUNTY"],
            "type": raw["TYPE"],
            "status": raw["STATUS"],
            "lines": pd.to_numeric(raw["LINES"], errors="coerce").where(lambda s: s >= 0),
            "max_kv": _clean_volts(raw["MAX_VOLT"]),
            "min_kv": _clean_volts(raw["MIN_VOLT"]),
            "source_date": _epoch_date(raw["SOURCEDATE"]),
            "val_date": _epoch_date(raw["VAL_DATE"]),
            "source": "hifld",
            "snapshot_id": m["snapshot_id"],
        },
        geometry=raw.geometry,
        crs=CRS_WGS84,
    )
    # trust the polygon, not the STATE field
    return _in_region(out, states)


def _overpass(key: str) -> tuple[pd.DataFrame, str]:
    """Flatten an overpass json snapshot to one row per element, tags as columns."""
    folder = snap(key)
    data = json.loads((folder / f"{key}.json").read_text())
    rows = []
    for el in data["elements"]:
        # ways and relations come with a center point (out center)
        c = el.get("center", el)
        if "lat" not in c:
            continue
        rows.append(
            {"osm_type": el["type"], "osm_id": el["id"], "lat": c["lat"], "lon": c["lon"]}
            | {f"tag_{k}": v for k, v in el.get("tags", {}).items()}
        )
    df = pd.DataFrame(rows)
    df.attrs["osm_base"] = data["osm3s"]["timestamp_osm_base"]
    return df, folder.name


def _max_kv(v) -> float | None:
    """Osm voltage is free text in volts, often '138000;69000'. Return the max in kV."""
    if not isinstance(v, str):
        return None
    nums = []
    for part in v.replace(",", ";").split(";"):
        try:
            nums.append(float(part.strip()))
        except ValueError:
            continue
    return max(nums) / 1000 if nums else None


def _tag(df: pd.DataFrame, name: str) -> pd.Series:
    col = f"tag_{name}"
    return df[col] if col in df else pd.Series(None, index=df.index, dtype="object")


def substations_osm(states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Return openstreetmap substations in the six states.

    Returns
    -------
    geopandas.GeoDataFrame
        ``osm_type``, ``osm_id``, ``name``, ``operator``, ``substation``
        (transmission, distribution, ...), ``voltage`` (raw text), ``max_kv``,
        ``osm_base``, points.
    """
    df, snapshot_id = _overpass("osm_substations")
    out = gpd.GeoDataFrame(
        {
            "osm_type": df["osm_type"],
            "osm_id": df["osm_id"],
            "name": _tag(df, "name"),
            "operator": _tag(df, "operator"),
            "substation": _tag(df, "substation"),
            "voltage": _tag(df, "voltage"),
            "max_kv": _tag(df, "voltage").map(_max_kv),
            "osm_base": df.attrs["osm_base"],
            "source": "openstreetmap",
            "snapshot_id": snapshot_id,
        },
        geometry=gpd.points_from_xy(df["lon"], df["lat"]),
        crs=CRS_WGS84,
    )
    return _in_region(out, states)


def _dc_osm(states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    df, snapshot_id = _overpass("osm_datacenters")
    return _in_region(
        gpd.GeoDataFrame(
            {
                "source": "openstreetmap",
                "source_id": df["osm_type"] + "/" + df["osm_id"].astype(str),
                "name": _tag(df, "name"),
                "operator": _tag(df, "operator"),
                "address": _tag(df, "addr:street"),
                # some OSM entries put the ZIP code in addr:city; leave those blank
                "city": _tag(df, "addr:city").where(
                    ~_tag(df, "addr:city").fillna("").str.fullmatch(r"\d{5}(-\d{4})?")
                ),
                "location_note": None,
                "snapshot_id": snapshot_id,
            },
            geometry=gpd.points_from_xy(df["lon"], df["lat"]),
            crs=CRS_WGS84,
        ),
        states,
    )


def _dc_epa(states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    folder = snap("epa_echo_datacenters")
    df = pd.read_csv(folder / "epa_echo_datacenters.csv", dtype=str)
    df = df.dropna(subset=["FacLat", "FacLong"])
    note = df["FacCollectionMethod"].fillna("") + ", ~" + df["FacAccuracyMeters"].fillna("?") + " m"
    return _in_region(
        gpd.GeoDataFrame(
            {
                "source": "epa echo",
                "source_id": df["RegistryID"],
                "name": df["FacName"],
                "operator": None,
                "address": df["FacStreet"],
                "city": df["FacCity"],
                "location_note": note.str.strip(", "),
                "snapshot_id": folder.name,
            },
            geometry=gpd.points_from_xy(df["FacLong"].astype(float), df["FacLat"].astype(float)),
            crs=CRS_WGS84,
        ),
        states,
    )


def _dc_peeringdb(states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    folder = snap("peeringdb_facilities")
    rows = json.loads((folder / "peeringdb_fac.json").read_text())["data"]
    # contact emails / phones left out on purpose
    df = pd.DataFrame(rows).dropna(subset=["latitude", "longitude"])
    return _in_region(
        gpd.GeoDataFrame(
            {
                "source": "peeringdb",
                "source_id": df["id"].astype(str),
                "name": df["name"],
                "operator": df["org_name"],
                "address": df["address1"],
                "city": df["city"],
                "location_note": None,
                "snapshot_id": folder.name,
            },
            geometry=gpd.points_from_xy(df["longitude"], df["latitude"]),
            crs=CRS_WGS84,
        ),
        states,
    )


def datacenters(states: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Stack data centers from osm, epa and peeringdb, and flag overlaps.

    Not deduplicated: one site can have a row per source. ``also_in`` lists
    other sources with a point within ``MATCH_M`` meters, so a site seen by
    several independent sources is easy to pick out.

    Parameters
    ----------
    states : geopandas.GeoDataFrame
        Output of :func:`region`.

    Returns
    -------
    geopandas.GeoDataFrame
        ``source``, ``source_id``, ``name``, ``operator``, ``address``,
        ``city``, ``state``, ``location_note``, ``also_in``, ``snapshot_id``.
    """
    dc = pd.concat([_dc_osm(states), _dc_epa(states), _dc_peeringdb(states)], ignore_index=True)
    dc = gpd.GeoDataFrame(dc, geometry="geometry", crs=CRS_WGS84)
    m = dc.to_crs(CRS_ALBERS)
    near = gpd.sjoin(m, m.assign(geometry=m.buffer(MATCH_M)), predicate="within")
    near = near[near["source_left"] != near["source_right"]]
    also = near.groupby(level=0)["source_right"].agg(lambda s: ", ".join(sorted(set(s))))
    dc["also_in"] = also.reindex(dc.index)
    return dc


def write(gdf: gpd.GeoDataFrame, name: str) -> Path:
    """Write one layer to ``data/interim/infra/<name>.parquet``."""
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.parquet"
    gdf.to_parquet(path, index=False)
    print(f"{path.relative_to(ROOT)}: {len(gdf):,} rows")
    return path


def main() -> None:
    """Clean every infrastructure source, print row counts."""
    parser = argparse.ArgumentParser(description="Clean infrastructure data.")
    parser.add_argument(
        "--public-baseline", action="store_true", help="build only boundaries and EIA plants"
    )
    args = parser.parse_args()
    states = region()
    write(states, "states")
    write(counties(), "counties")
    gens, sid = generators()
    gens_gdf = gpd.GeoDataFrame(
        gens, geometry=gpd.points_from_xy(gens["longitude"], gens["latitude"]), crs=CRS_WGS84
    )
    gens_gdf["snapshot_id"] = sid
    write(gens_gdf, "generators")
    write(plants(gens, sid), "plants")
    if args.public_baseline:
        return
    write(transmission(), "transmission")
    write(substations_hifld(states), "substations_hifld")
    write(substations_osm(states), "substations_osm")
    dc = datacenters(states)
    write(dc, "datacenters")
    print(dc.groupby(["state", "source"]).size().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    main()
