"""Check the utility hosting capacity services for changes, without downloading them.

Per layer: name, row count, data edit date, field schema, and (aep) the
study refresh dates. Compared with the latest complete snapshot in
``data/raw/hca`` and with the last check. Changes get a dated entry in
``docs/source_changes.md``, every check goes to
``data/checks/hca_checks.jsonl``.

Examples
--------
::

    uv run python -m ogw.ingest.check
    uv run python -m ogw.ingest.check --utility duke

Exit code 0 when nothing changed, 2 when something did, so a scheduled run
can tell the two apart.
"""

import argparse
import json
import re
import sys
from datetime import UTC, datetime

from ogw.ingest.arcgis import _last_edit, _request, _schema_hash
from ogw.settings import DATA, RAW, ROOT
from ogw.sources import load_sources

CHECKS = DATA / "checks"
LOG = ROOT / "docs" / "source_changes.md"
COMPARED = ["layer_name", "row_count", "source_last_edit_at", "schema_hash", "study_dates"]


def layer_folder(layer: str) -> str:
    """Return the raw folder name for a codebook layer key."""
    return f"layer{layer}" if layer.isdigit() else layer


def latest_snapshot(utility: str, layer: str) -> dict | None:
    """Return the manifest of the newest complete full snapshot, if any.

    Parameters
    ----------
    utility : str
        e.g. ``aes``.
    layer : str
        Codebook layer key.

    Returns
    -------
    dict or None
        The manifest, or None if there's no complete full pull.
    """
    root = RAW / "hca" / utility / layer_folder(layer)
    for manifest in sorted(root.glob("*/manifest.json"), reverse=True):
        m = json.loads(manifest.read_text())
        if m.get("status") == "complete" and m.get("kind") == "full":
            return m
    return None


def read_layer(layer_url: str, study_date_field: str | None = None) -> dict:
    """Ask the service what the layer looks like now.

    Parameters
    ----------
    layer_url : str
        Layer endpoint.
    study_date_field : str, optional
        Field holding the utility's own study date. Its distinct values are
        recorded.

    Returns
    -------
    dict
        ``layer_name``, ``row_count``, ``source_last_edit_at``,
        ``schema_hash``, and ``study_dates`` (sorted list or None).
    """
    meta = json.loads(_request(layer_url, {}))
    count = json.loads(_request(f"{layer_url}/query", {"where": "1=1", "returnCountOnly": "true"}))
    dates = None
    if study_date_field:
        body = json.loads(
            _request(
                f"{layer_url}/query",
                {
                    "where": "1=1",
                    "outFields": study_date_field,
                    "returnDistinctValues": "true",
                    "returnGeometry": "false",
                },
            )
        )
        dates = sorted({str(f["attributes"][study_date_field]) for f in body.get("features", [])})
    return {
        "layer_name": meta.get("name"),
        "row_count": count.get("count"),
        "source_last_edit_at": _last_edit(meta),
        "schema_hash": _schema_hash(meta),
        "study_dates": dates,
    }


def from_manifest(m: dict | None) -> dict | None:
    """Pull the compared fields out of a snapshot manifest."""
    if m is None:
        return None
    return {
        "layer_name": m.get("layer_name"),
        "row_count": m.get("expected_record_count"),
        "source_last_edit_at": m.get("source_last_edit_at"),
        "schema_hash": m.get("schema_hash"),
        "study_dates": None,  # not in manifests
    }


def differences(old: dict | None, new: dict, ignore: set[str] = frozenset()) -> dict:
    """Return the compared fields that changed.

    Parameters
    ----------
    old : dict or None
        Earlier state. None = never seen.
    new : dict
        Current state.
    ignore : set of str, optional
        Fields not to count, e.g. the edit date on a layer edited daily.

    Returns
    -------
    dict
        field -> (old, new). Fields missing on either side are skipped.
    """
    if old is None:
        return {}
    return {
        k: (old.get(k), new.get(k))
        for k in COMPARED
        if k not in ignore
        and old.get(k) is not None
        and new.get(k) is not None
        and old.get(k) != new.get(k)
    }


def new_services(org_url: str, pattern: str, known_urls: list[str]) -> list[str]:
    """List services in an ArcGIS org that match a pattern and aren't in the codebook.

    Parameters
    ----------
    org_url : str
        ``.../arcgis/rest/services``.
    pattern : str
        Regex on the service name.
    known_urls : list of str
        Layer urls already in the codebook.

    Returns
    -------
    list of str
        Names of matching services not in any known url.
    """
    services = json.loads(_request(org_url, {})).get("services", [])
    names = sorted({s["name"] for s in services if re.search(pattern, s["name"])})
    return [n for n in names if not any(f"/{n}/" in u for u in known_urls)]


def check(utilities: list[str] | None = None) -> list[dict]:
    """Check every hca layer in the codebook.

    Parameters
    ----------
    utilities : list of str, optional
        Limit to these. Default all.

    Returns
    -------
    list of dict
        One record per layer (and per new service found), with
        ``since_snapshot`` and ``since_last_check`` changes.
    """
    last = _read_last()
    records = []
    for key, src in load_sources().items():
        if not key.startswith("hca_"):
            continue
        utility = key.removeprefix("hca_")
        if utilities and utility not in utilities:
            continue
        ignore = {"source_last_edit_at"} if src.get("edits_daily") else set()
        for layer, info in src["layers"].items():
            layer = str(layer)
            url = info.get("url") or f"{src['url']}/{layer}"
            rec = {"utility": utility, "layer": layer, "kind": info["kind"], "url": url}
            try:
                now = read_layer(url, src.get("study_date_field"))
            except Exception as e:  # noqa: BLE001  one bad layer shouldn't stop the rest
                records.append({**rec, "error": str(e)})
                continue
            rec.update(now)
            if now["layer_name"] != info["name"]:
                rec["renamed"] = (info["name"], now["layer_name"])
            snapshot = from_manifest(latest_snapshot(utility, layer))
            rec["since_snapshot"] = differences(snapshot, now, ignore)
            rec["first_check"] = f"{utility}/{layer}" not in last
            rec["since_last_check"] = differences(last.get(f"{utility}/{layer}"), now, ignore)
            records.append(rec)
        if src.get("watch_services"):
            known = [str(v.get("url", "")) for v in src["layers"].values()]
            try:
                for name in new_services(src["url"], src["watch_services"], known):
                    records.append({"utility": utility, "new_service": name})
            except Exception as e:  # noqa: BLE001
                records.append({"utility": utility, "error": f"service list: {e}"})
    return records


def _read_last() -> dict:
    """Return the state from the previous check, keyed ``utility/layer``."""
    path = CHECKS / "last_seen.json"
    return json.loads(path.read_text()) if path.exists() else {}


def _write_state(records: list[dict], checked_at: str) -> None:
    """Save this check's state and append every record to the jsonl log."""
    CHECKS.mkdir(parents=True, exist_ok=True)
    state = _read_last()
    for r in records:
        if "layer" in r and "error" not in r:
            state[f"{r['utility']}/{r['layer']}"] = {k: r[k] for k in COMPARED}
    (CHECKS / "last_seen.json").write_text(json.dumps(state, indent=2))
    with (CHECKS / "hca_checks.jsonl").open("a") as fh:
        for r in records:
            fh.write(json.dumps({"checked_at": checked_at, **r}) + "\n")


def _short(field: str, value) -> str:
    """Make a value readable in the log."""
    if value is None:
        return "none"
    if field == "schema_hash":
        return value[:8]
    if field == "study_dates":
        return ", ".join(value)
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def log_lines(records: list[dict]) -> list[str]:
    """Turn records into markdown bullets for the changes log.

    Only changes since the last check (or a new service, error or rename),
    so the same change isn't logged again every run.
    """
    lines = []
    for r in records:
        if "new_service" in r:
            lines.append(
                f"- {r['utility']}: new service `{r['new_service']}`, not in the codebook yet"
            )
            continue
        name = f"{r['utility']} {r.get('layer', '')} ({r.get('kind', '')})".replace(" ()", "")
        if "error" in r:
            lines.append(f"- {name}: check failed, {r['error']}")
            continue
        if "renamed" in r:
            old, new = r["renamed"]
            lines.append(f"- {name}: layer is now `{new}`, codebook says `{old}`. renumbered?")
        if r["first_check"]:
            vs = "differs from our snapshot" if r["since_snapshot"] else "same as our snapshot"
            dates = ""
            if r["study_dates"]:
                dates = f", study dates {_short('study_dates', r['study_dates'])}"
            lines.append(
                f"- {name}: first check, {r['row_count']:,} rows, edited "
                f"{_short('source_last_edit_at', r['source_last_edit_at'])}{dates}. {vs}"
            )
        if r["since_last_check"]:
            changes = "; ".join(
                f"{k} {_short(k, a)} -> {_short(k, b)}"
                for k, (a, b) in r["since_last_check"].items()
            )
            lines.append(f"- {name}: {changes}")
    return lines


def write_log(lines: list[str], checked_at: str) -> None:
    """Append a dated section to ``docs/source_changes.md``."""
    if not LOG.exists():
        LOG.write_text(
            "# source changes\n\n"
            "written by `uv run python -m ogw.ingest.check`. one entry per check that found a "
            "change in a utility's hosting capacity service: row count, data edit date, fields, "
            "layer name, or a new quarterly service. aep's edit date moves daily (der refresh), "
            "so for aep only "
            "the study dates in `LAST_REFRESH_DATE` count.\n"
        )
    with LOG.open("a") as fh:
        fh.write(f"\n## {checked_at[:16].replace('T', ' ')} UTC\n\n" + "\n".join(lines) + "\n")


def main() -> None:
    """Run the check, print a summary, log changes."""
    p = argparse.ArgumentParser(description="Check hosting capacity services for changes.")
    p.add_argument("--utility", action="append", help="limit to one utility, can repeat")
    args = p.parse_args()

    checked_at = datetime.now(UTC).isoformat(timespec="seconds")
    records = check(args.utility)
    for r in records:
        if "new_service" in r:
            print(f"{r['utility']}: NEW service {r['new_service']}")
        elif "error" in r:
            print(f"{r['utility']} {r.get('layer', '')}: ERROR {r['error']}")
        else:
            stale = "needs a new pull" if r["since_snapshot"] else "same as our snapshot"
            print(
                f"{r['utility']} {r['layer']} ({r['kind']}): {r['row_count']:,} rows, "
                f"edited {r['source_last_edit_at']}, {stale}"
            )
    lines = log_lines(records)
    _write_state(records, checked_at)
    if lines:
        write_log(lines, checked_at)
        print(f"\n{len(lines)} change(s) written to {LOG.relative_to(ROOT)}")
        sys.exit(2)
    print("\nno changes since the last check")


if __name__ == "__main__":
    main()
