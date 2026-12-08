"""Save raw responses from public ArcGIS feature layers as dated snapshots.

Each snapshot folder gets the layer metadata, the untouched response
batches, and a ``manifest.json`` describing the run. Nothing downstream
needs the network once a snapshot exists.
"""

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ogw.ingest.snapshot_files import checksums as _checksums
from ogw.ingest.snapshot_files import git_commit as _git_commit
from ogw.settings import CRS_WGS84

PAUSE_S = 1.0  # between requests, be polite to the server


@retry(
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout, requests.HTTPError)),
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, max=30),
    reraise=True,
)
def _request(url: str, params: dict) -> bytes:
    """POST to an ArcGIS endpoint and return the raw body.

    Parameters
    ----------
    url : str
        Endpoint to request.
    params : dict
        Form parameters. ``f=json`` is added.

    Returns
    -------
    bytes
        Response body, unchanged.

    Raises
    ------
    requests.HTTPError
        If the status is not 2xx after all retries.
    RuntimeError
        If ArcGIS returns an error payload with a 200. Not retried.

    Notes
    -----
    POST, not GET, so a long ``objectIds`` list doesn't hit URL length limits.
    Network errors and bad statuses retry 4 times, waiting 2, 4, 8 s.
    """
    r = requests.post(url, data={**params, "f": "json"}, timeout=120)
    r.raise_for_status()
    body = r.content
    # arcgis sends errors as a 200 with an 'error' key
    data = json.loads(body)
    if "error" in data:
        raise RuntimeError(f"ArcGIS error from {url}: {data['error']}")
    return body


def _last_edit(meta: dict) -> str | None:
    """Return when a layer's data last changed, as an ISO timestamp in UTC.

    Parameters
    ----------
    meta : dict
        Parsed layer metadata.

    Returns
    -------
    str or None
        ISO 8601 timestamp, or None if the layer doesn't report one.

    Notes
    -----
    Uses ``dataLastEditDate`` when there is one. ``lastEditDate`` also moves
    for non-data edits and came back different between requests.
    """
    info = meta.get("editingInfo") or {}
    ms = info.get("dataLastEditDate") or info.get("lastEditDate")
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat() if ms else None


def _schema_hash(meta: dict) -> str:
    """Hash a layer's field names and types.

    Parameters
    ----------
    meta : dict
        Parsed layer metadata.

    Returns
    -------
    str
        SHA-256 hex digest. Changes only if fields are added, dropped,
        renamed or retyped.
    """
    schema = sorted((f["name"], f["type"]) for f in meta["fields"])
    return hashlib.sha256(json.dumps(schema).encode()).hexdigest()


def _read_ids(paths: list[Path], oid: str) -> list[int]:
    """Collect object IDs from saved batch files.

    Parameters
    ----------
    paths : list of Path
        Batch JSON files.
    oid : str
        Object ID field name.

    Returns
    -------
    list of int
        Every ID in every batch, duplicates kept.
    """
    return [f["attributes"][oid] for p in paths for f in json.loads(p.read_bytes())["features"]]


def _new_snapshot(out_root: Path) -> tuple[Path, datetime]:
    """Create an empty, timestamped snapshot folder.

    Parameters
    ----------
    out_root : Path
        Parent folder.

    Returns
    -------
    tuple of (Path, datetime)
        The new folder and its start time.

    Raises
    ------
    FileExistsError
        If the folder already exists. Snapshots are never overwritten.
    """
    started = datetime.now(UTC)
    out = out_root / started.strftime("%Y-%m-%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=False)
    (out / "batches").mkdir()
    return out, started


def _base_query(geometry: bool) -> dict:
    """Return query parameters shared by every data request.

    Parameters
    ----------
    geometry : bool
        Include shapes, in WGS84.

    Returns
    -------
    dict
        ArcGIS query parameters.
    """
    q = {"outFields": "*", "returnGeometry": str(geometry).lower()}
    if geometry:
        q["outSR"] = CRS_WGS84.split(":")[1]
    return q


def save_sample(
    layer_url: str,
    source_id: str,
    out_root: Path,
    n_rows: int = 1000,
    geometry: bool = True,
) -> Path:
    """Save the first ``n_rows`` of a layer, ordered by object ID, as a snapshot.

    Parameters
    ----------
    layer_url : str
        Layer endpoint, e.g. ``.../FeatureServer/1``.
    source_id : str
        Key in ``conf/data_sources.yml``.
    out_root : Path
        Parent folder. The snapshot goes in ``out_root / <snapshot_id>``.
    n_rows : int, optional
        Rows to request. Capped by the layer's ``maxRecordCount`` and row count.
    geometry : bool, optional
        Include shapes, in WGS84. Default True.

    Returns
    -------
    Path
        The snapshot folder.
    """
    out, started = _new_snapshot(out_root)
    meta_bytes = _request(layer_url, {})
    (out / "metadata.json").write_bytes(meta_bytes)
    meta = json.loads(meta_bytes)
    oid = meta["objectIdField"]
    n_rows = min(n_rows, meta.get("maxRecordCount", n_rows))
    time.sleep(PAUSE_S)

    count = json.loads(_request(f"{layer_url}/query", {"where": "1=1", "returnCountOnly": "true"}))
    # small layers have fewer rows than the sample size
    n_rows = min(n_rows, count.get("count", n_rows))
    time.sleep(PAUSE_S)

    query = {
        **_base_query(geometry),
        "where": "1=1",
        "orderByFields": oid,
        "resultOffset": 0,
        "resultRecordCount": n_rows,
    }
    page = out / "batches" / "page_0000.json"
    page.write_bytes(_request(f"{layer_url}/query", query))
    ids = _read_ids([page], oid)

    manifest = {
        "snapshot_id": out.name,
        "source_id": source_id,
        "layer_url": layer_url,
        "layer_name": meta.get("name"),
        "kind": "sample",
        "retrieval_started_at": started.isoformat(),
        "retrieval_completed_at": datetime.now(UTC).isoformat(),
        # when the utility last changed the data, not when it was pulled
        "source_last_edit_at": _last_edit(meta),
        "query_parameters": query,
        "layer_record_count": count.get("count"),
        "expected_record_count": n_rows,
        "retrieved_record_count": len(ids),
        "unique_id_count": len(set(ids)),
        "id_range": [min(ids), max(ids)] if ids else None,
        "schema_hash": _schema_hash(meta),
        "file_checksums": _checksums(out),
        "git_commit": _git_commit(),
        "status": "complete" if len(ids) == n_rows == len(set(ids)) else "incomplete",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return out


def save_full(
    layer_url: str,
    source_id: str,
    out_root: Path,
    geometry: bool = True,
    resume: Path | None = None,
    filters: dict | None = None,
) -> Path:
    """Save every feature in a layer, batched by object ID, as a snapshot.

    Gets the full list of IDs first, then downloads them in batches of
    ``maxRecordCount``, saving each batch as soon as it arrives. At the end
    the downloaded IDs are checked against the list.

    Parameters
    ----------
    layer_url : str
        Layer endpoint, e.g. ``.../FeatureServer/1``.
    source_id : str
        Key in ``conf/data_sources.yml``.
    out_root : Path
        Parent folder. A new snapshot goes in ``out_root / <snapshot_id>``.
    geometry : bool, optional
        Include shapes, in WGS84. Default True.
    resume : Path, optional
        An unfinished snapshot folder. Saved batches with the right IDs are
        skipped, short or wrong ones are downloaded again. The saved ID list is
        reused.
    filters : dict, optional
        Extra query parameters that pick which features to pull, e.g.
        ``{"where": "STATE IN ('OH')"}`` or an envelope ``geometry``. Default
        every feature.

    Returns
    -------
    Path
        The snapshot folder.

    Raises
    ------
    ValueError
        If ``resume`` was pulled from a different layer.

    Notes
    -----
    ``status`` is ``complete`` only if every expected ID came back exactly
    once and the layer's edit date and fields didn't change during the run.
    """
    id_query = {"where": "1=1", **(filters or {})}
    if resume:
        out = resume
        saved = json.loads((out / "ids.json").read_text())
        # same ids + schema on another layer would mix rows silently (duke quarters)
        if saved.get("layer_url", layer_url) != layer_url:
            raise ValueError(
                f"{out} was pulled from a different layer: {saved['layer_url']}, not {layer_url}"
            )
        if saved.get("id_query", id_query) != id_query:
            raise ValueError(f"{out} was pulled with different filters: {saved['id_query']}")
        started = datetime.fromisoformat(saved["at"])
        meta = json.loads((out / "metadata.json").read_bytes())
        expected = saved["ids"]
    else:
        out, started = _new_snapshot(out_root)
        meta_bytes = _request(layer_url, {})
        (out / "metadata.json").write_bytes(meta_bytes)
        meta = json.loads(meta_bytes)
        time.sleep(PAUSE_S)
        ids_resp = json.loads(_request(f"{layer_url}/query", {**id_query, "returnIdsOnly": "true"}))
        # arcgis gives null, not [], when nothing matches
        expected = sorted(ids_resp["objectIds"] or [])
        # save the list so a resumed run asks for the same ids
        (out / "ids.json").write_text(
            json.dumps(
                {
                    "at": started.isoformat(),
                    "layer_url": layer_url,
                    "id_query": id_query,
                    "ids": expected,
                }
            )
        )
        time.sleep(PAUSE_S)

    oid = meta["objectIdField"]
    size = meta.get("maxRecordCount", 1000)
    batches = [expected[i : i + size] for i in range(0, len(expected), size)]
    query = _base_query(geometry)

    for i, batch in enumerate(batches):
        path = out / "batches" / f"batch_{i:04d}.json"
        # skip only batches that already hold exactly the right ids
        if path.exists() and sorted(_read_ids([path], oid)) == batch:
            continue
        body = _request(f"{layer_url}/query", {**query, "objectIds": ",".join(map(str, batch))})
        # write to .part then rename, so a crash never leaves a half file
        tmp = path.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.rename(path)
        print(f"  batch {i + 1}/{len(batches)}: {len(json.loads(body)['features'])} rows")
        time.sleep(PAUSE_S)

    # check if the utility changed the data during the pull.
    meta_after = json.loads(_request(layer_url, {}))
    changed = _last_edit(meta_after) != _last_edit(meta)
    schema_changed = _schema_hash(meta_after) != _schema_hash(meta)

    got = _read_ids(sorted((out / "batches").glob("batch_*.json")), oid)
    missing = sorted(set(expected) - set(got))
    extra = sorted(set(got) - set(expected))
    dupes = len(got) - len(set(got))
    ok = not missing and not extra and not dupes and not changed and not schema_changed

    manifest = {
        "snapshot_id": out.name,
        "source_id": source_id,
        "layer_url": layer_url,
        "layer_name": meta.get("name"),
        "kind": "full",
        "retrieval_started_at": started.isoformat(),
        "retrieval_completed_at": datetime.now(UTC).isoformat(),
        # when the utility last changed the data, not when it was pulled
        "source_last_edit_at": _last_edit(meta),
        "source_last_edit_after": _last_edit(meta_after),
        "source_changed_during_pull": changed,
        "id_query": id_query,
        "query_parameters": {**query, "objectIds": f"batches of {size} from ids.json"},
        "batch_count": len(batches),
        "expected_record_count": len(expected),
        "retrieved_record_count": len(got),
        "unique_id_count": len(set(got)),
        "missing_id_count": len(missing),
        "missing_ids_first_10": missing[:10],
        "extra_id_count": len(extra),
        "duplicate_count": dupes,
        "schema_hash": _schema_hash(meta),
        "schema_changed_during_pull": schema_changed,
        "file_checksums": _checksums(out),
        "git_commit": _git_commit(),
        "status": "complete" if ok else "incomplete",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return out
