"""Save plain file downloads (parquet, zip, api responses) as dated snapshots.

Same layout as :mod:`ogw.ingest.arcgis`: one folder per run holding the
untouched files and a ``manifest.json`` with where they came from, sizes,
checksums and the server's last-modified date.
"""

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from ogw.ingest.snapshot_files import checksums, git_commit

PAUSE_S = 1.0
# some servers refuse python's default user agent
HEADERS = {"User-Agent": "oh-power-map research (non-commercial)"}


@retry(
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout, requests.HTTPError)),
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=5, max=60),
    reraise=True,
)
def _download(url: str, path: Path, data: dict | None = None) -> dict:
    """Stream one url to ``path``.

    Parameters
    ----------
    url : str
        File or api endpoint.
    path : Path
        Where to save it.
    data : dict, optional
        Form data. If given the request is a POST (overpass), else a GET.

    Returns
    -------
    dict
        ``url``, ``bytes``, and the server's ``last_modified`` / ``etag`` if sent.

    Notes
    -----
    Writes to ``.part`` then renames, so a dropped connection never leaves a
    file that looks finished. Retries 4 times, waiting 5, 10, 20 s.
    """
    method = requests.post if data is not None else requests.get
    with method(url, data=data, headers=HEADERS, stream=True, timeout=600) as r:
        r.raise_for_status()
        tmp = path.with_suffix(path.suffix + ".part")
        with tmp.open("wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
        tmp.rename(path)
        return {
            "url": url,
            "bytes": path.stat().st_size,
            "last_modified": r.headers.get("Last-Modified"),
            "etag": r.headers.get("ETag"),
        }


def save_files(
    files: dict[str, str],
    source_id: str,
    out_root: Path,
    data: dict[str, dict] | None = None,
) -> Path:
    """Download several files into one new snapshot folder.

    Parameters
    ----------
    files : dict of str to str
        File name to save as -> url.
    source_id : str
        Key in ``conf/data_sources.yml``.
    out_root : Path
        Parent folder. The snapshot goes in ``out_root / <snapshot_id>``.
    data : dict, optional
        File name -> form data, for files that come from a POST (overpass
        queries). The form data is kept in the manifest.

    Returns
    -------
    Path
        The snapshot folder.

    Notes
    -----
    ``status`` is ``complete`` only if every file downloaded and isn't empty.
    A failed file is listed in ``errors`` and the rest still download.
    """
    data = data or {}
    started = datetime.now(UTC)
    out = out_root / started.strftime("%Y-%m-%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=False)

    got, errors = {}, {}
    for name, url in files.items():
        print(f"  {name} <- {url}")
        try:
            got[name] = _download(url, out / name, data.get(name))
            if name in data:
                got[name]["form"] = data[name]
        except (requests.RequestException, OSError) as exc:
            errors[name] = str(exc)
            print(f"    failed: {exc}")
        time.sleep(PAUSE_S)

    ok = not errors and all(f["bytes"] > 0 for f in got.values())
    manifest = {
        "snapshot_id": out.name,
        "source_id": source_id,
        "kind": "files",
        "retrieval_started_at": started.isoformat(),
        "retrieval_completed_at": datetime.now(UTC).isoformat(),
        "files": got,
        "errors": errors,
        "file_checksums": checksums(out, "*"),
        "git_commit": git_commit(),
        "status": "complete" if ok else "incomplete",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return out
