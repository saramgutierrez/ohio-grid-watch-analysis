"""Offline tests for the AES transform, on a tiny made-up snapshot."""

import json

import geopandas as gpd
import pytest

from ogw.transform import aes, hca, snapshot

# one row per ic_max case
ROWS = [
    # oid, phase_count, ic_max, constraint
    (1, 1, 0.0, None),  # not analyzed
    (2, 3, 4.2, None),  # positive
    (3, 3, 0.0, "Thermal"),  # real zero
    (4, 3, 0.0, None),  # zero, no reason given
    (5, 0, 0.0, None),  # not analyzed
]


def _feature(oid, phases, ic_max, constr):
    x = -84.0 + oid * 0.01
    ring = [[x, 39.0], [x + 0.005, 39.0], [x + 0.005, 39.005], [x, 39.0]]
    return {
        "attributes": {
            "OBJECTID": oid,
            "phase_count": phases,
            "ic_max": ic_max,
            "ic_max_constr": constr,
            "si_der_in_queue": 2500.0,
            "circuit_max_hc": 6687.5,
            "station_max_hc": 6687.5,
        },
        "geometry": {"rings": [ring]},
    }


def _snapshot(tmp_path, status="complete", count=5):
    """Write a fake raw snapshot shaped like the real ones."""
    snap = tmp_path / "raw" / "layer1" / "2026-01-01T000000Z"
    (snap / "batches").mkdir(parents=True)
    batch = {
        "objectIdFieldName": "OBJECTID",
        "geometryType": "esriGeometryPolygon",
        "spatialReference": {"wkid": 4326},
        "fields": [
            {"name": "OBJECTID", "type": "esriFieldTypeOID"},
            {"name": "phase_count", "type": "esriFieldTypeSmallInteger"},
            {"name": "ic_max", "type": "esriFieldTypeDouble"},
            {"name": "ic_max_constr", "type": "esriFieldTypeString"},
            {"name": "si_der_in_queue", "type": "esriFieldTypeDouble"},
            {"name": "circuit_max_hc", "type": "esriFieldTypeDouble"},
            {"name": "station_max_hc", "type": "esriFieldTypeDouble"},
        ],
        "features": [_feature(*r) for r in ROWS],
    }
    (snap / "batches" / "batch_0000.json").write_text(json.dumps(batch))
    manifest = {
        "snapshot_id": snap.name,
        "kind": "full",
        "status": status,
        "retrieved_record_count": count,
        "source_last_edit_at": "2025-12-01T00:00:00+00:00",
    }
    (snap / "manifest.json").write_text(json.dumps(manifest))
    return snap


def test_transform(tmp_path):
    """Statuses, nulls, units and provenance columns come out right."""
    out = hca.transform("aes", _snapshot(tmp_path), tmp_path / "out")
    df = gpd.read_parquet(out).set_index("OBJECTID")

    assert out.name == "load_2026-01-01T000000Z.parquet"
    assert df.crs.to_epsg() == 4326
    assert df["ic_max_status"].to_dict() == {
        1: "not_analyzed",
        2: "positive",
        3: "zero_constrained",
        4: "zero_no_reason",
        5: "not_analyzed",
    }
    # not analyzed -> null, real zeros stay 0
    assert df.loc[[1, 5], "ic_max_mw"].isna().all()
    assert df.loc[[3, 4], "ic_max_mw"].eq(0).all()
    assert df.loc[2, "ic_max_mw"] == 4.2
    # raw kept, kW -> MW
    assert df.loc[1, "ic_max"] == 0
    assert df.loc[1, "si_der_in_queue_mw"] == 2.5
    assert df.loc[1, "circuit_max_hc_mw"] == pytest.approx(6.6875)
    assert (df["layer"] == "load").all()
    assert (df["snapshot_id"] == "2026-01-01T000000Z").all()


def test_refuses_incomplete(tmp_path):
    """Incomplete snapshot -> error, nothing written."""
    with pytest.raises(ValueError, match="incomplete"):
        hca.transform("aes", _snapshot(tmp_path, status="incomplete"), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_refuses_row_mismatch(tmp_path):
    """Fewer rows on disk than the manifest says -> error."""
    with pytest.raises(ValueError, match="manifest says 6"):
        hca.transform("aes", _snapshot(tmp_path, count=6), tmp_path / "out")


def test_latest_complete_skips_incomplete(tmp_path):
    """Newest snapshot is incomplete -> picks the older complete one."""
    good = _snapshot(tmp_path)
    bad = good.parent / "2026-02-01T000000Z"
    bad.mkdir()
    (bad / "manifest.json").write_text(json.dumps({"kind": "full", "status": "incomplete"}))

    assert snapshot.latest_complete(good.parent) == good


def test_blank_constraint_is_no_reason():
    """Empty or whitespace constraint label -> zero_no_reason, same as null."""
    import pandas as pd

    df = pd.DataFrame(
        {"phase_count": [3, 3, 3], "ic_max": [0.0, 0.0, 0.0], "ic_max_constr": ["", "  ", None]}
    )
    assert aes.ic_max_status(df).tolist() == ["zero_no_reason"] * 3
