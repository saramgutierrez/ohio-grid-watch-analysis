"""Offline tests for the shared ArcGIS downloader.

A fake server stands in for ArcGIS, so nothing here touches the network.
Each test breaks the server in one way and checks the snapshot says so.
"""

import json

import pytest
import requests

from ogw.ingest import arcgis
from ogw.ingest.snapshot_files import sha256

LAYER = "https://fake.arcgis/FeatureServer/0"
FIELDS = [
    {"name": "OBJECTID", "type": "esriFieldTypeOID"},
    {"name": "ic_max", "type": "esriFieldTypeDouble"},
]


class FakeResponse:
    """Just enough of ``requests.Response`` for ``arcgis._request``."""

    def __init__(self, body: dict, status: int = 200):
        self.content = json.dumps(body).encode()
        self.status_code = status

    def raise_for_status(self):
        """Raise like requests does on a non-2xx status."""
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeServer:
    """In-memory ArcGIS layer with knobs for each failure.

    Parameters
    ----------
    n : int
        Rows in the layer, object IDs 1..n.
    max_records : int
        The layer's ``maxRecordCount``, sets batch size.
    """

    def __init__(self, n: int = 25, max_records: int = 10):
        self.ids = list(range(1, n + 1))
        self.max_records = max_records
        self.calls = []
        # failure knobs
        self.drop_ids = set()  # left out of batch responses
        self.dupe_ids = set()  # returned twice
        self.fail_batches = {}  # batch number -> list of responses to give first
        self.edit_ms = 1_700_000_000_000
        self.edit_after_ms = None  # different edit date on the 2nd metadata call
        self.fields_after = None  # different fields on the 2nd metadata call
        self._meta_calls = 0
        self._batch_calls = {}

    def _meta(self) -> dict:
        self._meta_calls += 1
        later = self._meta_calls > 1
        edit = self.edit_after_ms if later and self.edit_after_ms else self.edit_ms
        fields = self.fields_after if later and self.fields_after else FIELDS
        return {
            "name": "fake_layer",
            "objectIdField": "OBJECTID",
            "maxRecordCount": self.max_records,
            "fields": fields,
            "editingInfo": {"dataLastEditDate": edit, "lastEditDate": edit + 99},
        }

    def _features(self, ids: list[int]) -> dict:
        rows = []
        for i in ids:
            if i in self.drop_ids:
                continue
            rows.append({"attributes": {"OBJECTID": i, "ic_max": i / 10}})
            if i in self.dupe_ids:
                rows.append({"attributes": {"OBJECTID": i, "ic_max": i / 10}})
        return {"objectIdFieldName": "OBJECTID", "features": rows}

    def post(self, url, data, timeout):
        """Answer a request the way ArcGIS would."""
        self.calls.append(data)
        if url == LAYER:
            return FakeResponse(self._meta())
        if data.get("returnIdsOnly") == "true":
            return FakeResponse({"objectIdFieldName": "OBJECTID", "objectIds": self.ids})
        if data.get("returnCountOnly") == "true":
            return FakeResponse({"count": len(self.ids)})
        if "objectIds" in data:
            ids = [int(x) for x in data["objectIds"].split(",")]
            b = (self.ids.index(ids[0])) // self.max_records
            n = self._batch_calls.get(b, 0)
            self._batch_calls[b] = n + 1
            queued = self.fail_batches.get(b, [])
            if n < len(queued):
                return queued[n]
            return FakeResponse(self._features(ids))
        start = int(data.get("resultOffset", 0))
        count = int(data.get("resultRecordCount", self.max_records))
        return FakeResponse(self._features(self.ids[start : start + count]))

    def batch_requests(self) -> int:
        """Count batch downloads made."""
        return sum("objectIds" in c for c in self.calls)


@pytest.fixture
def server(monkeypatch):
    """Fake server patched into requests, no sleeps, fixed git commit."""
    s = FakeServer()
    monkeypatch.setattr(arcgis.requests, "post", s.post)
    monkeypatch.setattr(arcgis, "PAUSE_S", 0)
    monkeypatch.setattr(arcgis._request.retry, "sleep", lambda _: None)
    monkeypatch.setattr(arcgis, "_git_commit", lambda: "test")
    return s


def _manifest(out):
    return json.loads((out / "manifest.json").read_text())


def test_full_pull_complete(server, tmp_path):
    """Every id once -> complete, counts and checksums right."""
    out = arcgis.save_full(LAYER, "fake", tmp_path)
    m = _manifest(out)

    assert m["status"] == "complete"
    assert m["expected_record_count"] == m["retrieved_record_count"] == 25
    assert m["batch_count"] == 3  # 10 + 10 + 5
    assert m["missing_id_count"] == m["duplicate_count"] == m["extra_id_count"] == 0
    # checksums match the files, and the manifest isn't in its own list
    assert "manifest.json" not in m["file_checksums"]
    for rel, digest in m["file_checksums"].items():
        assert sha256(out / rel) == digest
    # dataLastEditDate, not lastEditDate
    assert m["source_last_edit_at"].startswith("2023-11-14T22:13:20")


def test_short_batch_is_incomplete(server, tmp_path):
    """Server leaves rows out of a batch -> incomplete, missing ids listed."""
    server.drop_ids = {4, 17}
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path))

    assert m["status"] == "incomplete"
    assert m["missing_id_count"] == 2
    assert m["missing_ids_first_10"] == [4, 17]


def test_duplicate_ids_flagged(server, tmp_path):
    """Same row twice -> incomplete, duplicate counted."""
    server.dupe_ids = {12}
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path))

    assert m["status"] == "incomplete"
    assert m["duplicate_count"] == 1


def test_error_with_200_fails_without_retry(server, tmp_path):
    """ArcGIS error payload with a 200 -> RuntimeError on the first try."""
    server.fail_batches = {0: [FakeResponse({"error": {"code": 400, "message": "bad"}})]}

    with pytest.raises(RuntimeError, match="ArcGIS error"):
        arcgis.save_full(LAYER, "fake", tmp_path)
    assert server.batch_requests() == 1


def test_server_error_retries_then_succeeds(server, tmp_path):
    """Two 503s then ok -> retried, snapshot complete."""
    server.fail_batches = {1: [FakeResponse({}, 503), FakeResponse({}, 503)]}
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path))

    assert m["status"] == "complete"
    assert server.batch_requests() == 3 + 2


def test_server_error_gives_up(server, tmp_path):
    """503 every time -> gives up after 4 tries and raises."""
    server.fail_batches = {0: [FakeResponse({}, 503)] * 10}

    with pytest.raises(requests.HTTPError):
        arcgis.save_full(LAYER, "fake", tmp_path)
    assert server.batch_requests() == 4


def test_resume_skips_saved_batches(server, tmp_path):
    """Crash on batch 2, resume -> only batch 2 downloaded again, complete."""
    server.fail_batches = {2: [FakeResponse({"error": {"message": "boom"}})]}
    with pytest.raises(RuntimeError):
        arcgis.save_full(LAYER, "fake", tmp_path)

    (out,) = tmp_path.iterdir()
    assert sorted(p.name for p in (out / "batches").iterdir()) == [
        "batch_0000.json",
        "batch_0001.json",
    ]
    assert not (out / "manifest.json").exists()

    before = server.batch_requests()
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path, resume=out))
    assert server.batch_requests() - before == 1
    assert m["status"] == "complete"
    assert m["retrieved_record_count"] == 25


def test_data_edited_during_pull(server, tmp_path):
    """Edit date moves during the pull -> incomplete."""
    server.edit_after_ms = server.edit_ms + 60_000
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path))

    assert m["source_changed_during_pull"] is True
    assert m["status"] == "incomplete"


def test_schema_changed_during_pull(server, tmp_path):
    """Field added during the pull -> flagged and incomplete."""
    server.fields_after = [*FIELDS, {"name": "new_field", "type": "esriFieldTypeString"}]
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path))

    assert m["schema_changed_during_pull"] is True
    assert m["status"] == "incomplete"


def test_sample(server, tmp_path):
    """Sample capped at maxRecordCount, first ids in order."""
    m = _manifest(arcgis.save_sample(LAYER, "fake", tmp_path, n_rows=1000))

    assert m["status"] == "complete"
    assert m["expected_record_count"] == 10
    assert m["id_range"] == [1, 10]
    assert m["layer_record_count"] == 25


def test_sample_small_layer(server, tmp_path):
    """Layer smaller than the sample -> takes all rows, complete."""
    server.ids = list(range(1, 8))
    m = _manifest(arcgis.save_sample(LAYER, "fake", tmp_path, n_rows=1000))

    assert m["status"] == "complete"
    assert m["expected_record_count"] == m["retrieved_record_count"] == 7


def test_resume_wrong_layer_refused(server, tmp_path):
    """Resume a snapshot against a different layer -> refused, nothing mixed."""
    server.fail_batches = {2: [FakeResponse({"error": {"message": "boom"}})]}
    with pytest.raises(RuntimeError):
        arcgis.save_full(LAYER, "fake", tmp_path)
    (out,) = tmp_path.iterdir()

    before = server.batch_requests()
    with pytest.raises(ValueError, match="different layer"):
        arcgis.save_full(LAYER.replace("/0", "/1"), "fake", tmp_path, resume=out)
    assert server.batch_requests() == before


def test_resume_repairs_short_batch(server, tmp_path):
    """Batch saved with rows missing -> resume downloads it again, complete."""
    server.drop_ids = {4}
    out = arcgis.save_full(LAYER, "fake", tmp_path)
    assert _manifest(out)["status"] == "incomplete"

    server.drop_ids = set()
    before = server.batch_requests()
    m = _manifest(arcgis.save_full(LAYER, "fake", tmp_path, resume=out))
    assert server.batch_requests() - before == 1  # only the bad batch
    assert m["status"] == "complete"
    assert m["retrieved_record_count"] == 25


def test_filters_go_in_id_query(server, tmp_path):
    """Filters pick the ids and are recorded in the manifest."""
    f = {"where": "STATE IN ('OH')"}
    out = arcgis.save_full(LAYER, "fake", tmp_path, filters=f)
    ids_call = next(c for c in server.calls if c.get("returnIdsOnly") == "true")
    assert ids_call["where"] == "STATE IN ('OH')"
    assert _manifest(out)["id_query"] == f


def test_resume_with_other_filters_refused(server, tmp_path):
    """Resuming with different filters would mix two selections."""
    out = arcgis.save_full(LAYER, "fake", tmp_path, filters={"where": "STATE = 'OH'"})
    with pytest.raises(ValueError, match="different filters"):
        arcgis.save_full(LAYER, "fake", tmp_path, resume=out, filters={"where": "STATE = 'PA'"})
