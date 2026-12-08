"""Change check against fake services, no network."""

import json

import pytest

from ogw.ingest import check

META = {
    "name": "AES_Ohio_SP_Hex",
    "fields": [{"name": "ic_max", "type": "esriFieldTypeDouble"}],
    "editingInfo": {"dataLastEditDate": 1786000000000},
}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """One aes layer, temp raw / checks / log, service state in a dict."""
    service = {"meta": dict(META), "count": 100}

    def request(url, params):
        if url.endswith("/query"):
            return json.dumps({"count": service["count"]}).encode()
        return json.dumps(service["meta"]).encode()

    sources = {
        "hca_aes": {
            "url": "https://x/FeatureServer",
            "layers": {1: {"name": "AES_Ohio_SP_Hex", "kind": "load"}},
        }
    }
    monkeypatch.setattr(check, "_request", request)
    monkeypatch.setattr(check, "load_sources", lambda: sources)
    monkeypatch.setattr(check, "RAW", tmp_path / "raw")
    monkeypatch.setattr(check, "CHECKS", tmp_path / "checks")
    monkeypatch.setattr(check, "LOG", tmp_path / "source_changes.md")
    return service, sources, tmp_path


def _run():
    records = check.check()
    check._write_state(records, "2026-12-01T00:00:00+00:00")
    return records, check.log_lines(records)


def test_first_check_is_logged_once(fake):
    """First run logs a baseline, a second run with no change logs nothing."""
    _, lines = _run()
    assert len(lines) == 1 and "first check" in lines[0]
    _, lines = _run()
    assert lines == []


def test_row_count_change(fake):
    """A new row count is logged with old and new."""
    service, _, _ = fake
    _run()
    service["count"] = 120
    records, lines = _run()
    assert records[0]["since_last_check"] == {"row_count": (100, 120)}
    assert "row_count 100 -> 120" in lines[0]


def test_daily_edits_ignored(fake):
    """edits_daily: an edit date change alone isn't a change."""
    service, sources, _ = fake
    sources["hca_aes"]["edits_daily"] = True
    _run()
    service["meta"]["editingInfo"] = {"dataLastEditDate": 1786100000000}
    _, lines = _run()
    assert lines == []


def test_compared_with_snapshot(fake):
    """Differs from the latest complete snapshot -> since_snapshot is set."""
    _, _, tmp = fake
    snap = tmp / "raw/hca/aes/layer1/2026-11-30T000000Z"
    snap.mkdir(parents=True)
    (snap / "manifest.json").write_text(
        json.dumps(
            {
                "status": "complete",
                "kind": "full",
                "layer_name": "AES_Ohio_SP_Hex",
                "expected_record_count": 90,
                "schema_hash": check._schema_hash(META),
                "source_last_edit_at": check._last_edit(META),
            }
        )
    )
    records, _ = _run()
    assert records[0]["since_snapshot"] == {"row_count": (90, 100)}


def test_new_service(monkeypatch):
    """A matching service not in the codebook is reported."""
    body = {
        "services": [
            {"name": "Ohio_Load_Map"},
            {"name": "Ohio_Load_Map_February_2027"},
            {"name": "Carolinas_HC"},
        ]
    }
    monkeypatch.setattr(check, "_request", lambda url, params: json.dumps(body).encode())
    found = check.new_services(
        "https://x/services",
        "^Ohio_(Load|Generation)_Map",
        ["https://x/services/Ohio_Load_Map/FeatureServer/0"],
    )
    assert found == ["Ohio_Load_Map_February_2027"]
