"""Download infrastructure data: power plants, power lines, substations, data centers, census.

What to get comes from ``conf/data_sources.yml``. Each entry has an
``access`` field:

- ``files``: plain downloads listed under ``files`` (pudl, census).
- ``arcgis``: one feature layer, ``url`` + ``layer_name``, optional
  ``filters`` (hifld mirrors).
- ``overpass``: one OpenStreetMap query, ``url`` + ``query``. ``{bbox}`` in
  the query is filled from ``OVERPASS_BBOX``.
- ``echo``: epa echo facility search. ``params`` go to ``get_facilities``,
  then the matching rows download as csv with ``qcolumns``.
- ``manual``: no script. Prints where to get it.

Everything lands in ``data/raw/<source key>/<snapshot id>/``.

Examples
--------
::

    uv run python -m ogw.ingest.infra                  # every entry
    uv run python -m ogw.ingest.infra --source hifld_substations
"""

import argparse
import json
import sys
from urllib.parse import urlencode

import requests

from ogw.ingest.arcgis import save_full
from ogw.ingest.files import save_files
from ogw.ingest.hca import check_layer_name
from ogw.settings import OVERPASS_BBOX, RAW, ROOT
from ogw.sources import load_sources

ACCESS = {"files", "arcgis", "overpass", "echo", "manual"}
ECHO = "https://echodata.epa.gov/echo/echo_rest_services"


def echo_download_url(params: dict, qcolumns: str) -> str:
    """Run an echo facility search and return the csv url for its results.

    Parameters
    ----------
    params : dict
        Search parameters, e.g. ``{"p_st": "OH", "p_ncs": "518210"}``.
    qcolumns : str
        Comma list of echo column ids to download.

    Returns
    -------
    str
        ``get_download`` url. Only works for a while, echo query ids expire.
    """
    r = requests.get(f"{ECHO}.get_facilities", params={**params, "output": "JSON"}, timeout=120)
    r.raise_for_status()
    res = r.json()["Results"]
    if "QueryID" not in res:
        raise RuntimeError(f"echo search failed: {res.get('Message')}")
    print(f"  echo: {res['QueryRows']} facilities")
    return f"{ECHO}.get_download?" + urlencode(
        {"output": "CSV", "qid": res["QueryID"], "qcolumns": qcolumns}
    )


def infra_sources() -> dict:
    """Return codebook entries that have an ``access`` field.

    Returns
    -------
    dict
        Source key -> entry.
    """
    return {k: v for k, v in load_sources().items() if v.get("access") in ACCESS}


def pull(key: str, src: dict):
    """Download one source.

    Parameters
    ----------
    key : str
        Codebook key.
    src : dict
        Codebook entry.

    Returns
    -------
    pathlib.Path or None
        Snapshot folder, or None for manual sources.
    """
    out_root = RAW / key
    access = src["access"]
    if access == "files":
        return save_files(src["files"], key, out_root)
    if access == "arcgis":
        check_layer_name(src["url"], src["layer_name"])
        return save_full(src["url"], key, out_root, filters=src.get("filters"))
    if access == "overpass":
        bbox = ",".join(str(x) for x in OVERPASS_BBOX)
        query = src["query"].replace("{bbox}", bbox)
        name = f"{key}.json"
        return save_files({name: src["url"]}, key, out_root, data={name: {"data": query}})
    if access == "echo":
        url = echo_download_url(src["params"], src["qcolumns"])
        return save_files({f"{key}.csv": url}, key, out_root)
    print(f"  manual download: {src.get('landing_page', src.get('url'))}")
    print(f"  save it under {(out_root).relative_to(ROOT)}/")
    return None


def main() -> None:
    """Parse arguments, download, print each manifest's status."""
    sources = infra_sources()
    p = argparse.ArgumentParser(description="Download infrastructure data.")
    p.add_argument("--source", choices=sorted(sources), help="one codebook key. default all")
    args = p.parse_args()

    keys = [args.source] if args.source else sorted(sources)
    failed = []
    for key in keys:
        print(f"{key}:")
        out = pull(key, sources[key])
        if out is None:
            continue
        m = json.loads((out / "manifest.json").read_text())
        print(f"  {out.relative_to(ROOT)}: {m['status']}")
        if m["status"] != "complete":
            failed.append(key)
    if failed:
        print(f"incomplete: {', '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
