"""Download Ohio utility hosting capacity layers.

Layers and urls come from ``hca_<utility>`` in ``conf/data_sources.yml``.

Examples
--------
Every layer for one utility::

    uv run python -m ogw.ingest.hca --utility aep

One layer, or a 1000 row sample::

    uv run python -m ogw.ingest.hca --utility firstenergy --layer 5
    uv run python -m ogw.ingest.hca --utility firstenergy --layer 5 --sample
    uv run python -m ogw.ingest.hca --utility duke --layer load_2026_11

Layer keys are the layer id on the service, or a label when the codebook
gives the layer its own ``url`` (duke keeps each quarter as its own service).

Finish an interrupted pull::

    uv run python -m ogw.ingest.hca --utility aep --layer 0 --resume data/raw/hca/aep/layer0/<id>
"""

import argparse
import json
import sys
from pathlib import Path

from ogw.ingest.arcgis import _request, save_full, save_sample
from ogw.settings import RAW, ROOT
from ogw.sources import load_sources, source

UTILITIES = sorted(k.removeprefix("hca_") for k in load_sources() if k.startswith("hca_"))

SUMMARY = [
    "status",
    "expected_record_count",
    "retrieved_record_count",
    "unique_id_count",
    "missing_id_count",
    "duplicate_count",
    "source_last_edit_at",
    "source_changed_during_pull",
]


def check_layer_name(layer_url: str, expected: str) -> None:
    """Stop if a layer number now points at a different layer.

    Parameters
    ----------
    layer_url : str
        Layer endpoint.
    expected : str
        Layer name from the codebook.

    Raises
    ------
    ValueError
        If the service's layer name doesn't match.
    """
    name = json.loads(_request(layer_url, {})).get("name")
    if name != expected:
        raise ValueError(f"{layer_url} is '{name}', codebook says '{expected}'. layers renumbered?")


def main() -> None:
    """Parse arguments, download, and print each manifest's summary."""
    p = argparse.ArgumentParser(description="Download hosting capacity layers.")
    p.add_argument("--utility", required=True, choices=UTILITIES)
    p.add_argument("--layer", help="layer key from the codebook. default all")
    p.add_argument("--sample", action="store_true", help="first 1000 rows only")
    p.add_argument("--resume", type=Path, help="unfinished snapshot folder to finish")
    args = p.parse_args()

    source_id = f"hca_{args.utility}"
    src = source(source_id)
    layers = {str(k): v for k, v in src["layers"].items()}
    if args.layer is not None and args.layer not in layers:
        p.error(f"layer {args.layer} not in codebook for {args.utility}: {list(layers)}")
    if args.resume and args.layer is None:
        p.error("--resume needs --layer")

    incomplete = []
    for layer in [args.layer] if args.layer is not None else list(layers):
        info = layers[layer]
        print(f"{args.utility} layer {layer} ({info['kind']}, {info['name']})")
        layer_url = info.get("url") or f"{src['url']}/{layer}"
        check_layer_name(layer_url, info["name"])
        folder = f"layer{layer}" if layer.isdigit() else layer
        out_root = RAW / "hca" / args.utility / folder
        if args.sample:
            out = save_sample(layer_url, source_id, out_root)
        else:
            # relative paths are from the repo root
            resume = ROOT / args.resume if args.resume else None
            if resume and resume.resolve().parent != out_root.resolve():
                p.error(f"--resume {args.resume} isn't a snapshot of layer {layer}")
            out = save_full(layer_url, source_id, out_root, resume=resume)
        m = json.loads((out / "manifest.json").read_text())
        print(f"  saved to {out}")
        for k in SUMMARY:
            if k in m:
                print(f"  {k}: {m[k]}")
        if m["status"] != "complete":
            incomplete.append(layer)

    # non-zero exit so scripts don't treat a bad pull as done
    if incomplete:
        print(f"incomplete: {', '.join(incomplete)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
