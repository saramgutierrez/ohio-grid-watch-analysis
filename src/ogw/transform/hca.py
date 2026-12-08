"""Clean raw hosting capacity snapshots into GeoParquet.

Which layers exist, and what kind each is, comes from ``hca_<utility>`` in
``conf/data_sources.yml``. How to clean them lives in
``ogw.transform.<utility>``. No network.

Examples
--------
Latest complete snapshot of every layer::

    uv run python -m ogw.transform.hca --utility aep

One snapshot::

    uv run python -m ogw.transform.hca --utility aes --snapshot data/raw/hca/aes/layer1/<id>

Output goes to ``data/interim/hca/<utility>/<name>_<snapshot_id>.parquet``,
where name is the kind (load, generation, battery) or, for duke, the
codebook key (``load_2026_11``).
"""

import argparse
import importlib
from pathlib import Path

import pandas as pd

from ogw.settings import INTERIM, RAW, ROOT
from ogw.sources import load_sources, source
from ogw.transform.snapshot import latest_complete, read_snapshot, write

UTILITIES = sorted(k.removeprefix("hca_") for k in load_sources() if k.startswith("hca_"))
KINDS = {"load", "generation", "battery"}


def layer_folders(utility: str) -> dict[str, str]:
    """Map each raw layer folder to its kind, for kinds that get cleaned.

    Parameters
    ----------
    utility : str
        Utility key.

    Returns
    -------
    dict of str to str
        Folder name (``layer1``, ``load_2026_11``) -> kind.
    """
    layers = source(f"hca_{utility}")["layers"]
    out = {}
    for key, info in layers.items():
        key = str(key)
        if info["kind"] in KINDS:
            out[f"layer{key}" if key.isdigit() else key] = info["kind"]
    return out


def transform(utility: str, snapshot: Path, out_dir: Path | None = None) -> Path:
    """Clean one raw snapshot and write it as GeoParquet.

    Parameters
    ----------
    utility : str
        Utility key.
    snapshot : pathlib.Path
        Raw snapshot folder, ``.../<layer folder>/<snapshot_id>``.
    out_dir : pathlib.Path, optional
        Where to write. Default ``data/interim/hca/<utility>``.

    Returns
    -------
    pathlib.Path
        The parquet file.

    Raises
    ------
    ValueError
        If the snapshot isn't complete, or its row count doesn't match.
    """
    folder = snapshot.parent.name
    kind = layer_folders(utility)[folder]
    module = importlib.import_module(f"ogw.transform.{utility}")
    raw, manifest = read_snapshot(snapshot)
    df = module.clean(raw, kind, manifest)
    name = kind if folder.startswith("layer") else folder
    out_dir = out_dir or INTERIM / "hca" / utility
    return write(df, out_dir / f"{name}_{manifest['snapshot_id']}.parquet")


def main() -> None:
    """Parse arguments, transform, print status counts per table."""
    p = argparse.ArgumentParser(description="Clean hosting capacity snapshots.")
    p.add_argument("--utility", required=True, choices=UTILITIES)
    p.add_argument("--snapshot", type=Path, help="one raw snapshot folder. default latest")
    args = p.parse_args()

    raw_dir = RAW / "hca" / args.utility
    if args.snapshot:
        snaps = [ROOT / args.snapshot]
    else:
        snaps = [latest_complete(raw_dir / f) for f in layer_folders(args.utility)]
    for snap in snaps:
        out = transform(args.utility, snap)
        df = pd.read_parquet(out, columns=["capacity_status"])
        print(f"{out.relative_to(ROOT)}: {len(df)} rows")
        print("  " + df["capacity_status"].value_counts().to_string().replace("\n", "\n  "))


if __name__ == "__main__":
    main()
