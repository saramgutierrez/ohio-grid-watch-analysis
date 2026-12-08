"""Read raw hosting capacity snapshots for the transforms.

Every transform reads raw data through here, so a snapshot that isn't
complete, or doesn't match its manifest, never makes it downstream.

Every cleaned table gets the same shared columns, whatever the utility:

========================  ==================================================
``utility``               aes, aep, firstenergy, duke
``kind``                  load, generation, battery
``capacity_mw``           available capacity in MW, null if not studied or
                          missing
``capacity_status``       what ``capacity_mw`` means, see each utility
``at_study_limit``        True if the value is the top of what was tested,
                          so the real capacity is at least that
``limiting_factor``       what runs out first, as the utility labels it
``snapshot_id``           raw snapshot it came from
``source_last_edit_at``   when the utility last changed the data
========================  ==================================================
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

SHARED = [
    "utility",
    "kind",
    "capacity_mw",
    "capacity_status",
    "at_study_limit",
    "limiting_factor",
    "snapshot_id",
    "source_last_edit_at",
]


def latest_complete(layer_dir: Path, kinds: tuple[str, ...] = ("full",)) -> Path:
    """Return the newest snapshot of the given kinds with ``status: complete``.

    Parameters
    ----------
    layer_dir : pathlib.Path
        Folder holding one layer's snapshots, e.g. ``data/raw/hca/aes/layer1``.
    kinds : tuple of str, optional
        Manifest ``kind`` values to accept. Default ``("full",)``, so samples
        are skipped. File downloads are ``"files"``.

    Returns
    -------
    pathlib.Path
        Snapshot folder.

    Raises
    ------
    FileNotFoundError
        If there's no complete snapshot of those kinds.
    """
    for snap in sorted(layer_dir.iterdir(), reverse=True):
        m = snap / "manifest.json"
        if not m.exists():
            continue
        manifest = json.loads(m.read_text())
        if manifest.get("kind") in kinds and manifest.get("status") == "complete":
            return snap
    raise FileNotFoundError(f"no complete full snapshot in {layer_dir}")


def read_snapshot(snapshot: Path) -> tuple[gpd.GeoDataFrame, dict]:
    """Read every batch of a complete snapshot.

    Parameters
    ----------
    snapshot : pathlib.Path
        Raw snapshot folder.

    Returns
    -------
    tuple of (geopandas.GeoDataFrame, dict)
        Raw rows in WGS84, and the manifest.

    Raises
    ------
    ValueError
        If the snapshot isn't complete, or the row count doesn't match the
        manifest.
    """
    manifest = json.loads((snapshot / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise ValueError(f"{snapshot} is {manifest['status']}, not complete")
    batches = sorted((snapshot / "batches").glob("*.json"))
    raw = pd.concat([gpd.read_file(b) for b in batches], ignore_index=True)
    raw = gpd.GeoDataFrame(raw, geometry="geometry", crs=4326)
    if len(raw) != manifest["retrieved_record_count"]:
        raise ValueError(
            f"read {len(raw)} rows, manifest says {manifest['retrieved_record_count']}"
        )
    return raw, manifest


def add_provenance(df: pd.DataFrame, utility: str, kind: str, manifest: dict) -> None:
    """Add ``utility``, ``kind``, ``snapshot_id``, ``source_last_edit_at`` in place.

    Parameters
    ----------
    df : pandas.DataFrame
        Table to add to.
    utility : str
        Utility key.
    kind : str
        load, generation or battery.
    manifest : dict
        The snapshot's manifest.
    """
    df["utility"] = utility
    df["kind"] = kind
    df["snapshot_id"] = manifest["snapshot_id"]
    df["source_last_edit_at"] = pd.Timestamp(manifest["source_last_edit_at"])


def write(df: gpd.GeoDataFrame, out: Path) -> Path:
    """Write a cleaned table as GeoParquet, shared columns first.

    Parameters
    ----------
    df : geopandas.GeoDataFrame
        Cleaned table with every column in :data:`SHARED`.
    out : pathlib.Path
        Parquet file to write.

    Returns
    -------
    pathlib.Path
        ``out``.
    """
    missing = [c for c in SHARED if c not in df.columns]
    if missing:
        raise ValueError(f"missing shared columns: {missing}")
    df = df[SHARED + [c for c in df.columns if c not in SHARED]]
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    return out
